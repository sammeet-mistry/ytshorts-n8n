import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, ExternalLink, MapPin, RefreshCw, Save } from "lucide-react";
import { getLocationReview, getLocationStats, updateArticleLocation } from "./services/api";
import "./LocationReview.css";

const STATES = [
  "Andhra Pradesh","Arunachal Pradesh","Assam","Bihar","Chhattisgarh","Goa","Gujarat",
  "Haryana","Himachal Pradesh","Jharkhand","Karnataka","Kerala","Madhya Pradesh",
  "Maharashtra","Manipur","Meghalaya","Mizoram","Nagaland","Odisha","Punjab",
  "Rajasthan","Sikkim","Tamil Nadu","Telangana","Tripura","Uttar Pradesh",
  "Uttarakhand","West Bengal"
];
const UTS = ["Andaman and Nicobar Islands","Chandigarh","Dadra and Nagar Haveli and Daman and Diu","Delhi","Jammu and Kashmir","Ladakh","Lakshadweep","Puducherry"];
const ALL_LOCATIONS = [...STATES, ...UTS];
const SCOPES = [
  ["state","State-specific"],["city","City-specific"],["multi_state","Multiple states"],
  ["union_territory","Union Territory"],["national","National"],["international","International"],["unknown","Unknown / insufficient evidence"]
];

function initialDraft(article) {
  let states = article.detected_states || [];
  if (typeof states === "string") {
    try { states = JSON.parse(states); } catch { states = []; }
  }
  return {
    geo_scope: article.geo_scope || (article.state ? "state" : "unknown"),
    state: article.state || "",
    city: article.city || "",
    detected_states: Array.isArray(states) ? states.join(", ") : "",
    review_note: article.location_review_note || ""
  };
}

