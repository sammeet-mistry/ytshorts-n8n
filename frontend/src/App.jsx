
import { useCallback, useEffect, useState } from "react";
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowRight, BarChart3,
  CheckCircle2, ChevronRight, Clock3, Database, FileCheck2,
  Globe2, LayoutDashboard, LoaderCircle, Menu, Newspaper,
  Play, RefreshCw, Search, Settings, ShieldCheck, Sparkles,
  SquareStop, Video, X
} from "lucide-react";
import {
  getArticles, getCandidates, getEventGroups, getNewsStats,
  getScoringProgress, getExtractionProgress, getTopNews,
  collectNews, startScoring, startExtraction, analyzeEvents,
  stopExtraction, previewNewsCleanup, deleteOldNews
} from "./services/api";
import "./App.css";

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "newsroom", label: "Newsroom", icon: Newspaper },
  { id: "verification", label: "Verification", icon: ShieldCheck },
  { id: "selection", label: "Story selection", icon: FileCheck2 },
  { id: "studio", label: "Video studio", icon: Video },
];

function formatDate(value) {
  if (!value) return "Not available";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? String(value)
    : date.toLocaleString("en-IN", {
        day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit"
      });
}

function Status({ value }) {
  const status = String(value || "pending").toLowerCase();
  const styles = {
    completed: "success",
    verified: "success",
    running: "running",
    failed: "danger",
    stopped: "warning",
    candidate_corroborated: "success",
  };
  return (
    <span className={`status status-${styles[status] || "neutral"}`}>
      <span className="status-dot" />
      {status.replaceAll("_", " ")}
    </span>
  );
}

function StatCard({ label, value, detail, icon: Icon }) {
  return (
    <article className="stat-card">
      <div className="stat-card-top">
        <span>{label}</span>
        <span className="stat-icon"><Icon size={18} /></span>
      </div>
      <div className="stat-value">{value ?? "—"}</div>
      <div className="stat-detail">{detail}</div>
    </article>
  );
}

function ProgressCard({ title, progress, description }) {
  const running = progress?.status === "running";
  const failed = progress?.status === "failed";
  const isScoring = title.toLowerCase().includes("scoring");

  // The scoring API calls these fields total_analyzed and
  // remaining_to_analyze. Extraction uses total_extracted and
  // remaining_unextracted.
  const processed = isScoring
    ? progress?.total_analyzed
    : progress?.total_extracted;
  const remaining = isScoring
    ? progress?.remaining_to_analyze
    : progress?.remaining_unextracted;

  const total = Number(progress?.total_in_pool || 0);
  const completedCount = Math.max(0, total - Number(remaining ?? total));
  const percentage = total > 0
    ? Math.min(100, Math.round((completedCount / total) * 100))
    : progress?.status === "completed" ? 100 : 0;

  return (
    <article className="panel progress-card">
      <div className="panel-heading">
        <div>
          <h3>{title}</h3>
          <p>{description}</p>
        </div>
        <Status value={progress?.status} />
      </div>
      <div className="progress-numbers">
        <strong>{processed ?? 0}</strong>
        <span>{isScoring ? "articles analysed" : "articles extracted"}</span>
      </div>
      <div className="progress-track">
        <div
          className={`progress-fill ${failed ? "progress-failed" : ""}`}
          style={{
            width: `${percentage}%`,
          }}
        />
      </div>
      <div className="progress-footer">
        <span>{progress?.batches_completed ?? 0} batches completed</span>
        <span>{remaining ?? "—"} remaining</span>
      </div>
      {progress?.error && <p className="error-text">{progress.error}</p>}
    </article>
  );
}

