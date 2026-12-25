import { useEffect, useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Clock3, FileAudio, Film, LoaderCircle, RefreshCw, ShieldCheck } from "lucide-react";
import { getEpisodes, getVideoManifest, startVideoRender, getVideoRenderStatus, getVideoRenderDownloadUrl } from "./services/api";
import "./VideoStudio.css";

function formatSeconds(value) {
  const seconds = Math.max(0, Math.floor(Number(value) || 0));
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

function editionName(value) {
  if (value === "national") return "National edition";
  if (value === "state") return "State edition";
  return "Mixed edition";
}

function storyScopeLabel(story) {
  if (story.geo_scope === "national") return "National · India";
  if (story.geo_scope === "multi_state") return "Multi-state · India";
  return [story.state, story.city || story.district].filter(Boolean).join(" · ") || "Location unconfirmed";
}

function Status({ ready }) {
  return (
    <span className={`video-status ${ready ? "is-ready" : "is-blocked"}`}>
      {ready ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
      {ready ? "Ready for video" : "Needs attention"}
    </span>
  );
}

export default function VideoStudio() {
  const [episodes, setEpisodes] = useState([]);
  const [episodeId, setEpisodeId] = useState(
    () => window.sessionStorage.getItem("publicnewsbrief_episode_id") || ""
  );
  const [manifest, setManifest] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [renderJob, setRenderJob] = useState(null);
  const [rendering, setRendering] = useState(false);

  useEffect(() => {
    getEpisodes()
      .then((data) => {
        const items = Array.isArray(data) ? data : data.episodes || [];
        setEpisodes(items);
        if (!episodeId && items.length) setEpisodeId(String(items[0].id));
      })
      .catch((err) => setError(err.message || "Unable to load episodes."));
  }, []);

  const loadManifest = async () => {
    if (!episodeId) return;
    setLoading(true);
    setError("");
    try {
      const data = await getVideoManifest(Number(episodeId));
      setManifest(data);
      window.sessionStorage.setItem("publicnewsbrief_episode_id", String(episodeId));
    } catch (err) {
      setError(err.message || "Unable to inspect video production assets.");
      setManifest(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (episodeId) loadManifest();
  }, [episodeId]);

  const readyCount = useMemo(
    () => manifest?.stories?.filter((story) => story.ready_for_video).length || 0,
    [manifest]
  );

  useEffect(() => {
    if (!renderJob?.render_id || !["queued", "rendering"].includes(renderJob.status)) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const latest = await getVideoRenderStatus(renderJob.render_id);
        setRenderJob(latest);
        if (["completed", "failed"].includes(latest.status)) setRendering(false);
      } catch (err) {
        setError(err.message || "Unable to check render progress.");
        setRenderJob((current) => current ? { ...current, status: "failed", error_message: err.message } : current);
        setRendering(false);
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [renderJob?.render_id, renderJob?.status]);

  const createVideo = async () => {
    if (!episodeId || !manifest?.all_ready || rendering) return;
    setRendering(true);
    setRenderJob(null);
    setError("");
    try {
      const job = await startVideoRender(Number(episodeId));
      setRenderJob(job);
    } catch (err) {
      setError(err.message || "Unable to start video rendering.");
      setRendering(false);
    }
  };

  return (
    <div className="video-studio-page">
      <header className="video-studio-intro">
        <div>
          <span className="video-studio-eyebrow">AI CONTENT PRODUCTION · VIDEO</span>
          <h2>Video Studio</h2>
          <p>Build videos from your saved scripts and already-approved voiceovers. Video production never regenerates narration.</p>
        </div>
        <button className="video-studio-button" onClick={loadManifest} disabled={loading || !episodeId}>
          {loading ? <LoaderCircle className="spin" size={16} /> : <RefreshCw size={16} />}
          Refresh assets
        </button>
      </header>

      <section className="video-studio-panel video-studio-controls">
        <label>
          <span>Episode</span>
          <select value={episodeId} onChange={(event) => setEpisodeId(event.target.value)}>
            <option value="">Choose an episode</option>
            {episodes.map((item) => (
              <option key={item.id} value={item.id}>Episode #{item.id} · {item.edition_date} · {item.status}</option>
            ))}
          </select>
        </label>
        {manifest && (
          <div className="video-studio-progress">
            <strong>{readyCount} / {manifest.story_count}</strong>
            <span>stories ready for video</span>
          </div>
        )}
      </section>

      {error && <div className="video-studio-alert"><AlertCircle size={17} />{error}</div>}
      {loading && <div className="video-studio-empty"><LoaderCircle className="spin" /> Checking scripts and approved voiceovers…</div>}

      {manifest && !loading && (
        <>
          <section className="video-studio-policy">
            <ShieldCheck size={19} />
            <div>
              <strong>Script and voiceover lock is enabled</strong>
              <p>Only the approved WAV linked to the current script can be used. Scene timing is scaled to the measured audio duration.</p>
            </div>
          </section>

          <section className="video-studio-summary">
            <div><span>Episode</span><strong>#{manifest.episode_id} · {manifest.episode_title}</strong></div>
            <div><span>Edition</span><strong>{editionName(manifest.edition_type)}</strong></div>
            <div><span>Production assets</span><strong>{readyCount} of {manifest.story_count} ready</strong></div>
            <div><span>Runtime</span><strong>{formatSeconds((manifest.stories || []).reduce((sum, story) => sum + (story.audio_duration_seconds || 0), 0) + 9.7)} approx. · voiceover-led</strong></div>
          </section>

          <div className="video-story-list">
            {(manifest.stories || []).map((story) => (
              <article className="video-story-card" key={story.article_id}>
                <div className="video-story-heading">
                  <div>
                    <span className="video-story-kicker">STORY {story.position} · SCRIPT #{story.script_id ?? "—"}</span>
                    <h3>{story.title}</h3>
                    <p>{[storyScopeLabel(story), story.audio_duration_seconds ? `${story.audio_duration_seconds.toFixed(1)} sec narration` : null].filter(Boolean).join(" · ")}</p>
                  </div>
                  <Status ready={story.ready_for_video} />
                </div>

                <div className="video-asset-grid">
                  <div className="video-asset">
                    <FileAudio size={17} />
                    <div><strong>Approved voiceover</strong><span>{story.audio_approved ? `Version ${story.audio_version} · ${story.audio_status}` : "Not approved"}</span></div>
                  </div>
                  <div className="video-asset">
                    <Film size={17} />
                    <div><strong>Script compatibility</strong><span>{story.script_matches_audio ? "Script hash matches audio" : "Missing or mismatched"}</span></div>
                  </div>
                  <div className="video-asset">
                    <Clock3 size={17} />
                    <div><strong>Scene timing</strong><span>{story.visual_plan?.length || 0} beats · based on audio duration</span></div>
                  </div>
                </div>

                {story.problems?.length > 0 && (
                  <ul className="video-problems">{story.problems.map((problem) => <li key={problem}>{problem}</li>)}</ul>
                )}

                {story.ready_for_video && (
                  <div className="video-scene-plan">
                    <h4>Script-aligned scene plan</h4>
                    {story.visual_plan.map((beat, index) => (
                      <div className="video-scene-row" key={index}>
                        <span>{formatSeconds(beat.start_seconds)}–{formatSeconds(beat.end_seconds)}</span>
                        <div><strong>{beat.on_screen_text || `Scene ${index + 1}`}</strong><p>{beat.visual}</p></div>
                      </div>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>

          {!manifest.all_ready && (
            <div className="video-studio-alert"><AlertCircle size={17} />Video production is blocked until every selected story has a matching script and an approved, accessible voiceover.</div>
          )}
          {manifest.all_ready && (
            <section className="video-render-panel">
              <div>
                <span className="video-studio-eyebrow">FINAL VIDEO EXPORT</span>
                <h3>Render episode MP4</h3>
                <p>Combines the approved WAV files with script-aligned scenes and captions. Runtime follows the actual voiceover lengths, plus the opening and closing sequence. Narration will not be regenerated.</p>
              </div>
              <button className="video-render-button" onClick={createVideo} disabled={rendering || ["queued", "rendering"].includes(renderJob?.status)}>
                {rendering || ["queued", "rendering"].includes(renderJob?.status) ? <LoaderCircle className="spin" size={17} /> : <Film size={17} />}
                {rendering || ["queued", "rendering"].includes(renderJob?.status) ? "Rendering video…" : "Generate video"}
              </button>
              {renderJob && (
                <div className={`video-render-status ${renderJob.status}`}>
                  <strong>Render #{renderJob.render_id} · {renderJob.status}</strong>
                  {["queued", "rendering"].includes(renderJob.status) && <p>Rendering locally with Remotion. Keep the backend running until it finishes.</p>}
                  {renderJob.status === "completed" && <><p>MP4 ready · {Math.round(renderJob.duration_seconds || 0)} seconds · {(renderJob.file_size_bytes / (1024 * 1024)).toFixed(1)} MB. <a href={getVideoRenderDownloadUrl(renderJob.render_id)} download>Download MP4</a></p><video className="video-render-preview" controls preload="metadata" src={getVideoRenderDownloadUrl(renderJob.render_id)} /></>}
                  {renderJob.status === "failed" && <p>{renderJob.error_message || "Render failed. Check backend logs and retry."}</p>}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