export default function LocationReview() {
  const [stats, setStats] = useState(null);
  const [articles, setArticles] = useState([]);
  const [filter, setFilter] = useState("needs_review");
  const [drafts, setDrafts] = useState({});
  const [saving, setSaving] = useState({});
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [statsData, queueData] = await Promise.all([
        getLocationStats(),
        getLocationReview(filter)
      ]);
      setStats(statsData);
      setArticles(queueData.articles || []);
      setDrafts(current => {
        const next = { ...current };
        (queueData.articles || []).forEach(article => {
          if (!next[article.id]) next[article.id] = initialDraft(article);
        });
        return next;
      });
    } catch (err) {
      setError(err.message || "Could not load location review data.");
    } finally { setLoading(false); }
  }, [filter]);

  useEffect(() => { refresh(); }, [refresh]);

  const changeDraft = (id, field, value) => {
    setDrafts(current => ({ ...current, [id]: { ...current[id], [field]: value } }));
  };

  const save = async (article) => {
    const draft = drafts[article.id] || initialDraft(article);
    setSaving(current => ({ ...current, [article.id]: true }));
    setMessage(""); setError("");
    try {
      const states = draft.detected_states.split(",").map(value => value.trim()).filter(Boolean);
      await updateArticleLocation(article.id, {
        geo_scope: draft.geo_scope,
        state: draft.state || null,
        city: draft.city || null,
        detected_states: states,
        review_note: draft.review_note || null
      });
      setMessage("Article #" + article.id + " location classification saved.");
      await refresh();
    } catch (err) {
      setError("Article #" + article.id + ": " + (err.message || "Save failed."));
    } finally {
      setSaving(current => ({ ...current, [article.id]: false }));
    }
  };

  return (
    <div className="location-review-page">
      <div className="welcome-row">
        <div>
          <div className="eyebrow">GEOGRAPHIC CLASSIFICATION</div>
          <h2>Location intelligence</h2>
          <p>Review AI-detected locations, correct the geographical scope, and preserve a record of manual decisions.</p>
        </div>
        <button className="button button-secondary" onClick={refresh} disabled={loading}>
          <RefreshCw size={16} /> Refresh
        </button>
      </div>

      <div className="stats-grid location-stats">
        <article className="stat-card"><div className="stat-card-top"><span>All articles</span><MapPin size={17}/></div><div className="stat-value">{stats?.total_articles ?? "—"}</div><div className="stat-detail">Stored in the news database</div></article>
        <article className="stat-card"><div className="stat-card-top"><span>Needs review</span><AlertCircle size={17}/></div><div className="stat-value">{stats?.needs_review ?? "—"}</div><div className="stat-detail">Unknown or pending classification</div></article>
        <article className="stat-card"><div className="stat-card-top"><span>AI classified</span><MapPin size={17}/></div><div className="stat-value">{stats?.ai_classified ?? "—"}</div><div className="stat-detail">Location extracted automatically</div></article>
        <article className="stat-card"><div className="stat-card-top"><span>Manually verified</span><CheckCircle2 size={17}/></div><div className="stat-value">{stats?.manually_verified ?? "—"}</div><div className="stat-detail">Reviewed and saved by an editor</div></article>
      </div>

      <div className="panel location-review-toolbar">
        <div><strong>Article review queue</strong><p>AI classifications are suggestions. Check the source before confirming a location.</p></div>
        <select value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="needs_review">Needs review</option>
          <option value="ai_classified">AI classified</option>
          <option value="manually_verified">Manually verified</option>
          <option value="all">All articles</option>
        </select>
      </div>

      {message && <div className="alert alert-success">{message}</div>}
      {error && <div className="alert alert-error">{error}</div>}
      {loading && !articles.length ? <div className="panel">Loading location records…</div> :
        articles.length === 0 ? <div className="panel location-empty">No articles in this queue.</div> :
        <div className="location-review-list">
          {articles.map(article => {
            const draft = drafts[article.id] || initialDraft(article);
            const isUT = draft.geo_scope === "union_territory";
            const locationOptions = isUT ? UTS : ALL_LOCATIONS;
            return (
              <article className="panel location-review-card" key={article.id}>
                <div className="location-card-heading">
                  <span className="location-article-id">ARTICLE #{article.id}</span>
                  <span className={"location-status location-status-" + (article.location_status || "pending")}>{(article.location_status || "pending").replaceAll("_"," ")}</span>
                </div>
                <h3>{article.title}</h3>
                <div className="location-article-meta">{article.source || "Unknown source"} · Extraction: {article.extraction_status || "pending"}</div>
                {article.summary && <p className="location-summary">{article.summary}</p>}
                <div className="location-evidence">
                  <strong>AI suggestion:</strong> {article.geo_scope || "unknown"} · {article.ai_state || article.state || "No state identified"} · Confidence: {article.location_confidence == null ? "not available" : Math.round(article.location_confidence * 100) + "%"}
                  {article.location_evidence && <p>{article.location_evidence}</p>}
                </div>
                <div className="location-edit-grid">
                  <label>Geographical classification
                    <select value={draft.geo_scope} onChange={event => changeDraft(article.id,"geo_scope",event.target.value)}>
                      {SCOPES.map(([value,label]) => <option value={value} key={value}>{label}</option>)}
                    </select>
                  </label>
                  {["state","city","union_territory"].includes(draft.geo_scope) && <label>{isUT ? "Union Territory" : "State"}
                    <select value={draft.state} onChange={event => {
                      const value = event.target.value;
                      changeDraft(article.id, "state", value);
                      if (UTS.includes(value)) {
                        changeDraft(article.id, "geo_scope", "union_territory");
                      } else if (draft.geo_scope === "union_territory") {
                        changeDraft(article.id, "geo_scope", "state");
                      }
                    }}>
                      <option value="">Select location</option>
                      {locationOptions.map(value => <option key={value} value={value}>{value}</option>)}
                    </select>
                  </label>}
                  {draft.geo_scope === "city" && <label>City
                    <input value={draft.city} onChange={event => changeDraft(article.id,"city",event.target.value)} placeholder="Enter city"/>
                  </label>}
                  {draft.geo_scope === "multi_state" && <label className="location-wide-field">States (comma-separated)
                    <input value={draft.detected_states} onChange={event => changeDraft(article.id,"detected_states",event.target.value)} placeholder="Maharashtra, Gujarat"/>
                  </label>}
                  <label className="location-wide-field">Review note
                    <input value={draft.review_note} onChange={event => changeDraft(article.id,"review_note",event.target.value)} placeholder="Evidence or reason for this classification"/>
                  </label>
                </div>
                <div className="location-card-actions">
                  <a href={article.url} target="_blank" rel="noreferrer">Open original article <ExternalLink size={14}/></a>
                  <button className="button button-primary" onClick={() => save(article)} disabled={!!saving[article.id]}>
                    <Save size={15}/>{saving[article.id] ? "Saving…" : "Save classification"}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      }
    </div>
  );
}
