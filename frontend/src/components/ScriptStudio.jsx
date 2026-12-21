
import { useState } from "react";
import {
  Sparkles,
  RefreshCw,
  Save,
  CheckCircle2,
  FileText,
  LoaderCircle,
  AlertCircle,
  Clock,
} from "lucide-react";

import {
  generateEpisodeScripts,
  getEpisodeScripts,
  updateScript,
  regenerateScript,
  approveScript,
} from "../services/api";

export default function ScriptStudio() {
  const [episodeId, setEpisodeId] = useState("");
  const [scripts, setScripts] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState(null);

  const [loading, setLoading] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const selectedScript = scripts.find(
    (script) => script.id === selectedId
  );

  const busy = Boolean(loading);

  function selectScript(script) {
    setSelectedId(script.id);
    setDraft(JSON.parse(JSON.stringify(script.script_data)));
  }

  async function loadScripts() {
    if (!episodeId.trim()) {
      setError("Enter an episode ID first.");
      return;
    }

    setLoading("load");
    setError("");
    setNotice("");

    try {
      const result = await getEpisodeScripts(episodeId);
      const loadedScripts = result.scripts || [];

      setScripts(loadedScripts);

      if (loadedScripts.length > 0) {
        selectScript(loadedScripts[0]);
        setNotice(`${loadedScripts.length} scripts loaded.`);
      } else {
        setSelectedId(null);
        setDraft(null);
        setNotice("No scripts found. Generate scripts to begin.");
      }
    } catch (err) {
      setError(err.message || "Could not load scripts.");
    } finally {
      setLoading("");
    }
  }

  async function generateScripts(force = false) {
    if (!episodeId.trim()) {
      setError("Enter an episode ID first.");
      return;
    }

    setLoading(force ? "regenerate-all" : "generate");
    setError("");
    setNotice("");

    try {
      const result = await generateEpisodeScripts(
        episodeId,
        force
      );

      const loaded = await getEpisodeScripts(episodeId);
      const loadedScripts = loaded.scripts || [];

      setScripts(loadedScripts);

      if (loadedScripts.length > 0) {
        selectScript(loadedScripts[0]);
      }

      setNotice(
        `Generation completed: ${result.successful} successful, ` +
        `${result.failed} failed, ${result.skipped} skipped.`
      );

      if (result.failed > 0) {
        setError(
          result.results
            .filter((item) => item.status === "failed")
            .map((item) => `Article ${item.article_id}: ${item.error}`)
            .join(" | ")
        );
      }
    } catch (err) {
      setError(err.message || "Script generation failed.");
    } finally {
      setLoading("");
    }
  }

  function updateDraft(field, value) {
    setDraft((previous) => ({
      ...previous,
      [field]: value,
    }));
  }

  function updateScene(index, field, value) {
    setDraft((previous) => ({
      ...previous,
      scenes: previous.scenes.map((scene, sceneIndex) =>
        sceneIndex === index
          ? { ...scene, [field]: value }
          : scene
      ),
    }));
  }

  async function saveChanges() {
    if (!selectedScript || !draft) return;

    setLoading("save");
    setError("");
    setNotice("");

    try {
      const result = await updateScript(
        selectedScript.id,
        draft
      );

      const updated = result.script;

      setScripts((previous) =>
        previous.map((script) =>
          script.id === updated.id ? updated : script
        )
      );

      setDraft(updated.script_data);
      setNotice("Script saved successfully.");
    } catch (err) {
      setError(err.message || "Could not save script.");
    } finally {
      setLoading("");
    }
  }

  async function regenerateOne() {
    if (!selectedScript) return;

    setLoading("regenerate-one");
    setError("");
    setNotice("");

    try {
      const result = await regenerateScript(selectedScript.id);
      const updated = result.script;

      setScripts((previous) =>
        previous.map((script) =>
          script.id === updated.id ? updated : script
        )
      );

      selectScript(updated);
      setNotice("Story script regenerated successfully.");
    } catch (err) {
      setError(err.message || "Could not regenerate script.");
    } finally {
      setLoading("");
    }
  }

  async function approveCurrent() {
    if (!selectedScript) return;

    setLoading("approve");
    setError("");
    setNotice("");

    try {
      const result = await approveScript(selectedScript.id);
      const updated = result.script;

      setScripts((previous) =>
        previous.map((script) =>
          script.id === updated.id ? updated : script
        )
      );

      setNotice("Script approved successfully.");
    } catch (err) {
      setError(err.message || "Could not approve script.");
    } finally {
      setLoading("");
    }
  }

  return (
    <div className="script-studio">

      <div className="welcome-row">
        <div>
          <div className="eyebrow">AI CONTENT PRODUCTION</div>
          <h2>Script Studio</h2>
          <p>
            Generate, review and edit individual news scripts.
          </p>
        </div>
      </div>

      <div className="panel script-control-panel">
        <div className="script-control-heading">
          <div>
            <strong>Episode workspace</strong>
            <span>
              Load an episode containing five selected stories.
            </span>
          </div>
          <FileText size={22} />
        </div>

        <div className="script-control-row">
          <label>
            Episode ID
            <input
              type="number"
              min="1"
              value={episodeId}
              onChange={(event) => setEpisodeId(event.target.value)}
              placeholder="Enter episode ID"
            />
          </label>

          <button
            className="button button-secondary"
            disabled={busy}
            onClick={loadScripts}
          >
            {loading === "load"
              ? <LoaderCircle className="spin" size={15} />
              : <RefreshCw size={15} />}
            Load scripts
          </button>

          <button
            className="button button-primary"
            disabled={busy}
            onClick={() => generateScripts(false)}
          >
            {loading === "generate"
              ? <LoaderCircle className="spin" size={15} />
              : <Sparkles size={15} />}
            Generate scripts
          </button>

          <button
            className="button button-secondary"
            disabled={busy || scripts.length === 0}
            onClick={() => generateScripts(true)}
          >
            <RefreshCw size={15} />
            Regenerate all
          </button>
        </div>
      </div>

      {error && (
        <div className="alert alert-error">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="alert alert-success">
          <CheckCircle2 size={17} />
          <span>{notice}</span>
        </div>
      )}

      <div className="script-workspace">

        <div className="panel script-list-panel">
          <div className="script-list-heading">
            <div>
              <strong>Episode scripts</strong>
              <span>{scripts.length} scripts loaded</span>
            </div>
            <span className="script-count">
              {scripts.length}/5
            </span>
          </div>

          {scripts.length === 0 ? (
            <div className="empty-state">
              <FileText size={24} />
              <p>
                Load an episode or generate its scripts to begin.
              </p>
            </div>
          ) : (
            <div className="script-list">
              {scripts.map((script, index) => (
                <button
                  key={script.id}
                  className={`script-list-item ${
                    selectedId === script.id
                      ? "script-list-active"
                      : ""
                  }`}
                  onClick={() => selectScript(script)}
                >
                  <span className="script-list-number">
                    {String(index + 1).padStart(2, "0")}
                  </span>

                  <span className="script-list-copy">
                    <strong>
                      {script.script_data?.hook || `Story ${index + 1}`}
                    </strong>
                    <small>
                      Version {script.version} · {script.status}
                    </small>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="panel script-editor-panel">

          {!selectedScript || !draft ? (
            <div className="empty-state">
              <FileText size={27} />
              <p>Select a story to open its script editor.</p>
            </div>
          ) : (
            <>
              <div className="script-editor-heading">
                <div>
                  <div className="eyebrow">SCRIPT EDITOR</div>
                  <h3>
                    Story #{scripts.findIndex(
                      (item) => item.id === selectedId
                    ) + 1}
                  </h3>
                  <span>Version {selectedScript.version}</span>
                </div>

                <span className={`script-status ${
                  selectedScript.status === "approved"
                    ? "status-success"
                    : "status-neutral"
                }`}>
                  {selectedScript.status}
                </span>
              </div>

              <div className="script-field">
                <label>Opening hook</label>
                <textarea
                  rows={2}
                  value={draft.hook || ""}
                  onChange={(event) =>
                    updateDraft("hook", event.target.value)
                  }
                />
              </div>

              <div className="script-field">
                <label>Complete narration</label>
                <textarea
                  rows={9}
                  value={draft.narration || ""}
                  onChange={(event) =>
                    updateDraft("narration", event.target.value)
                  }
                />
              </div>

              <div className="script-field">
                <label>Closing line</label>
                <textarea
                  rows={2}
                  value={draft.closing_line || ""}
                  onChange={(event) =>
                    updateDraft("closing_line", event.target.value)
                  }
                />
              </div>

              <div className="script-duration">
                <span>
                  <Clock size={15} /> Estimated duration
                </span>
                <strong>
                  {draft.estimated_duration_seconds || 0} seconds
                </strong>
              </div>

              <div className="section-heading">
                <div>
                  <h2>Storyboard scenes</h2>
                  <p>
                    Edit narration and visual directions scene by scene.
                  </p>
                </div>
              </div>

              {(draft.scenes || []).map((scene, index) => (
                <div className="script-scene" key={index}>
                  <div className="script-scene-heading">
                    <strong>
                      Scene {scene.scene_number || index + 1}
                    </strong>
                    <span>{scene.duration_seconds}s</span>
                  </div>

                  <div className="script-field">
                    <label>Scene narration</label>
                    <textarea
                      rows={3}
                      value={scene.narration || ""}
                      onChange={(event) =>
                        updateScene(
                          index,
                          "narration",
                          event.target.value
                        )
                      }
                    />
                  </div>

                  <div className="script-field">
                    <label>Visual direction</label>
                    <textarea
                      rows={2}
                      value={scene.visual_direction || ""}
                      onChange={(event) =>
                        updateScene(
                          index,
                          "visual_direction",
                          event.target.value
                        )
                      }
                    />
                  </div>

                  <div className="script-field">
                    <label>On-screen text</label>
                    <input
                      value={scene.on_screen_text || ""}
                      onChange={(event) =>
                        updateScene(
                          index,
                          "on_screen_text",
                          event.target.value
                        )
                      }
                    />
                  </div>
                </div>
              ))}

              <div className="script-editor-actions">
                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={regenerateOne}
                >
                  <RefreshCw size={15} />
                  Regenerate story
                </button>

                <button
                  className="button button-secondary"
                  disabled={busy}
                  onClick={saveChanges}
                >
                  {loading === "save"
                    ? <LoaderCircle className="spin" size={15} />
                    : <Save size={15} />}
                  Save edits
                </button>

                <button
                  className="button button-primary"
                  disabled={
                    busy || selectedScript.status === "approved"
                  }
                  onClick={approveCurrent}
                >
                  {loading === "approve"
                    ? <LoaderCircle className="spin" size={15} />
                    : <CheckCircle2 size={15} />}
                  Approve script
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