function EmptyState({ message }) {
  return (
    <div className="empty-state">
      <Database size={24} />
      <p>{message}</p>
    </div>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState("overview");
  const [stats, setStats] = useState(null);
  const [articles, setArticles] = useState([]);
  const [topNews, setTopNews] = useState([]);
  const [groups, setGroups] = useState([]);
  const [candidates, setCandidates] = useState([]);
  const [scoring, setScoring] = useState(null);
  const [extraction, setExtraction] = useState(null);
  const [search, setSearch] = useState("");
  const [newsHours, setNewsHours] = useState("24");
  const [cleanupHours, setCleanupHours] = useState("24");
  const [cleanupPreview, setCleanupPreview] = useState(null);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [busy, setBusy] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mobileMenu, setMobileMenu] = useState(false);

  const refreshData = useCallback(async () => {
    const results = await Promise.allSettled([
      getNewsStats(),
      getArticles(Number(newsHours) || null),
      getTopNews(),
      getEventGroups(),
      getCandidates(),
      getScoringProgress(),
      getExtractionProgress(),
    ]);

    const setters = [
      setStats, setArticles, setTopNews, setGroups,
      setCandidates, setScoring, setExtraction
    ];

    results.forEach((result, index) => {
      if (result.status === "fulfilled") {
        const value = result.value;
        if (index === 3) setters[index](value.groups || []);
        else setters[index](value);
      }
    });

    const failed = results.filter((result) => result.status === "rejected");
    if (failed.length === results.length) {
      setError("Unable to reach the backend. Check that FastAPI is running at http://127.0.0.1:8000.");
    } else {
      setError("");
    }

    setLoading(false);
  }, [newsHours]);

  useEffect(() => {
    refreshData();
    const timer = setInterval(refreshData, 5000);
    return () => clearInterval(timer);
  }, [refreshData]);

  async function runAction(name, action, successMessage) {
    setBusy(name);
    setNotice("");
    setError("");
    try {
      const result = await action();
      setNotice(result?.message || successMessage);
      await refreshData();
    } catch (err) {
      setError(err.message || "Something went wrong.");
    } finally {
      setBusy("");
    }
  }

  const filteredArticles = articles.filter((article) => {
    const term = search.toLowerCase();
    return (
      (article.title || "").toLowerCase().includes(term) ||
      (article.source || "").toLowerCase().includes(term) ||
      (article.state || "").toLowerCase().includes(term)
    );
  });

  const pageTitle = navigation.find((item) => item.id === activeTab)?.label || "Overview";

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileMenu ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark"><Globe2 size={23} /></div>
          <div>
            <div className="brand-name">INDIA <span>IN 5</span></div>
            <div className="brand-caption">EDITORIAL CONTROL ROOM</div>
          </div>
          <button className="mobile-close" onClick={() => setMobileMenu(false)}><X /></button>
        </div>

        <div className="sidebar-label">WORKSPACE</div>
        <nav className="nav-list">
          {navigation.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`nav-item ${activeTab === id ? "nav-active" : ""}`}
              onClick={() => { setActiveTab(id); setMobileMenu(false); }}
            >
              <Icon size={18} />
              <span>{label}</span>
              {activeTab === id && <ChevronRight size={16} className="nav-chevron" />}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="edition-card">
            <div className="edition-label">DAILY EDITION</div>
            <div className="edition-number">05 <span>/ 05</span></div>
            <p>Five stories. Five states. One day.</p>
          </div>
          <button className="nav-item settings-link" onClick={() => setActiveTab("settings")}>
            <Settings size={18} /><span>Settings</span>
          </button>
          <div className="sidebar-footer">
            <span className="online-indicator" />
            <span>Local system</span>
            <span className="version-label">v0.5.0</span>
          </div>
        </div>
      </aside>

      {mobileMenu && <button className="mobile-overlay" onClick={() => setMobileMenu(false)} />}

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button className="mobile-menu-button" onClick={() => setMobileMenu(true)}><Menu /></button>
            <div>
              <div className="breadcrumb">INDIA IN 5 STORIES <span>/</span> {pageTitle.toUpperCase()}</div>
              <h1>{pageTitle}</h1>
            </div>
          </div>
          <div className="topbar-right">
            <div className="system-status"><span className="online-indicator" /> Backend connection</div>
            <button className="icon-button" title="Refresh data" onClick={refreshData}>
              <RefreshCw size={17} />
            </button>
          </div>
        </header>

        <section className="page-content">
          {(error || notice) && (
            <div className={`alert ${error ? "alert-error" : "alert-success"}`}>
              {error ? <AlertCircle size={18} /> : <CheckCircle2 size={18} />}
              <span>{error || notice}</span>
              <button onClick={() => { setError(""); setNotice(""); }}><X size={16} /></button>
            </div>
          )}

          {activeTab === "overview" && (
            <>
              <div className="welcome-row">
                <div>
                  <div className="eyebrow">THURSDAY · EDITORIAL WORKSPACE</div>
                  <h2>Your newsroom at a glance.</h2>
                  <p>Monitor discovery, AI processing and verification from one place.</p>
                </div>
                <button className="button button-primary" disabled={!!busy}
                  onClick={() => runAction("collect", collectNews, "News collection completed.")}>
                  {busy === "collect" ? <LoaderCircle className="spin" size={17} /> : <ArrowDownToLine size={17} />}
                  Collect news
                </button>
              </div>

              <div className="stats-grid">
                <StatCard label="Articles collected" value={stats?.total_articles ?? "—"} detail="Stored in your database" icon={Newspaper} />
                <StatCard label="AI scored" value={stats?.scored_articles ?? "—"} detail={`${stats?.unscored_articles ?? "—"} awaiting scoring`} icon={Sparkles} />
                <StatCard label="Extracted" value={stats?.extracted_articles ?? "—"} detail={`${stats?.unextracted_articles ?? "—"} awaiting extraction`} icon={Database} />
                <StatCard label="Event groups" value={groups.length} detail="Grouped for verification" icon={ShieldCheck} />
              </div>

              <div className="section-heading">
                <div><h2>Processing pipeline</h2><p>Run and monitor your newsroom's AI workflows.</p></div>
              </div>

              <div className="pipeline-grid">
                <ProgressCard title="AI scoring" progress={scoring} description="Editorial importance assessment" />
                <ProgressCard title="Event extraction" progress={extraction} description="Location, category and event details" />
              </div>

              <div className="workflow-actions">
                <div className="workflow-action">
                  <div className="workflow-action-icon"><Sparkles /></div>
                  <div className="workflow-action-copy"><strong>Run AI scoring</strong><span>Score pending articles in small batches.</span></div>
                  <button className="button button-secondary" disabled={!!busy || scoring?.status === "running"}
                    onClick={() => runAction("score", () => startScoring(1), "Scoring started.")}>
                    <Play size={15} /> Start
                  </button>
                </div>
                <div className="workflow-action">
                  <div className="workflow-action-icon"><Database /></div>
                  <div className="workflow-action-copy"><strong>Extract event details</strong><span>Identify state, city, category and dates.</span></div>
                  <button className="button button-secondary" disabled={!!busy || extraction?.status === "running"}
                    onClick={() => runAction("extract", () => startExtraction(2), "Extraction started.")}>
                    <Play size={15} /> Start
                  </button>
                </div>
                <div className="workflow-action">
                  <div className="workflow-action-icon"><ShieldCheck /></div>
                  <div className="workflow-action-copy"><strong>Analyse verification</strong><span>Group related reports and find corroboration.</span></div>
                  <button className="button button-secondary" disabled={!!busy}
                    onClick={() => runAction("analyze", analyzeEvents, "Event analysis completed.")}>
                    <Play size={15} /> Analyse
                  </button>
                </div>
                {extraction?.status === "running" && (
                  <div className="workflow-action">
                    <div className="workflow-action-icon"><SquareStop /></div>
                    <div className="workflow-action-copy"><strong>Stop extraction</strong><span>Finish the current batch before stopping.</span></div>
                    <button className="button button-danger" disabled={!!busy}
                      onClick={() => runAction("stop", stopExtraction, "Extraction stop requested.")}>
                      <SquareStop size={15} /> Stop
                    </button>
                  </div>
                )}
              </div>

              <div className="section-heading section-heading-spaced">
                <div><h2>Top-scoring stories</h2><p>Highest importance scores currently in your database.</p></div>
                <button className="text-button" onClick={() => setActiveTab("selection")}>View all <ArrowRight size={15} /></button>
              </div>
              <TopNewsList articles={topNews.slice(0, 5)} />
            </>
          )}

          {activeTab === "newsroom" && (
            <>
              <div className="welcome-row">
                <div><div className="eyebrow">NEWS DISCOVERY</div><h2>Collected articles</h2><p>Browse the articles currently stored in your database.</p></div>
                <button className="button button-primary" disabled={!!busy}
                  onClick={() => runAction("collect", collectNews, "News collection completed.")}>
                  <ArrowDownToLine size={17} /> Collect news
                </button>
              </div>
              <div className="toolbar newsroom-toolbar">
                <div className="search-box"><Search size={17} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search title, source or state..." /></div>
                <div className="newsroom-filters">
                  <label className="filter-control">Show
                    <select value={newsHours} onChange={(e) => setNewsHours(e.target.value)}>
                      <option value="24">Last 24 hours</option>
                      <option value="1">Last hour</option>
                      <option value="6">Last 6 hours</option>
                      <option value="12">Last 12 hours</option>
                      <option value="48">Last 48 hours</option>
                      <option value="168">Last 7 days</option>
                      <option value="">All stored news</option>
                    </select>
                  </label>
                  <span className="result-count">{filteredArticles.length} articles</span>
                </div>
              </div>
              <div className="panel cleanup-panel">
                <div className="cleanup-copy">
                  <strong>Clear older news</strong>
                  <span>Delete articles older than the selected age. Articles used in generated episodes are always protected.</span>
                </div>
                <div className="cleanup-actions">
                  <label className="filter-control">Delete older than
                    <select value={cleanupHours} onChange={(e) => { setCleanupHours(e.target.value); setCleanupPreview(null); setShowDeleteConfirm(false); }}>
                      <option value="1">1 hour</option>
                      <option value="6">6 hours</option>
                      <option value="12">12 hours</option>
                      <option value="24">24 hours</option>
                      <option value="48">48 hours</option>
                      <option value="168">7 days</option>
                      <option value="720">30 days</option>
                    </select>
                  </label>
                  <button className="button button-secondary" disabled={!!busy} onClick={async () => {
                    setBusy("cleanup-preview"); setError(""); setNotice("");
                    try { setCleanupPreview(await previewNewsCleanup(Number(cleanupHours))); setShowDeleteConfirm(false); }
                    catch (err) { setError(err.message || "Could not preview cleanup."); }
                    finally { setBusy(""); }
                  }}>{busy === "cleanup-preview" ? <LoaderCircle className="spin" size={15} /> : <Search size={15} />} Preview</button>
                  <button className="button button-danger" disabled={!!busy || !cleanupPreview?.deletable_articles} onClick={() => setShowDeleteConfirm(true)}>Delete old news</button>
                </div>
                {cleanupPreview && <div className="cleanup-preview">
                  <span><strong>{cleanupPreview.deletable_articles}</strong> articles will be deleted</span>
                  <span><strong>{cleanupPreview.protected_episode_articles}</strong> episode-linked articles will be kept</span>
                  {showDeleteConfirm && <div className="cleanup-confirm">
                    <span>Confirm permanent deletion of {cleanupPreview.deletable_articles} articles?</span>
                    <button className="button button-danger" disabled={!!busy} onClick={() => runAction("cleanup", () => deleteOldNews(Number(cleanupHours)), "Old news deleted.")}>Yes, delete permanently</button>
                    <button className="button button-secondary" onClick={() => setShowDeleteConfirm(false)}>Cancel</button>
                  </div>}
                </div>}
              </div>
              <div className="panel table-panel">
                {loading ? <EmptyState message="Loading articles..." /> : filteredArticles.length === 0 ? <EmptyState message="No matching articles found." /> : (
                  <div className="table-scroll">
                    <table>
                      <thead><tr><th>ARTICLE</th><th>STATE</th><th>SOURCE</th><th>SCORE</th><th>EXTRACTION</th><th>VERIFICATION</th></tr></thead>
                      <tbody>
                        {filteredArticles.map((article) => (
                          <tr key={article.id}>
                            <td className="article-title-cell"><a href={article.url} target="_blank" rel="noreferrer">{article.title}</a><small>Updated {formatDate(article.latest_update_at)}</small></td>
                            <td>{article.state || "—"}</td>
                            <td>{article.source || "—"}</td>
                            <td><strong>{article.importance_score ?? "—"}</strong></td>
                            <td><Status value={article.extraction_status} /></td>
                            <td><Status value={article.verification_status} /></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </>
          )}

          {activeTab === "verification" && (
            <>
              <div className="welcome-row">
                <div><div className="eyebrow">EVENT VALIDATION</div><h2>Verification centre</h2><p>Inspect event groups and independent-source corroboration candidates.</p></div>
                <button className="button button-primary" disabled={!!busy}
                  onClick={() => runAction("analyze", analyzeEvents, "Event analysis completed.")}>
                  {busy === "analyze" ? <LoaderCircle className="spin" size={17} /> : <ShieldCheck size={17} />}
                  Analyse events
                </button>
              </div>
              <div className="stats-grid verification-stats">
                <StatCard label="Event groups" value={groups.length} detail="Analysed event clusters" icon={Database} />
                <StatCard label="Corroboration candidates" value={candidates.length} detail="Awaiting editorial review" icon={CheckCircle2} />
              </div>
              <div className="section-heading"><div><h2>Corroboration candidates</h2><p>Events identified by the verification engine.</p></div></div>
              {candidates.length === 0 ? <div className="panel"><EmptyState message="No corroboration candidates are currently available." /></div> : (
                <div className="verification-list">
                  {candidates.map((item) => (
                    <article className="panel verification-card" key={item.id}>
                      <div className="verification-card-top"><Status value={item.verification_status} /><strong>{item.importance_score ?? "—"} / 100</strong></div>
                      <h3>{item.title}</h3>
                      <p>{[item.city, item.state, item.category].filter(Boolean).join(" · ") || "Location not extracted"}</p>
                      <div className="source-chips">{(item.sources || []).map((source, i) => <span key={`${source}-${i}`}>{source}</span>)}</div>
                      {item.verification_notes && <div className="verification-notes">{item.verification_notes}</div>}
                    </article>
                  ))}
                </div>
              )}
              <div className="section-heading section-heading-spaced"><div><h2>Event groups</h2><p>Reports grouped by the verification engine.</p></div></div>
              {groups.length === 0 ? <div className="panel"><EmptyState message="No event groups found. Run event analysis to begin." /></div> : (
                <div className="verification-list">
                  {groups.map((group) => (
                    <article className="panel verification-card" key={group.event_fingerprint}>
                      <div className="verification-card-top"><Status value={group.verification_status} /><span>{group.source_count ?? 0} corroborating sources</span></div>
                      <h3>{group.title || "Event group"}</h3>
                      <p>{[group.city, group.state, group.category].filter(Boolean).join(" · ") || "Location not extracted"}</p>
                      <div className="source-chips">{(group.sources || []).map((source, i) => <span key={`${source}-${i}`}>{source}</span>)}</div>
                      <details><summary>View {group.articles?.length || 0} linked articles</summary>
                        <ul className="linked-articles">{(group.articles || []).map((article) => <li key={article.id}><a href={article.url} target="_blank" rel="noreferrer">{article.title}</a><small>{article.source} · Match: {article.match_score ?? "—"}</small></li>)}</ul>
                      </details>
                    </article>
                  ))}
                </div>
              )}
            </>
          )}

          {activeTab === "selection" && (
            <>
              <div className="welcome-row"><div><div className="eyebrow">EDITORIAL PRIORITISATION</div><h2>Story selection</h2><p>Review the highest-scoring articles before selecting the five-state edition.</p></div></div>
              <div className="notice-panel"><AlertCircle size={19} /><span>These are AI-ranked suggestions, not approved stories. The five-distinct-state rule and human editorial approval still need to be applied.</span></div>
              <TopNewsList articles={topNews} />
            </>
          )}

          {activeTab === "studio" && (
            <ComingSoon icon={Video} title="Video studio" description="The production workspace will bring together storyboards, map animations, narration, subtitles and video rendering." />
          )}

          {activeTab === "settings" && (
            <div className="settings-page">
              <div className="eyebrow">CONFIGURATION</div><h2>System settings</h2><p>Local development environment.</p>
              <div className="panel settings-card"><div><strong>Backend API</strong><span>FastAPI development server</span></div><code>http://127.0.0.1:8000</code></div>
              <div className="panel settings-card"><div><strong>Frontend</strong><span>React + Vite development server</span></div><code>http://localhost:5173</code></div>
              <div className="panel settings-card"><div><strong>Data refresh</strong><span>Dashboard refreshes automatically every 5 seconds.</span></div><Status value={error ? "failed" : "completed"} /></div>
            </div>
          )}
        </section>

        <footer className="main-footer"><span>publicnewsbrief</span><span>5 STATES · 5 STORIES · 1 DAY</span></footer>
      </main>
    </div>
  );
}

function TopNewsList({ articles }) {
  if (!articles?.length) return <div className="panel"><EmptyState message="No scored articles available yet. Run AI scoring first." /></div>;
  return (
    <div className="panel top-news-list">
      {articles.map((article, index) => (
        <div className="top-news-row" key={article.id}>
          <div className="rank-number">{String(index + 1).padStart(2, "0")}</div>
          <div className="top-news-copy">
            <a href={article.url} target="_blank" rel="noreferrer">{article.title}</a>
            <span>{[article.source, article.city, article.state, article.category].filter(Boolean).join(" · ")}</span>
          </div>
          <div className="score-pill">{article.importance_score ?? "—"}<small>/100</small></div>
        </div>
      ))}
    </div>
  );
}

function ComingSoon({ icon: Icon, title, description }) {
  return (
    <div className="coming-soon panel">
      <div className="coming-icon"><Icon size={30} /></div>
      <div className="eyebrow">NEXT PRODUCTION MODULE</div>
      <h2>{title}</h2>
      <p>{description}</p>
      <span className="coming-label"><Clock3 size={14} /> Under development</span>
    </div>
  );
}
