import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Download, Headphones, LoaderCircle, Play, RefreshCw, Volume2 } from "lucide-react";
import {
  getEpisodes, getScripts, getEpisodeAudio, generateVoiceover,
  generateEpisodeVoiceovers, approveVoiceover, getAudioFileUrl
} from "./services/api";
import "./VoiceoverStudio.css";

const DEFAULT_SETTINGS = {
  speaker: "simran_en_customer",
  pace: 1,
  pitch: 0,
  loudness: 1,
  temperature: 0.6,
};

function extractNarration(scriptText = "") {
  const match = scriptText.match(/VOICEOVER:\s*([\s\S]*?)(?=\nVOICE DIRECTION:|\nVISUAL PLAN:|\nSOURCE:|$)/i);
  return match?.[1]?.trim() || "";
}

export default function VoiceoverStudio() {
  const [episodes, setEpisodes] = useState([]);
  const [episodeId, setEpisodeId] = useState(
    () => window.sessionStorage.getItem("publicnewsbrief_episode_id") || ""
  );
  const [scripts, setScripts] = useState([]);
  const [audio, setAudio] = useState([]);
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [busy, setBusy] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    getEpisodes()
      .then((data) => {
        const items = Array.isArray(data) ? data : data.episodes || [];
        setEpisodes(items);
        if (!episodeId && items.length) setEpisodeId(String(items[0].id));
      })
      .catch((err) => setError(err.message || "Unable to load episodes."));
  }, []);

  const loadEpisode = async () => {
    if (!episodeId) return;
    setLoading(true);
    setError("");
    setMessage("");
    try {
      const [scriptData, audioData] = await Promise.all([
        getScripts(Number(episodeId)),
        getEpisodeAudio(Number(episodeId)),
      ]);
      setScripts(scriptData.scripts || []);
      setAudio(audioData.audio || []);
      window.sessionStorage.setItem("publicnewsbrief_episode_id", String(episodeId));
    } catch (err) {
      setError(err.message || "Unable to load episode voiceovers.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (episodeId) loadEpisode();
  }, [episodeId]);

  const latestByScript = useMemo(() => {
    const map = new Map();
    audio.forEach((item) => {
      const current = map.get(item.script_id);
      if (!current || item.version > current.version) map.set(item.script_id, item);
    });
    return map;
  }, [audio]);

  const runGenerate = async (scriptId) => {
    setBusy(String(scriptId));
    setError("");
    setMessage("");
    try {
      const result = await generateVoiceover(scriptId, settings);
      setMessage(result.message || "Voiceover generated and saved.");
      await loadEpisode();
    } catch (err) {
      setError(err.message || "Voiceover generation failed.");
    } finally {
      setBusy("");
    }
  };

  const runBatch = async () => {
    if (!episodeId || !scripts.length) return;
    setBusy("batch");
    setError("");
    setMessage("");
    try {
      const result = await generateEpisodeVoiceovers(Number(episodeId), settings);
      setMessage(result.message || "Batch generation finished.");
      await loadEpisode();
      if (result.failed_count) {
        setError((result.results || []).filter((item) => item.status === "failed")
          .map((item) => item.error).join(" · "));
      }
    } catch (err) {
      setError(err.message || "Batch generation failed.");
    } finally {
      setBusy("");
    }
  };

  const approve = async (audioId) => {
    setBusy(`approve-${audioId}`);
    setError("");
    setMessage("");
    try {
      const result = await approveVoiceover(audioId);
      setMessage(result.message || "Voiceover approved.");
      await loadEpisode();
    } catch (err) {
      setError(err.message || "Unable to approve this voiceover.");
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="voiceover-page">
      <header className="voiceover-intro">
        <div>
          <span className="voiceover-eyebrow">AUDIO PRODUCTION · SARVAM AI</span>
          <h2>Voiceover Studio</h2>
          <p>Generate, listen to and approve narration for your saved story scripts.</p>
        </div>
        <button className="voiceover-button voiceover-button-light" onClick={loadEpisode} disabled={loading || !episodeId}>
          <RefreshCw size={16} /> Refresh
        </button>
      </header>

      <section className="voiceover-panel">
        <div className="voiceover-controls">
          <label>
            <span>Episode</span>
            <select value={episodeId} onChange={(event) => setEpisodeId(event.target.value)}>
              <option value="">Choose an episode</option>
              {episodes.map((item) => (
                <option key={item.id} value={item.id}>Episode #{item.id} · {item.edition_date} · {item.status}</option>
              ))}
            </select>
          </label>
          <label>
            <span>Voice</span>
            <input value={settings.speaker} onChange={(event) => setSettings((current) => ({ ...current, speaker: event.target.value }))} />
          </label>
          <label>
            <span>Speaking pace · {settings.pace.toFixed(1)}×</span>
            <input type="range" min="0.5" max="2" step="0.1" value={settings.pace} onChange={(event) => setSettings((current) => ({ ...current, pace: Number(event.target.value) }))} />
          </label>
          <button className="voiceover-button voiceover-button-primary" onClick={runBatch} disabled={!!busy || !scripts.length}>
            {busy === "batch" ? <LoaderCircle className="spin" size={16} /> : <Volume2 size={16} />}
            Generate all voiceovers
          </button>
        </div>
        <p className="voiceover-note">Sarvam Bulbul v4 Flash · English (en-IN) · WAV · 22.05 kHz. Choose a speaker ID from Sarvam's voice catalogue.</p>
      </section>

      {(message || error) && <div className={`voiceover-alert ${error ? "is-error" : "is-success"}`}>{error || message}</div>}

      {loading ? (
        <div className="voiceover-empty"><LoaderCircle className="spin" /> Loading episode scripts…</div>
      ) : !episodeId ? (
        <div className="voiceover-empty">Choose an episode to begin.</div>
      ) : !scripts.length ? (
        <div className="voiceover-empty">No saved scripts found. Generate and save scripts in Script Studio first.</div>
      ) : (
        <div className="voiceover-story-list">
          {scripts.map((script, index) => {
            const latest = latestByScript.get(script.id);
            const narration = extractNarration(script.script_text);
            return (
              <article className="voiceover-story" key={script.id}>
                <div className="voiceover-story-heading">
                  <div>
                    <span className="voiceover-story-kicker">STORY {index + 1} · SCRIPT #{script.id}</span>
                    <h3>{script.title || `Story ${index + 1}`}</h3>
                    <p>{narration ? `${narration.split(/\s+/).length} narration words` : "No VOICEOVER section found"}</p>
                  </div>
                  <span className={`voiceover-status ${latest?.is_approved ? "approved" : latest?.status === "completed" ? "completed" : latest?.status === "failed" ? "failed" : ""}`}>
                    {latest?.is_approved ? "Approved" : latest?.status || "Not generated"}
                  </span>
                </div>

                {latest?.status === "completed" && (
                  <div className="voiceover-player">
                    <audio controls preload="none" src={getAudioFileUrl(latest.file_url)} />
                    <span>{latest.duration_seconds ?? "—"} sec · {latest.audio_format?.toUpperCase()} · v{latest.version}</span>
                    <a href={getAudioFileUrl(latest.file_url)} download><Download size={15} /> Download</a>
                  </div>
                )}

                {latest?.error_message && <p className="voiceover-error">{latest.error_message}</p>}

                <div className="voiceover-story-footer">
                  <span>{latest ? `Generated ${new Date(latest.created_at).toLocaleString()}` : "Ready to generate"}</span>
                  <div>
                    <button className="voiceover-button voiceover-button-light" onClick={() => runGenerate(script.id)} disabled={!!busy || !narration}>
                      {busy === String(script.id) ? <LoaderCircle className="spin" size={15} /> : <Play size={15} />}
                      {latest ? "Regenerate" : "Generate"}
                    </button>
                    {latest?.status === "completed" && !latest.is_approved && (
                      <button className="voiceover-button voiceover-button-primary" onClick={() => approve(latest.id)} disabled={!!busy}>
                        {busy === `approve-${latest.id}` ? <LoaderCircle className="spin" size={15} /> : <CheckCircle2 size={15} />}
                        Approve
                      </button>
                    )}
                  </div>
                </div>
                {audio.filter((item) => item.script_id === script.id).length > 1 && (
                  <details className="voiceover-versions">
                    <summary>Version history ({audio.filter((item) => item.script_id === script.id).length})</summary>
                    {audio.filter((item) => item.script_id === script.id).map((version) => (
                      <div key={version.id}>v{version.version} · {version.status} · {version.duration_seconds ?? "—"} sec {version.is_approved ? "· Approved" : ""}</div>
                    ))}
                  </details>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
