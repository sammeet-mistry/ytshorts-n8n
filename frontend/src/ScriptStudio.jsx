import { useEffect, useState } from "react";
import { CheckCircle2, FileText, LoaderCircle, Play, RefreshCw, Save } from "lucide-react";
import { getEpisodes, getEpisode, getScripts, generateScriptsBatch, saveScript } from "./services/api";
import "./ScriptStudio.css";

function Pill({ children, tone = "neutral" }) {
  return <span className={`episode-pill episode-pill-${tone}`}>{children}</span>;
}

export default function ScriptStudio() {
  const [episodes, setEpisodes] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [activeId, setActiveId] = useState(() => window.sessionStorage.getItem("publicnewsbrief_episode_id") || "");
  const [episode, setEpisode] = useState(null);
  const [scripts, setScripts] = useState([]);
  const [activeScript, setActiveScript] = useState(null);
  const [draft, setDraft] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [batchResults, setBatchResults] = useState([]);

  const refreshEpisodes = async () => {
    const data = await getEpisodes();
    setEpisodes(Array.isArray(data) ? data : data.episodes || []);
  };

  useEffect(() => {
    refreshEpisodes().catch((err) => setError(err.message));
  }, []);

  const toggleEpisode = (id) => setSelectedIds((current) =>
    current.includes(id) ? current.filter((value) => value !== id) : [...current, id]
  );

  const loadEpisode = async (id = activeId) => {
    if (!id) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const [ep, data] = await Promise.all([getEpisode(Number(id)), getScripts(Number(id))]);
      const loaded = data.scripts || [];
      setActiveId(String(id)); setEpisode(ep); setScripts(loaded);
      setActiveScript(loaded[0] || null); setDraft(loaded[0]?.script_text || ""); setDirty(false);
      window.sessionStorage.setItem("publicnewsbrief_episode_id", String(id));
    } catch (err) {
      setError(err.message); setEpisode(null); setScripts([]); setActiveScript(null);
    } finally { setBusy(false); }
  };

  const generateBatch = async () => {
    if (!selectedIds.length) return;
    setBusy(true); setError(""); setMessage(""); setBatchResults([]);
    try {
      // Capture the selected IDs before the request; activeId may refer to an older episode.
      const episodeIdsToGenerate = [...selectedIds];
      const episodeToLoad = String(episodeIdsToGenerate[0]);

      // Open the first episode immediately and poll its saved scripts while the
      // synchronous generation request continues on the backend.
      if (episodeToLoad) {
        const [ep, data] = await Promise.all([
          getEpisode(Number(episodeToLoad)),
          getScripts(Number(episodeToLoad)),
        ]);
        const loaded = data.scripts || [];
        setActiveId(episodeToLoad);
        setEpisode(ep);
        setScripts(loaded);
        setActiveScript(loaded[0] || null);
        setDraft(loaded[0]?.script_text || "");
        setDirty(false);
        window.sessionStorage.setItem("publicnewsbrief_episode_id", episodeToLoad);
      }

      const syncSavedScripts = async () => {
        if (!episodeToLoad) return;
        const data = await getScripts(Number(episodeToLoad));
        const loaded = data.scripts || [];
        setScripts(loaded);
        setActiveScript((current) => {
          if (!current) return loaded[0] || null;
          return loaded.find((item) => item.id === current.id) || current;
        });
        setDraft((currentDraft) => {
          // Never overwrite an editor draft while the user is typing.
          return currentDraft;
        });
      };

      const poller = window.setInterval(() => {
        syncSavedScripts().catch((pollError) => console.warn("Script progress refresh failed:", pollError));
      }, 2500);

      try {
        const result = await generateScriptsBatch(episodeIdsToGenerate);
        setBatchResults(result.results || []);
        setMessage(result.message || "Batch generation finished.");
      } finally {
        window.clearInterval(poller);
        await syncSavedScripts().catch(() => {});
        await refreshEpisodes();
      }
      setSelectedIds([]);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const save = async () => {
    if (!activeScript || !dirty) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await saveScript(activeScript.id, draft);
      if (!result.saved || !result.script?.id) throw new Error("The database did not confirm this save.");
      setScripts((items) => items.map((item) => item.id === result.script.id ? result.script : item));
      setActiveScript(result.script); setDraft(result.script.script_text); setDirty(false);
      setMessage(result.message || "Saved and confirmed by the database.");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };

  const savedCount = scripts.filter((item) => item.saved || ["generated", "edited"].includes(item.status)).length;
  const readyEpisodes = episodes.filter((item) => item.status === "ready");

  return (
    <div className="studio-page">
      <header className="studio-intro">
        <div>
          <span className="studio-eyebrow">AI CONTENT PRODUCTION</span>
          <h2>Script Studio</h2>
          <p>Generate scripts for approved episodes, then review and edit each story.</p>
        </div>
        <button className="studio-button studio-button-light" onClick={() => refreshEpisodes().catch((err) => setError(err.message))} disabled={busy}>
          <RefreshCw size={16} /> Refresh
        </button>
      </header>

      <section className="studio-panel">
        <div className="studio-section-title">
          <div><h3>Batch generation</h3><p>{readyEpisodes.length} approved episodes available · {selectedIds.length} selected</p></div>
          <button className="studio-button studio-button-primary" onClick={generateBatch} disabled={busy || !selectedIds.length}>
            {busy ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />}
            Generate {selectedIds.length || ""} episode{selectedIds.length === 1 ? "" : "s"}
          </button>
        </div>
        {readyEpisodes.length ? (
          <div className="studio-episode-grid">
            {readyEpisodes.map((item) => (
              <label key={item.id} className={`studio-episode-option ${selectedIds.includes(item.id) ? "is-selected" : ""}`}>
                <input type="checkbox" checked={selectedIds.includes(item.id)} disabled={busy} onChange={() => toggleEpisode(item.id)} />
                <span className="studio-episode-option-copy">
                  <span className="studio-meta">EPISODE #{item.id} · {item.edition_date}</span>
                  <strong>{item.title}</strong>
                  <span>{item.selected_count ?? item.stories?.length ?? 0} stories selected</span>
                </span>
                <Pill tone="success">Approved</Pill>
              </label>
            ))}
          </div>
        ) : <p className="studio-empty-inline">No approved episodes yet. Approve an episode in Story Selection or Episode Management.</p>}
        {batchResults.length > 0 && <div className="studio-results">
          <h4>Generation results</h4>
          {batchResults.map((item) => <div className="studio-result-row" key={item.episode_id}>
            <strong>Episode #{item.episode_id}</strong>
            <Pill tone={item.status === "success" ? "success" : item.status === "partial" ? "warning" : "danger"}>{item.status}</Pill>
            <span>{item.message}</span>
            <small>{item.generated_count ?? 0} saved · {item.failed_count ?? 0} failed</small>
            {Array.isArray(item.problems) && item.problems.length > 0 && (
              <div className="studio-result-failures">
                {item.problems.map((problem, index) => <p key={`${item.episode_id}-problem-${index}`}>{problem}</p>)}
              </div>
            )}
            {item.next_step && <p className="studio-result-next-step">{item.next_step}</p>}
            {Array.isArray(item.failures) && item.failures.length > 0 && (
              <div className="studio-result-failures">
                {item.failures.map((failure, index) => (
                  <p key={`${item.episode_id}-${failure.article_id ?? index}`}>
                    <strong>Story {failure.position ?? index + 1}{failure.title ? ` — ${failure.title}` : ""}:</strong>{" "}
                    {failure.error || "Generation failed without a reported reason."}
                  </p>
                ))}
              </div>
            )}
          </div>)}
        </div>}
      </section>

      <section className="studio-panel studio-open-panel">
        <div className="studio-section-title">
          <div><h3>Review an episode</h3><p>Open saved scripts and make editorial changes.</p></div>
        </div>
        <div className="studio-open-controls">
          <select value={activeId} onChange={(event) => setActiveId(event.target.value)}>
            <option value="">Choose an episode…</option>
            {episodes.map((item) => <option key={item.id} value={item.id}>Episode #{item.id} · {item.edition_date} · {item.status}</option>)}
          </select>
          <button className="studio-button studio-button-light" disabled={busy || !activeId} onClick={() => loadEpisode()}>
            <FileText size={16} /> Load episode
          </button>
        </div>
      </section>

      {message && <div className="studio-alert studio-alert-success"><CheckCircle2 size={17} />{message}</div>}
      {error && <div className="studio-alert studio-alert-error">{error}</div>}

      {episode && <div className="studio-loaded-summary">
        <div><strong>Episode #{episode.id}</strong><span>{episode.title} · {episode.selected_count ?? episode.stories?.length ?? 0} stories</span></div>
        <Pill tone={episode.status === "ready" ? "success" : "neutral"}>{episode.status}</Pill>
        <span className="studio-saved-count">{savedCount}/{episode.selected_count ?? episode.stories?.length ?? 0} scripts saved</span>
      </div>}

      <section className="studio-editor-layout">
        <aside className="studio-panel studio-script-list">
          <h3>Scripts <span>{scripts.length}</span></h3>
          {scripts.map((item) => <button key={item.id} className={`studio-script-item ${activeScript?.id === item.id ? "active" : ""}`} onClick={() => { setActiveScript(item); setDraft(item.script_text || ""); setDirty(false); }}>
            <strong>{item.title}</strong><span>{item.state || item.source || "Location not supplied"}</span><small>{item.status === "edited" ? "Edited and saved" : "Generated and saved"}</small>
          </button>)}
          {!scripts.length && <p className="studio-empty-inline">Load an episode to see its scripts.</p>}
        </aside>
        <div className="studio-panel studio-editor">
          {activeScript ? <>
            <div className="studio-editor-heading">
              <div><h3>{activeScript.title}</h3><p>{[activeScript.source, activeScript.state, activeScript.city].filter(Boolean).join(" · ")}</p></div>
              {activeScript.source_url && <a href={activeScript.source_url} target="_blank" rel="noreferrer">Open source ↗</a>}
            </div>
            <div className="studio-save-state"><Pill tone={dirty ? "warning" : "success"}>{dirty ? "Unsaved changes" : "Saved"}</Pill><span>{dirty ? "Save to confirm your changes." : `Database saved · ${activeScript.updated_at || "timestamp unavailable"}`}</span></div>
            <textarea value={draft} maxLength={2000} onChange={(event) => { setDraft(event.target.value); setDirty(true); }} rows={22} />
            <div className="studio-editor-footer">
              <span>{draft.length.toLocaleString("en-IN")} / 2,000 characters</span>
              <button className="studio-button studio-button-primary" disabled={busy || !dirty || draft.trim().length < 20 || draft.length > 2000} onClick={save}>
                {busy ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />} Save changes
              </button>
            </div>
          </> : <div className="studio-editor-empty"><FileText size={28} /><strong>No script selected</strong><span>Load an episode, then choose a story from the list.</span></div>}
        </div>
      </section>
    </div>
  );
}
