# India in 5 Stories — Project Libraries and Dependencies

**Project:** India in 5 Stories (ytshorts-n8n)  
**Repository:** https://github.com/sammeet-mistry/ytshorts-n8n  
**Purpose of this document:** Explain the main libraries, frameworks, and development tools used in the project, what they do, and where they are used.

---

## 1. Project technology overview

The project has two main parts:

- **Backend:** Python, FastAPI, SQLAlchemy and SQLite. The backend collects news articles, stores them, scores and extracts information using a local AI model, verifies related reports, selects stories and generates scripts.
- **Frontend:** React and Vite. The frontend provides the dashboard and newsroom interface through which a user can view articles, monitor processing, select an edition, and edit or approve scripts.
- **AI runtime:** Ollama runs the locally configured language model (currently configured as `qwen3:4b`). The Python `ollama` package allows the backend to communicate with it.
- **Workflow automation:** n8n is part of the wider project workflow/integration setup. It is not listed as a Python package or a frontend npm dependency in the checked dependency manifests.

## 2. Backend libraries and frameworks

The backend dependencies are listed in `backend/requirements.txt`.

| Library / framework | Main purpose | How it is used in this project | Main file(s) |
|---|---|---|---|
| **FastAPI** | Python framework for building web APIs. | Creates the backend application and HTTP endpoints that the React frontend calls. It organises the news, verification, selection, AI and scripting routes. | `backend/app/main.py`, `backend/app/news/routes.py`, `backend/app/news/verification_routes.py`, `backend/app/news/selection_routes.py`, `backend/app/scripting/routes.py`, `backend/app/ai/routes.py` |
| **Uvicorn** | ASGI server used to run an application built with FastAPI. | Starts and serves the backend API during development or deployment. | Runs the FastAPI application; usually the command-line/server configuration rather than an application import. |
| **SQLAlchemy** | Python SQL toolkit and Object-Relational Mapper (ORM). | Connects the application to its database, defines database models, creates sessions, and reads/writes news articles, episodes, selected stories and scripts. | `backend/app/database.py`, `backend/app/news/models.py`, route files under `backend/app/news/` and `backend/app/scripting/` |
| **Pydantic** | Data validation and structured data handling. | Validates structured request data and model fields, including script update input. It helps ensure that API data has the expected format. | `backend/app/scripting/routes.py` and API schemas/validation code |
| **pydantic-settings** | Loads application settings from environment variables and configuration files. | Reads settings such as the application name, database URL, Ollama URL and AI model name. | `backend/app/config.py` |
| **python-dotenv** | Loads values from a `.env` file into the environment. | Supports local configuration through environment variables; the settings class is configured to read `.env`. | `backend/app/config.py` and `backend/.env` |
| **requests** | Makes HTTP requests to external websites and services. | Downloads RSS feed responses from configured news sources and checks for unsuccessful HTTP responses. | `backend/app/news/collector.py` |
| **feedparser** | Reads and parses RSS and Atom feeds. | Converts RSS feed content into entries so the system can extract article titles, links, summaries and publication/update timestamps. | `backend/app/news/collector.py` |
| **beautifulsoup4** | Parses HTML and helps extract information from web pages. | Available as a declared backend dependency for HTML parsing/extraction tasks. It is not imported in the core files inspected for this document, so its active use should be confirmed against the remaining extraction code before describing it as part of the live pipeline. | Listed in `backend/requirements.txt`; no confirmed import in the core modules inspected |
| **lxml** | Fast, efficient XML/HTML parser. | Can provide a parser backend for HTML/XML processing, including feed or page parsing. It is declared as a dependency, but its direct use is not visible in the core imports inspected. | Listed in `backend/requirements.txt`; direct use not confirmed in inspected core files |
| **python-dateutil** | Utilities for parsing and working with dates and times. | Interprets date/time strings from RSS publication and update metadata, then normalises valid timestamps to UTC. | `backend/app/news/collector.py` |
| **ollama** | Python client for communicating with an Ollama server. | Sends prompts to the locally running language model and returns its generated response. The configured model is read from application settings. | `backend/app/ai/service.py`, used by AI scoring, article extraction and script-generation modules |

### Backend components worth understanding

**FastAPI and Uvicorn work together:** FastAPI defines the API and its endpoints; Uvicorn runs the application so that the frontend and other clients can send requests to it.

**SQLAlchemy and SQLite work together:** SQLAlchemy is the database access layer (ORM); SQLite is the database engine that stores the records. The default connection string in `backend/app/config.py` is `sqlite:///./india5.db`. Therefore, the checked default configuration is SQLite, not PostgreSQL. PostgreSQL would only be in use if `DATABASE_URL` is overridden to a PostgreSQL connection string in the runtime environment.

**Pydantic and pydantic-settings are related but different:** Pydantic validates structured data; pydantic-settings loads application configuration such as database and AI connection settings.

