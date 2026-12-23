import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, FileText, RefreshCw, Trash2 } from "lucide-react";
import { deleteEpisode, getEpisodes } from "./services/api";
import "./EpisodeManagement.css";

export default function EpisodeManagement({ onOpenStudio }) {
  const [episodes, setEpisodes] = useState([]);
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = async () => {
    const data = await getEpisodes();
    setEpisodes(Array.isArray(data) ? data : data.episodes || []);
  };

  useEffect(() => { refresh().catch((err) => setError(err.message)); }, []);

  const visible = useMemo(() => episodes.filter((item) => {
    const matchesStatus = filter === "all" || item.status === filter;
    const term = search.trim().toLowerCase();
    const matchesSearch = !term || [item.title, item.edition_date, String(item.id)].some((value) => String(value || "").toLowerCase().includes(term));
    return matchesStatus && matchesSearch;
  }), [episodes, filter, search]);

  const remove = async (episode) => {
    const confirmed = window.confirm(
      `Permanently delete Episode #${episode.id}?

This also deletes every generated script and selected-story link belonging to this episode. This cannot be undone. News articles themselves will not be deleted.`
    );
    if (!confirmed) return;
    setBusyId(episode.id); setError(""); setNotice("");
    try {
      const result = await deleteEpisode(episode.id);
      setNotice(result.message || `Episode #${episode.id} deleted.`);
      await refresh();
    } catch (err) { setError(err.message); }
    finally { setBusyId(null); }
  };

  const counts = {
    all: episodes.length,
    draft: episodes.filter((item) => item.status === "draft").length,
    ready: episodes.filter((item) => item.status === "ready").length,
  };

  return <div className="episode-management">
    <header className="episode-management-header">
      <div><span className="episode-management-eyebrow">EDITORIAL LIBRARY</span><h2>Episode Management</h2><p>Review, open and permanently delete any episode.</p></div>
      <button className="episode-refresh" onClick={() => refresh().catch((err) => setError(err.message))} disabled={busyId !== null}><RefreshCw size={16} /> Refresh</button>
    </header>
    <div className="episode-count-grid">
      <div><span>Total episodes</span><strong>{counts.all}</strong></div>
      <div><span>Drafts</span><strong>{counts.draft}</strong></div>
      <div><span>Approved</span><strong>{counts.ready}</strong></div>
    </div>
    {notice && <div className="episode-notice">{notice}</div>}
    {error && <div className="episode-error">{error}</div>}
    <section className="episode-management-panel">
      <div className="episode-management-toolbar">
        <div className="episode-filters">
          {["all", "draft", "ready"].map((value) => <button key={value} className={filter === value ? "active" : ""} onClick={() => setFilter(value)}>{value === "all" ? "All episodes" : value === "ready" ? "Approved" : "Drafts"} <span>{counts[value]}</span></button>)}
        </div>
        <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search episode number or date" />
      </div>
      {visible.length ? <div className="episode-management-list">
        {visible.map((item) => <article className="episode-management-card" key={item.id}>
          <div className="episode-management-card-main">
            <span className="episode-management-meta">EPISODE #{item.id} <i /> {item.edition_date}</span>
            <h3>{item.title}</h3>
            <div className="episode-management-details"><span className={item.status === "ready" ? "approved" : "draft"}>{item.status === "ready" ? "Approved" : "Draft"}</span><span>{item.selected_count ?? item.stories?.length ?? 0}/5 stories</span></div>
          </div>
          <div className="episode-management-actions">
            <button className="episode-open-button" onClick={() => onOpenStudio(item.id)}><FileText size={15} /> Scripts</button>
            <button className="episode-delete-button" disabled={busyId !== null} onClick={() => remove(item)}><Trash2 size={15} /> {busyId === item.id ? "Deleting…" : "Delete"}</button>
          </div>
        </article>)}
      </div> : <div className="episode-management-empty"><AlertTriangle size={22} /><strong>No episodes found</strong><span>Try another filter or create an episode from Story Selection.</span></div>}
    </section>
    <p className="episode-management-footnote">Deleting an episode removes its scripts and story-selection records. The original news articles remain in Newsroom.</p>
  </div>;
}
