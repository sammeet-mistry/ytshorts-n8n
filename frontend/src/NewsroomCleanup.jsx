import React, { useState } from "react";
import { Clock3, Trash2, ShieldCheck, LoaderCircle } from "lucide-react";
import { previewOldNews, deleteOldNews } from "./services/api";
import "./NewsroomCleanup.css";

const RETENTION_OPTIONS = [6, 12, 24];

export default function NewsroomCleanup({ onComplete }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function handleCleanup(hours) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await previewOldNews(hours);
      setPreview(result);
      if (!result.eligible_for_deletion) {
        setMessage(`No unlinked articles older than ${hours} hours need deleting.`);
        return;
      }

      const confirmed = window.confirm(
        `Delete ${result.eligible_for_deletion} articles older than ${hours} hours? Articles already used in editions will be protected.`
      );
      if (!confirmed) return;

      const deleted = await deleteOldNews(hours);
      setMessage(deleted.message || `Deleted ${deleted.deleted} articles.`);
      setPreview({ ...result, eligible_for_deletion: 0 });
      await onComplete?.();
    } catch (err) {
      setError(err.message || "News cleanup failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel newsroom-cleanup">
      <div className="cleanup-heading">
        <div className="cleanup-icon"><Trash2 size={18} /></div>
        <div>
          <h3>Newsroom cleanup</h3>
          <p>Remove stale articles before collecting the next news cycle.</p>
        </div>
      </div>

      <div className="cleanup-options">
        {RETENTION_OPTIONS.map((hours) => (
          <button
            key={hours}
            className="button button-secondary"
            disabled={busy}
            onClick={() => handleCleanup(hours)}
          >
            {busy ? <LoaderCircle className="spin" size={15} /> : <Clock3 size={15} />}
            Delete older than {hours}h
          </button>
        ))}
      </div>

      {preview && (
        <div className="cleanup-preview">
          <strong>{preview.eligible_for_deletion} articles eligible</strong>
          <span>{preview.protected_in_editions} older articles protected because they are used in an edition.</span>
        </div>
      )}
      <div className="cleanup-protection">
        <ShieldCheck size={15} />
        Articles already included in an edition are never deleted by this cleanup.
      </div>
      {message && <p className="cleanup-message">{message}</p>}
      {error && <p className="error-text">{error}</p>}
    </section>
  );
}
