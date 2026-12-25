import { useEffect, useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Clock3, FileAudio, Film, LoaderCircle, RefreshCw, ShieldCheck } from "lucide-react";
import { getEpisodes, getVideoManifest } from "./services/api";
import "./VideoStudio.css";

function formatSeconds(value) {
  const seconds = Math.max(0, Math.floor(Number(value) || 0));
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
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
            <strong>{readyCount} / 5</strong>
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
            <div><span>Production assets</span><strong>{readyCount} of {manifest.story_count} ready</strong></div>
            <div><span>Voiceover policy</span><strong>Reuse approved audio</strong></div>
          </section>

          <div className="video-story-list">
            {(manifest.stories || []).map((story) => (
              <article className="video-story-card" key={story.article_id}>
                <div className="video-story-heading">
                  <div>
                    <span className="video-story-kicker">STORY {story.position} · SCRIPT #{story.script_id ?? "—"}</span>
                    <h3>{story.title}</h3>
                    <p>{[story.state, story.audio_duration_seconds ? `${story.audio_duration_seconds.toFixed(1)} sec narration` : null].filter(Boolean).join(" · ")}</p>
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
            <div className="video-studio-alert"><AlertCircle size={17} />Video production is blocked until all five stories have a matching script and an approved, accessible voiceover.</div>
          )}
          {manifest.all_ready && (
            <div className="video-studio-next">
              <CheckCircle2 size={18} />
              <div><strong>All five stories passed asset validation.</strong><p>The episode is ready for the rendering stage. No new narration is required.</p></div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
