import { useState } from "react";
import { Clock3, Trash2, ShieldCheck, LoaderCircle, AlertTriangle } from "lucide-react";
import {
  previewOldNews,
  deleteOldNews,
  previewDeleteAllNews,
  deleteAllUnlinkedNews,
} from "./services/api";
import "./NewsroomCleanup.css";

const RETENTION_OPTIONS = [6, 12, 24];

export default function NewsroomCleanup({ onComplete }) {
  const [preview, setPreview] = useState(null);
  const [allPreview, setAllPreview] = useState(null);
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
        setMessage(`No unprotected articles older than ${hours} hours need deleting.`);
        return;
      }

      const confirmed = window.confirm(
        `Are you sure you want to delete ${result.eligible_for_deletion} articles older than ${hours} hours? Articles already used in editions will be protected.`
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

  async function handleDeleteAll() {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await previewDeleteAllNews();
      setAllPreview(result);
      if (!result.eligible_for_deletion) {
        setMessage("There are no unprotected news articles to delete.");
        return;
      }

      const confirmed = window.confirm(
        `Are you sure you want to delete ALL ${result.eligible_for_deletion} unprotected current news articles? ${result.protected_articles} articles linked to editions, scripts, or duplicate relationships will be kept. This action cannot be undone.`
      );
      if (!confirmed) return;

      const deleted = await deleteAllUnlinkedNews();
      setMessage(deleted.message || `Deleted ${deleted.deleted} articles. ${deleted.protected} protected articles remain.`);
      setAllPreview({
        ...result,
        total_articles: deleted.protected,
        eligible_for_deletion: 0,
        protected_articles: deleted.protected,
      });
      await onComplete?.();
    } catch (err) {
      setError(err.message || "Delete all news failed.");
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
        <button
          className="button cleanup-delete-all"
          disabled={busy}
          onClick={handleDeleteAll}
        >
          {busy ? <LoaderCircle className="spin" size={15} /> : <AlertTriangle size={15} />}
          Delete all current news
        </button>
      </div>

      {preview && (
        <div className="cleanup-preview">
          <strong>{preview.eligible_for_deletion} articles eligible</strong>
          <span>{preview.protected_in_editions} older articles protected because they are used in an edition.</span>
        </div>
      )}
      {allPreview && (
        <div className="cleanup-preview">
          <strong>{allPreview.eligible_for_deletion} articles eligible for deletion</strong>
          <span>{allPreview.protected_articles} articles protected because they are linked to editions, scripts, or duplicate relationships.</span>
        </div>
      )}
      <div className="cleanup-protection">
        <ShieldCheck size={15} />
        Articles used in an edition or script are never deleted. Duplicate-linked articles are also protected during delete-all.
      </div>
      {message && <p className="cleanup-message">{message}</p>}
      {error && <p className="error-text">{error}</p>}
    </section>
  );
}
