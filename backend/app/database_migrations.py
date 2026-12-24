"""Safe SQLite schema migrations for the newsroom database."""

from sqlalchemy import inspect


def migrate_episode_date_uniqueness(engine):
    """Remove a legacy UNIQUE constraint/index on episodes.edition_date.

    The migration rebuilds only the episodes table, copies every existing row,
    and preserves its indexes. It never deletes episode, story, or script data.
    It is idempotent and does nothing on non-SQLite databases.
    """
    if engine.dialect.name != "sqlite":
        return False

    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()

        try:
            table_info = connection.exec_driver_sql(
                "PRAGMA table_info('episodes')"
            ).mappings().all()
            if not table_info:
                return False

            index_rows = connection.exec_driver_sql(
                "PRAGMA index_list('episodes')"
            ).mappings().all()

            unique_date_indexes = []
            indexes_to_restore = []
            for index in index_rows:
                index_name = index["name"]
                index_columns = [
                    row["name"]
                    for row in connection.exec_driver_sql(
                        f"PRAGMA index_info('{index_name.replace(chr(39), chr(39) * 2)}')"
                    ).mappings().all()
                ]
                is_unique_date_index = (
                    bool(index["unique"]) and index_columns == ["edition_date"]
                )
                if is_unique_date_index:
                    unique_date_indexes.append(index_name)
                else:
                    indexes_to_restore.append(
                        (index_name, bool(index["unique"]), index_columns)
                    )

            if not unique_date_indexes:
                return False

            # Build the replacement table from the live SQLite column metadata,
            # so existing values, defaults, and any additional columns survive.
            definitions = []
            primary_key_columns = [
                row for row in table_info if row["pk"]
            ]
            for column in table_info:
                name = column["name"].replace('"', '""')
                column_type = column["type"] or ""
                definition = f'"{name}" {column_type}'.rstrip()
                if column["pk"]:
                    definition += " PRIMARY KEY"
                elif column["notnull"]:
                    definition += " NOT NULL"
                if column["dflt_value"] is not None:
                    definition += f" DEFAULT {column['dflt_value']}"
                definitions.append(definition)

            if len(primary_key_columns) > 1:
                # Episode currently has a single integer primary key. Refuse
                # an unexpected schema rather than risk rebuilding it wrongly.
                raise RuntimeError(
                    "Unexpected composite primary key on episodes; "
                    "automatic migration was stopped safely."
                )

            original_episode_count = connection.exec_driver_sql(
                "SELECT COUNT(*) FROM episodes"
            ).scalar_one()

            connection.exec_driver_sql("BEGIN IMMEDIATE")
            connection.exec_driver_sql(
                "CREATE TABLE episodes__migration_new ("
                + ", ".join(definitions)
                + ")"
            )
            column_names = [row["name"] for row in table_info]
            quoted_names = ", ".join(
                '"' + name.replace('"', '""') + '"' for name in column_names
            )
            connection.exec_driver_sql(
                f"INSERT INTO episodes__migration_new ({quoted_names}) "
                f"SELECT {quoted_names} FROM episodes"
            )
            connection.exec_driver_sql("DROP TABLE episodes")
            connection.exec_driver_sql(
                "ALTER TABLE episodes__migration_new RENAME TO episodes"
            )

            for index_number, (old_name, is_unique, columns) in enumerate(
                indexes_to_restore, start=1
            ):
                if not columns:
                    continue
                safe_columns = ", ".join(
                    '"' + name.replace('"', '""') + '"' for name in columns
                )
                # sqlite_autoindex names are reserved; assign a normal name.
                if old_name.startswith("sqlite_autoindex"):
                    index_name = (
                        "uq_migrated_episodes_" + "_".join(columns)
                        if is_unique
                        else "ix_migrated_episodes_" + "_".join(columns)
                    )
                else:
                    index_name = old_name
                safe_index_name = index_name.replace('"', '""')
                unique_sql = "UNIQUE " if is_unique else ""
                connection.exec_driver_sql(
                    f'CREATE {unique_sql}INDEX "{safe_index_name}" '
                    f"ON episodes ({safe_columns})"
                )

            # Verify the migration achieved its purpose before committing:
            # every episode row remains present and no unique date index remains.
            migrated_episode_count = connection.exec_driver_sql(
                "SELECT COUNT(*) FROM episodes"
            ).scalar_one()
            if migrated_episode_count != original_episode_count:
                raise RuntimeError(
                    "Episode migration row-count verification failed; "
                    "the transaction was rolled back."
                )

            for index in connection.exec_driver_sql(
                "PRAGMA index_list('episodes')"
            ).mappings().all():
                columns = [
                    row["name"]
                    for row in connection.exec_driver_sql(
                        f"PRAGMA index_info('{index['name'].replace(chr(39), chr(39) * 2)}')"
                    ).mappings().all()
                ]
                if bool(index["unique"]) and columns == ["edition_date"]:
                    raise RuntimeError(
                        "Episode migration did not remove the unique "
                        "edition_date index; the transaction was rolled back."
                    )

            connection.commit()
            return True
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.commit()