**Ollama is not the language model itself:** Ollama is the local model runtime/service. The configured model name (`qwen3:4b`) identifies the model that Ollama is asked to run.

## 3. Frontend libraries and frameworks

The frontend dependencies are listed in `frontend/package.json`.

| Library / framework | Main purpose | How it is used in this project | Main file(s) |
|---|---|---|---|
| **React** | JavaScript library for building user interfaces from reusable components. | Builds the dashboard, article lists, status cards, verification centre, story selection workspace and script editor. React hooks manage screen state and side effects. | `frontend/src/App.jsx`, `frontend/src/main.jsx` |
| **React DOM (react-dom)** | Connects React components to the browser DOM. | Mounts the React application into the HTML page and renders the root component. | `frontend/src/main.jsx` |
| **Vite** | Frontend development server and build tool. | Runs the frontend locally, serves the app during development and creates the production build. | `frontend/package.json`, `frontend/vite.config.js`, `frontend/index.html` |
| **lucide-react** | Icon library for React. | Supplies interface icons used in dashboard navigation, buttons, workflow steps, status indicators and other visual controls. | `frontend/src/App.jsx` |
| **ESLint** | JavaScript/JSX code-quality and linting tool. | Checks source code for common errors and consistency problems. | `frontend/package.json`, `frontend/eslint.config.js` |
| **eslint-plugin-react-hooks** | ESLint rules for correct React Hooks usage. | Helps detect incorrect hook usage, such as breaking the Rules of Hooks. | `frontend/package.json`, `frontend/eslint.config.js` |
| **eslint-plugin-react-refresh** | ESLint support for React Fast Refresh. | Helps keep the development hot-reload workflow compatible with React component exports. | `frontend/package.json`, `frontend/eslint.config.js` |
| **@vitejs/plugin-react** | Vite plugin that provides React support. | Enables React transformation and related development features in Vite. | `frontend/package.json`, `frontend/vite.config.js` |
| **@eslint/js** | ESLint's recommended JavaScript rules/configuration package. | Provides baseline JavaScript linting rules. | `frontend/package.json`, `frontend/eslint.config.js` |
| **globals** | Provides known global identifiers for lint configurations. | Helps ESLint understand standard browser and JavaScript global variables. | `frontend/package.json`, `frontend/eslint.config.js` |
| **@types/react** and **@types/react-dom** | TypeScript type definitions for React and React DOM. | Provide editor and tooling type information if TypeScript-aware tooling is used. The current frontend source files are JSX/JavaScript, not TypeScript. | `frontend/package.json` |

### How the frontend talks to the backend

The file `frontend/src/services/api.js` contains the shared API request function. It uses the browser's built-in `fetch()` function to send HTTP requests to the FastAPI backend. It also handles JSON responses and API errors.

Important distinction: **fetch is a built-in browser Web API, not an installed npm library.**

## 4. Database technology

| Technology | Purpose | Project usage | Main file(s) |
|---|---|---|---|
| **SQLite** | Lightweight relational database stored in a local database file. | Stores collected news articles, scores, extracted event details, verification results, daily episodes, selected stories and generated scripts. | Database URL configured in `backend/app/config.py`; connection managed in `backend/app/database.py`; tables defined in `backend/app/news/models.py` |
| **SQLAlchemy** | ORM/database toolkit. | Maps Python model classes to relational database tables and performs database operations. | `backend/app/database.py`, `backend/app/news/models.py` |

**PostgreSQL status:** PostgreSQL is not established as the active database by the repository's checked default configuration. The code supports a configurable `DATABASE_URL`, and SQLAlchemy can connect to PostgreSQL when the appropriate database URL and driver are configured. Do not list PostgreSQL as the database currently in use unless the deployment environment actually sets a PostgreSQL URL and installs its driver.

## 5. Python standard-library modules

These modules are included with Python itself. They are used by the project but do **not** need to be installed separately with pip.

| Module | Purpose in simple terms | Example project files |
|---|---|---|
| `datetime` | Works with dates, times, time windows and UTC timestamps. | `backend/app/news/collector.py`, `backend/app/news/extraction.py`, `backend/app/news/models.py`, selection and verification modules |
| `json` | Reads and writes JSON data, including structured AI responses. | `backend/app/news/extraction.py`, `backend/app/news/scoring.py`, `backend/app/news/verification.py`, `backend/app/news/verification_routes.py` |
| `re` (regular expressions) | Finds, checks and cleans text using patterns. | `backend/app/news/extraction.py`, `backend/app/news/scoring.py`, `backend/app/news/verification.py`, `backend/app/scripting/routes.py` |
| `hashlib` | Creates consistent hashes from text/data. | `backend/app/news/verification.py` |
| `difflib` | Compares text to estimate how similar two strings are. | `backend/app/news/verification.py` |
| `threading` | Provides basic thread and lock utilities for coordinating background work. | `backend/app/news/routes.py` |
| `typing` | Supplies type hints that make expected data types clearer. | `backend/app/news/models.py`, `backend/app/news/selection_routes.py` |
| `collections` / other built-in modules | Provide standard data structures and utilities when imported by individual modules. | Check each module's import section for exact usage. |

## 6. Important project files at a glance

| File | What it is responsible for |
|---|---|
| `backend/requirements.txt` | List of Python packages required by the backend. |
| `backend/app/main.py` | Creates the FastAPI application, configures CORS, creates database tables and registers API routers. |
| `backend/app/config.py` | Central application configuration, including database and Ollama settings. |
| `backend/app/database.py` | Creates the SQLAlchemy database engine and database sessions. |
| `backend/app/news/models.py` | Defines database tables/models for articles, episodes, episode stories and scripts. |
| `backend/app/news/collector.py` | Collects articles from configured RSS feeds and validates their timestamps. |
| `backend/app/news/extraction.py` | Extracts and validates structured event information such as state, city, category and event date/time. |
| `backend/app/news/scoring.py` | Uses the configured AI model to score news articles and parse scoring output. |
| `backend/app/news/routes.py` | Exposes news collection, scoring, extraction, statistics and article API endpoints. |
| `backend/app/news/verification.py` | Groups potentially related reports and calculates similarity/corroboration information. |
| `backend/app/news/verification_routes.py` | Exposes verification analysis and verification-result endpoints. |
| `backend/app/news/selection_routes.py` | Selects stories for an edition using the project's editorial eligibility and ranking rules. |
| `backend/app/ai/service.py` | Connects to Ollama and sends prompts to the configured model. |
| `backend/app/scripting/routes.py` | Generates, retrieves, updates and approves episode scripts. |
| `frontend/package.json` | Lists frontend packages and development commands. |
| `frontend/src/main.jsx` | Starts the React application. |
| `frontend/src/App.jsx` | Contains the main dashboard and user-interface screens. |
| `frontend/src/services/api.js` | Centralises requests from the frontend to the backend API. |
| `frontend/vite.config.js` | Vite configuration for the frontend. |

## 7. End-to-end explanation: how the libraries work together

1. **News collection:** `requests` downloads RSS feed data, `feedparser` reads the feed, and `python-dateutil` parses publication and update timestamps.
2. **Storage:** FastAPI receives the operation, while SQLAlchemy writes the article data into the configured SQLite database.
3. **AI processing:** The `ollama` Python client communicates with the Ollama service, which runs the configured language model for scoring, extraction and script generation.
4. **Verification:** Python text utilities such as `re`, `hashlib` and `difflib` help normalise, fingerprint and compare reports. SQLAlchemy stores the resulting verification information.
5. **Editorial selection:** FastAPI endpoints and SQLAlchemy queries apply the selection rules and save the selected stories as an episode.
6. **Script workflow:** The AI service generates scripts; Pydantic validates incoming data; SQLAlchemy saves and updates the scripts.
7. **Dashboard:** React renders the interface, lucide-react supplies icons, and the browser's built-in `fetch()` calls the backend endpoints.
8. **Running the application:** Uvicorn serves the backend API, while Vite runs the frontend development server and builds the frontend for production.

## 8. Dependencies versus external services

It is useful to distinguish installed libraries from applications/services:

- **Python packages:** FastAPI, Uvicorn, SQLAlchemy, Pydantic, pydantic-settings, python-dotenv, requests, feedparser, beautifulsoup4, lxml, python-dateutil and ollama.
- **Frontend npm packages:** React, React DOM, lucide-react, Vite and the listed development/linting packages.
- **Database engine:** SQLite in the default configuration.
- **AI runtime and model:** Ollama service with the model configured through `OLLAMA_MODEL` (default shown in the repository: `qwen3:4b`).
- **Workflow platform:** n8n is an external workflow automation platform, not a Python package in `requirements.txt` or an npm dependency in `package.json`.
- **Built-in capabilities:** Python standard-library modules and browser `fetch()` are not separate installed dependencies.

## 9. Repository-based notes and verification

This document is based on the repository's current `main` branch dependency manifests and inspection of the main application modules.

1. The backend's declared dependency list is in `backend/requirements.txt`.
2. The frontend's declared dependency list is in `frontend/package.json`.
3. The default database URL in `backend/app/config.py` points to SQLite (`india5.db`). PostgreSQL should only be described as active if the deployment configuration overrides this value and supplies a compatible PostgreSQL driver.
4. `beautifulsoup4` and `lxml` appear in the backend requirements, but their direct use was not confirmed in the main application files inspected. They are therefore identified as declared dependencies rather than claimed as definitely active in the current core processing path.
5. The project contains a local `.venv` directory in the repository tree. Packages found inside a virtual environment are not automatically project dependencies; the dependency manifest is the more appropriate source for the formal list.

**Repository:** https://github.com/sammeet-mistry/ytshorts-n8n
