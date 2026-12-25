import React, { useCallback, useEffect, useState } from "react";
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowRight, ArrowUp, AudioLines,
  CheckCircle2, ChevronRight, Database, FileCheck2,
  LayoutDashboard, LoaderCircle, Menu, Newspaper,
  Play, RefreshCw, Search, Settings, ShieldCheck, Sparkles, MapPinned,
  SquareStop, Video, X
} from "lucide-react";

import {
  getArticles, getCandidates, getEventGroups, getNewsStats,
  getScoringProgress, getExtractionProgress, getTopNews,
  collectNews, startScoring, startExtraction, analyzeEvents,
  stopExtraction, stopScoring, getSelectionCandidates, saveEpisodeDraft,
  approveEpisode, getEpisodes, generateEpisode, getTrendingArticles,
  getArticleAnalytics, searchNews
} from "./services/api";

import "./App.css";
import NewsroomCleanup from "./NewsroomCleanup";
import ScriptStudio from "./ScriptStudio";
import VideoStudio from "./VideoStudio";
import EpisodeManagement from "./EpisodeManagement";
import LocationReview from "./LocationReview";
import CollectionStudio from "./CollectionStudio";
import VoiceoverStudio from "./VoiceoverStudio";

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "newsroom", label: "Newsroom", icon: Newspaper },
  { id: "collection", label: "Collection Studio", icon: ArrowDownToLine },
  { id: "trending", label: "Trending intelligence", icon: Activity },
  { id: "verification", label: "Verification", icon: ShieldCheck },
  { id: "locations", label: "Location intelligence", icon: MapPinned },
  { id: "selection", label: "Story selection", icon: FileCheck2 },
  { id: "episodes", label: "Episode management", icon: Database },
  { id: "scripts", label: "Script Studio", icon: FileCheck2 },
  { id: "studio", label: "Video studio", icon: Video },
  { id: "voiceover", label: "Voiceover Studio", icon: AudioLines },
];

function formatDate(value) {
  if (!value) return "Not available";
  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? String(value)
    : date.toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      });
}

function Status({ value }) {
  const status = String(value || "pending").toLowerCase();

  const styles = {
    completed: "success",
    verified: "success",
    ready: "success",
    auto_verified: "success",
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
  const failed = progress?.status === "failed";
  const hasProgressPercent =
    progress?.progress_percent !== null &&
    progress?.progress_percent !== undefined &&
    Number.isFinite(Number(progress.progress_percent));
  const percent = hasProgressPercent
    ? Math.max(0, Math.min(100, Number(progress.progress_percent)))
    : progress?.status === "completed" ? 100 : 0;
  const processed = progress?.total_scored ?? progress?.total_extracted ?? 0;
  const remaining = progress?.remaining_unscored ?? progress?.remaining_unextracted;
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
        <strong>{processed}</strong>
        <span>processed this run · {percent.toFixed(1)}%</span>
      </div>

      <div className="progress-track">
        <div
          className={`progress-fill ${failed ? "progress-failed" : ""}`}
          style={{
            width: String(percent) + "%",
          }}
        />
      </div>

      <div className="progress-footer">
        <span>{progress?.batches_completed ?? 0} batches completed</span>
        <span>
          {remaining ?? "—"} remaining
        </span>
      </div>

      {progress?.error && (
        <p className="error-text">{progress.error}</p>
      )}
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
  const [trendingArticles, setTrendingArticles] = useState([]);
  const [articleAnalytics, setArticleAnalytics] = useState({});
  const [analyticsLoading, setAnalyticsLoading] = useState({});
  const [topNews, setTopNews] = useState([]);
  const [groups, setGroups] = useState([]);
  const [candidates, setCandidates] = useState([]);
  const [scoring, setScoring] = useState(null);
  const [extraction, setExtraction] = useState(null);

  const [currentEpisode, setCurrentEpisode] = useState(null);

  const [search, setSearch] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [searchTotal, setSearchTotal] = useState(0);
  const [searchLoading, setSearchLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mobileMenu, setMobileMenu] = useState(false);
  const [showScrollTop, setShowScrollTop] = useState(false);

  const refreshData = useCallback(async () => {
    const results = await Promise.allSettled([
      getNewsStats(),
      getArticles(),
      getTopNews(),
      getEventGroups(),
      getCandidates(),
      getScoringProgress(),
      getExtractionProgress(),
      getEpisodes(),
      getTrendingArticles(),
    ]);

    const setters = [
      setStats,
      setArticles,
      setTopNews,
      setGroups,
      setCandidates,
      setScoring,
      setExtraction,
    ];

    results.slice(0, 7).forEach((result, index) => {
      if (result.status !== "fulfilled") return;

      const value = result.value;

      if (index === 3) {
        setters[index](value.groups || []);
      } else if (index === 4) {
        setters[index](
          Array.isArray(value) ? value : value.candidates || []
        );
      } else {
        setters[index](value);
      }
    });

    const trendingResult = results[8];
    if (trendingResult.status === "fulfilled") {
      setTrendingArticles(trendingResult.value.articles || []);
    }

    const episodeResult = results[7];

    if (episodeResult.status === "fulfilled") {
      const data = episodeResult.value;
      const episodes = Array.isArray(data)
        ? data
        : data.episodes || [];

      if (episodes.length > 0) {
        setCurrentEpisode((previous) => {
          if (previous) {
            const matching = episodes.find(
              (item) => item.id === previous.id
            );
            return matching || episodes[0];
          }
          return episodes[0];
        });
      }
    }

    const failed = results.filter(
      (result) => result.status === "rejected"
    );

    if (failed.length === results.length) {
      setError(
        "Unable to reach the backend. Check that FastAPI is running at http://127.0.0.1:8000."
      );
    } else {
      setError("");
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    const initialTimer = setTimeout(refreshData, 0);
    const timer = setInterval(refreshData, 5000);
    return () => {
      clearTimeout(initialTimer);
      clearInterval(timer);
    };
  }, [refreshData]);

  useEffect(() => {
    if (activeTab !== "newsroom") return undefined;

    let cancelled = false;
    const timer = setTimeout(async () => {
      setSearchLoading(true);
      try {
        const result = await searchNews({
          q: search,
          limit: 50,
          offset: 0,
        });

        if (!cancelled) {
          setSearchResults(result.articles || []);
          setSearchTotal(result.total || 0);
        }
      } catch {
        if (!cancelled) {
          // Keep the existing newsroom usable if the new search endpoint
          // is unavailable during a staged deployment.
          const term = search.trim().toLowerCase();
          const fallback = articles.filter((article) =>
            [
              article.title,
              article.summary,
              article.source,
              article.state,
              article.city,
              article.district,
              article.category,
            ].some((value) => String(value || "").toLowerCase().includes(term))
          );
          setSearchResults(fallback);
          setSearchTotal(fallback.length);
        }
      } finally {
        if (!cancelled) setSearchLoading(false);
      }
    }, 300);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [activeTab, search, articles]);

  useEffect(() => {
    const handleScroll = () => setShowScrollTop(window.scrollY > 420);
    handleScroll();
    window.addEventListener("scroll", handleScroll, { passive: true });
    return () => window.removeEventListener("scroll", handleScroll);
  }, []);

  async function runAction(name, action, successMessage) {
    setBusy(name);
    setNotice("");
    setError("");

    try {
      const result = await action();
      setNotice(result?.message || successMessage);
      await refreshData();
      return result;
    } catch (err) {
      setError(err.message || "Something went wrong.");
      return null;
    } finally {
      setBusy("");
    }
  }

  async function loadArticleAnalytics(articleId) {
    setAnalyticsLoading((current) => ({ ...current, [articleId]: true }));
    try {
      const data = await getArticleAnalytics(articleId);
      setArticleAnalytics((current) => ({ ...current, [articleId]: data }));
    } catch (err) {
      setArticleAnalytics((current) => ({ ...current, [articleId]: { error: err.message || "Unable to load analytics." } }));
    } finally {
      setAnalyticsLoading((current) => ({ ...current, [articleId]: false }));
    }
  }

  async function createAutomaticEpisode() {
    const result = await runAction(
      "episode",
      generateEpisode,
      "Today's episode selection completed."
    );

    if (result) {
      const episode = result.episode || result;
      if (episode.id) setCurrentEpisode(episode);
    }
  }

  const filteredArticles = searchResults;

  const pageTitle =
    navigation.find((item) => item.id === activeTab)?.label ||
    "Overview";

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileMenu ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div>
            <div className="brand-name">Publicnewsbrief.com</div>
            <div className="brand-caption">NEWS INTELLIGENCE PLATFORM</div>
          </div>
          <button
            className="mobile-close"
            onClick={() => setMobileMenu(false)}
          >
            <X />
          </button>
        </div>

        <div className="sidebar-label">WORKSPACE</div>

        <nav className="nav-list">
          {navigation.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`nav-item ${
                activeTab === id ? "nav-active" : ""
              }`}
              onClick={() => {
                setActiveTab(id);
                setMobileMenu(false);
              }}
            >
              <Icon size={18} />
              <span>{label}</span>
              {activeTab === id && (
                <ChevronRight size={16} className="nav-chevron" />
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="edition-card">
            <div className="edition-label">DAILY EDITION</div>
            <div className="edition-number">05 <span>/ 05</span></div>
            <p>Five stories. One daily edition.</p>
          </div>

          <button
            className="nav-item settings-link"
            onClick={() => setActiveTab("settings")}
          >
            <Settings size={18} />
            <span>Settings</span>
          </button>

          <div className="sidebar-footer">
            <span className="online-indicator" />
            <span>Local system</span>
            <span className="version-label">v0.7.0</span>
          </div>
        </div>
      </aside>

      {mobileMenu && (
        <button
          className="mobile-overlay"
          onClick={() => setMobileMenu(false)}
        />
      )}

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="mobile-menu-button"
              onClick={() => setMobileMenu(true)}
            >
              <Menu />
            </button>

            <div>
              <div className="breadcrumb">
                PUBLICNEWSBRIEF.COM <span>/</span> {pageTitle.toUpperCase()}
              </div>
              <h1>{pageTitle}</h1>
            </div>
          </div>

          <div className="topbar-right">
            <div className="system-status">
              <span className="online-indicator" />
              Backend connection
            </div>
            <button
              className="icon-button"
              title="Refresh data"
              onClick={refreshData}
            >
              <RefreshCw size={17} />
            </button>
          </div>
        </header>

        <section className="page-content">
          {(error || notice) && (
            <div className={`alert ${error ? "alert-error" : "alert-success"}`}>
              {error ? <AlertCircle size={18} /> : <CheckCircle2 size={18} />}
              <span>{error || notice}</span>
              <button onClick={() => { setError(""); setNotice(""); }}>
                <X size={16} />
              </button>
            </div>
          )}

          {activeTab === "overview" && (
            <>
              <div className="welcome-row">
                <div>
                  <div className="eyebrow">EDITORIAL WORKSPACE</div>
                  <h2>Your newsroom at a glance.</h2>
                  <p>
                    Monitor discovery, AI processing and verification
                    from one place.
                  </p>
                </div>

                <button
                  className="button button-primary"
                  disabled={!!busy}
                  onClick={() => setActiveTab("collection")}
                >
                  {busy === "collect"
                    ? <LoaderCircle className="spin" size={17} />
                    : <ArrowDownToLine size={17} />}
                  Collect news
                </button>
              </div>

              <div className="stats-grid">
                <StatCard
                  label="Articles collected"
                  value={stats?.total_articles ?? "—"}
                  detail="Stored in your database"
                  icon={Newspaper}
                />
                <StatCard
                  label="AI scored"
                  value={stats?.scored_articles ?? "—"}
                  detail={`${stats?.unscored_articles ?? "—"} awaiting scoring`}
                  icon={Sparkles}
                />
                <StatCard
                  label="Extracted"
                  value={stats?.extracted_articles ?? "—"}
                  detail={`${stats?.unextracted_articles ?? "—"} awaiting extraction`}
                  icon={Database}
                />
                <StatCard
                  label="Event groups"
                  value={groups.length}
                  detail="Grouped for verification"
                  icon={ShieldCheck}
                />
              </div>

              <div className="section-heading">
                <div>
                  <h2>Processing pipeline</h2>
                  <p>Run and monitor your newsroom's AI workflows.</p>
                </div>
              </div>

              <div className="pipeline-grid">
                <ProgressCard
                  title="AI scoring"
                  progress={scoring}
                  description="Editorial importance assessment"
                />
                <ProgressCard
                  title="Event extraction"
                  progress={extraction}
                  description="Location, category and event details"
                />
              </div>

              <div className="workflow-actions">
                <div className="workflow-action">
                  <div className="workflow-action-icon"><Sparkles /></div>
                  <div className="workflow-action-copy">
                    <strong>Run AI scoring</strong>
                    <span>Score pending articles in small batches.</span>
                  </div>
                  <button
                    className="button button-secondary"
                    disabled={!!busy || scoring?.status === "running"}
                    onClick={() =>
                      runAction("score", () => startScoring(1), "Scoring started.")
                    }
                  >
                    <Play size={15} /> Start
                  </button>
                </div>

                <div className="workflow-action">
                  <div className="workflow-action-icon"><Database /></div>
                  <div className="workflow-action-copy">
                    <strong>Extract event details</strong>
                    <span>Identify state, city, category and dates.</span>
                  </div>
                  <button
                    className="button button-secondary"
                    disabled={!!busy || extraction?.status === "running"}
                    onClick={() =>
                      runAction(
                        "extract",
                        () => startExtraction(2),
                        "Extraction started."
                      )
                    }
                  >
                    <Play size={15} /> Start
                  </button>
                </div>

                <div className="workflow-action">
                  <div className="workflow-action-icon"><ShieldCheck /></div>
                  <div className="workflow-action-copy">
                    <strong>Analyse verification</strong>
                    <span>Group related reports and compare publisher domains.</span>
                  </div>
                  <button
                    className="button button-secondary"
                    disabled={!!busy}
                    onClick={() =>
                      runAction(
                        "analyze",
                        analyzeEvents,
                        "Event analysis completed."
                      )
                    }
                  >
                    <Play size={15} /> Analyse
                  </button>
                </div>
                {scoring?.status === "running" && (
                  <div className="workflow-action">
                    <div className="workflow-action-icon"><SquareStop /></div>
                    <div className="workflow-action-copy">
                      <strong>Stop scoring</strong>
                      <span>Finish the current batch before stopping.</span>
                    </div>
                    <button
                      className="button button-danger"
                      disabled={!!busy}
                      onClick={() => runAction("stop-scoring", stopScoring, "Scoring stop requested.")}
                    >
                      <SquareStop size={15} /> Stop
                    </button>
                  </div>
                )}
                {extraction?.status === "running" && (
                  <div className="workflow-action">
                    <div className="workflow-action-icon"><SquareStop /></div>
                    <div className="workflow-action-copy">
                      <strong>Stop extraction</strong>
                      <span>Finish the current batch before stopping.</span>
                    </div>
                    <button
                      className="button button-danger"
                      disabled={!!busy}
                      onClick={() =>
                        runAction(
                          "stop",
                          stopExtraction,
                          "Extraction stop requested."
                        )
                      }
                    >
                      <SquareStop size={15} /> Stop
                    </button>
                  </div>
                )}
              </div>

              <div className="section-heading section-heading-spaced">
                <div>
                  <h2>Top-scoring stories</h2>
                  <p>Highest importance scores currently in your database.</p>
                </div>
                <button
                  className="text-button"
                  onClick={() => setActiveTab("selection")}
                >
                  View all <ArrowRight size={15} />
                </button>
              </div>

              <TopNewsList articles={topNews.slice(0, 5)} />
            </>
          )}

          {activeTab === "collection" && <CollectionStudio onComplete={refreshData} />}

          {activeTab === "newsroom" && (
            <>
              <div className="welcome-row">
                <div>
                  <div className="eyebrow">NEWS DISCOVERY</div>
                  <h2>Collected articles</h2>
                  <p>Browse the articles currently stored in your database.</p>
                </div>

                <button
                  className="button button-primary"
                  disabled={!!busy}
                  onClick={() =>
                    runAction(
                      "collect",
                      collectNews,
                      "News collection completed."
                    )
                  }
                >
                  <ArrowDownToLine size={17} /> Configure collection
                </button>
              </div>

              <NewsroomCleanup onComplete={refreshData} />

              <div className="toolbar">
                <div className="search-box">
                  <Search size={17} />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search headlines, events, people, organisations, locations or topics..."
                  />
                </div>
                <span className="result-count">
                  {searchLoading ? "Searching…" : `${searchTotal} matching articles`}
                </span>
              </div>

              <div className="panel table-panel">
                {loading || searchLoading && filteredArticles.length === 0 ? (
                  <EmptyState message="Searching your news database..." />
                ) : filteredArticles.length === 0 ? (
                  <EmptyState message="No matching articles found." />
                ) : (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>ARTICLE</th>
                          <th>STATE</th>
                          <th>SOURCE</th>
                          <th>SCORE</th>
                          <th>EXTRACTION</th>
                          <th>VERIFICATION</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredArticles.map((article) => (
                          <tr key={article.id}>
                            <td className="article-title-cell">
                              <a href={article.url} target="_blank" rel="noreferrer">
                                {article.title}
                              </a>
                              <small>Updated {formatDate(article.latest_update_at)}</small>
                            </td>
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

          {activeTab === "trending" && (
            <>
              <div className="welcome-row">
                <div>
                  <div className="eyebrow">NEWS INTELLIGENCE</div>
                  <h2>Cross-platform article analytics</h2>
                  <p>Open any story to check matching news coverage, Reddit discussion and YouTube video views.</p>
                </div>
                <span className="result-count">{trendingArticles.length} articles ranked</span>
              </div>
              <div className="notice-panel">
                <Activity size={18} />
                <span>These are story-level signals, not publisher page views. Publisher views remain private unless the publisher shares analytics. Google Trends and YouTube API access may require provider setup.</span>
              </div>
              <div className="panel table-panel">
                <div className="table-scroll">
                  <table>
                    <thead><tr><th>ARTICLE</th><th>TREND / 100</th><th>EDITORIAL</th><th>NEWS COVERAGE</th><th>AGE</th><th>ANALYTICS</th></tr></thead>
                    <tbody>
                      {trendingArticles.map((article, index) => {
                        const analytics = articleAnalytics[article.id];
                        const metrics = analytics?.metrics || {};
                        const expanded = Boolean(analytics);
                        return (
                          <React.Fragment key={article.id}>
                            <tr>
                              <td className="article-title-cell">
                                <a href={article.url} target="_blank" rel="noreferrer">{String(index + 1).padStart(2, "0")}. {article.title}</a>
                                <small>{article.source || "Unknown publisher"} · {article.category || "Uncategorised"} · {article.state || "State unknown"}</small>
                              </td>
                              <td><strong>{article.trending_score}/100</strong></td>
                              <td>{article.importance_score ?? "—"}/100</td>
                              <td>{article.publisher_coverage_count ?? 0} publisher(s)</td>
                              <td>{article.article_age_hours == null ? "Unknown" : article.article_age_hours + "h"}</td>
                              <td><button className="button button-secondary" disabled={!!analyticsLoading[article.id]} onClick={() => loadArticleAnalytics(article.id)}>{analyticsLoading[article.id] ? "Checking…" : expanded ? "Refresh signals" : "View analytics"}</button></td>
                            </tr>
                            {expanded && (
                              <tr><td colSpan={6}>
                                <div className="analytics-detail">
                                  {analytics.error ? <p className="error-text">{analytics.error}</p> : (
                                    <>
                                      <div className="analytics-metrics-grid">
                                        <div className="analytics-metric"><span>Publisher page views</span><strong>Not public</strong><small>Requires publisher analytics access</small></div>
                                        <div className="analytics-metric"><span>{metrics.gdelt?.status === "fallback" ? "Matching news coverage · Google News" : "GDELT coverage volume · 7 days"}</span><strong>{["measured", "fallback"].includes(metrics.gdelt?.status) ? metrics.gdelt.total : "Unavailable"}</strong><small>{metrics.gdelt?.note || metrics.gdelt?.reason || "Matching news coverage signal"}</small></div>
                                        <div className="analytics-metric"><span>Reddit discussions</span><strong>{["measured", "fallback"].includes(metrics.reddit?.status) ? metrics.reddit.post_count : "Unavailable"}</strong><small>{metrics.reddit?.status === "measured" ? metrics.reddit.upvotes + " upvotes · " + metrics.reddit.comments + " comments" : metrics.reddit?.note || metrics.reddit?.reason || "Provider did not return data"}</small></div>
                                        <div className="analytics-metric"><span>YouTube matching views</span><strong>{metrics.youtube?.status === "measured" ? Number(metrics.youtube.views || 0).toLocaleString("en-IN") : "Not connected"}</strong><small>{metrics.youtube?.status === "measured" ? metrics.youtube.video_count + " matching videos" : metrics.youtube?.reason || "Add YouTube API key to enable"}</small></div>
                                        <div className="analytics-metric"><span>Google Trends · India</span><strong>{metrics.google_trends?.matched_queries?.length || 0} matches</strong><small>{metrics.google_trends?.matched_queries?.map((item) => item.query + (item.approx_traffic ? " (" + item.approx_traffic + ")" : "")).join(", ") || metrics.google_trends?.note || metrics.google_trends?.reason || "No matching trending query found"}</small></div>
                                      </div>
                                      {metrics.reddit?.posts?.length > 0 && <div className="analytics-links"><strong>Matching Reddit discussions</strong>{metrics.reddit.posts.slice(0, 5).map((post, postIndex) => <a key={postIndex} href={post.url} target="_blank" rel="noreferrer">{post.subreddit ? "r/" + post.subreddit + ": " : ""}{post.title}{post.score != null ? " · " + post.score + " points" : ""}{post.comments != null ? " · " + post.comments + " comments" : ""}</a>)}</div>}
                                      {metrics.gdelt?.articles?.length > 0 && <div className="analytics-links"><strong>Matching news coverage links</strong>{metrics.gdelt.articles.slice(0, 5).map((item, itemIndex) => <a key={itemIndex} href={item.url} target="_blank" rel="noreferrer">{item.title}</a>)}</div>}
                                      {metrics.youtube?.videos?.length > 0 && <div className="analytics-links"><strong>Matching YouTube videos</strong>{metrics.youtube.videos.slice(0, 5).map((video) => <a key={video.url} href={video.url} target="_blank" rel="noreferrer">{video.title} · {video.views.toLocaleString("en-IN")} views · {video.channel}</a>)}</div>}
                                      <small className="analytics-footnote">{analytics.methodology} Checked {formatDate(analytics.checked_at)}.</small>
                                    </>
                                  )}
                                </div>
                              </td></tr>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                {!trendingArticles.length && <EmptyState message="No articles collected yet. Run RSS collection first." />}
              </div>
              <p className="result-count">The rank remains an editorial/recency proxy; external measurements are shown separately and never presented as article page views.</p>
            </>
          )}

          {activeTab === "verification" && (
            <>
              <div className="welcome-row">
                <div>
                  <div className="eyebrow">EVENT VALIDATION</div>
                  <h2>Verification centre</h2>
                  <p>
                    Inspect event groups and publisher-domain corroboration signals.
                  </p>
                </div>
                <button
                  className="button button-primary"
                  disabled={!!busy}
                  onClick={() =>
                    runAction(
                      "analyze",
                      analyzeEvents,
                      "Event analysis completed."
                    )
                  }
                >
                  {busy === "analyze"
                    ? <LoaderCircle className="spin" size={17} />
                    : <ShieldCheck size={17} />}
                  Analyse events
                </button>
              </div>

              <div className="stats-grid verification-stats">
                <StatCard
                  label="Event groups"
                  value={groups.length}
                  detail="Analysed event clusters"
                  icon={Database}
                />
                <StatCard
                  label="Publisher corroboration candidates"
                  value={candidates.length}
                  detail="Automated evidence review"
                  icon={CheckCircle2}
                />
              </div>

              <div className="section-heading">
                <div>
                  <h2>Corroboration candidates</h2>
                  <p>Events identified by the verification engine.</p>
                </div>
              </div>

              {candidates.length === 0 ? (
                <div className="panel">
                  <EmptyState message="No publisher corroboration candidates are currently available." />
                </div>
              ) : (
                <div className="verification-list">
                  {candidates.map((item) => (
                    <article className="panel verification-card" key={item.id}>
                      <div className="verification-card-top">
                        <Status value={item.verification_status} />
                        <strong>{item.importance_score ?? "—"} / 100</strong>
                      </div>
                      <h3>{item.title}</h3>
                      <p>
                        {[item.city, item.state, item.category]
                          .filter(Boolean)
                          .join(" · ") || "Location not extracted"}
                      </p>
                      <div className="source-chips">
                        {(item.sources || []).map((source, i) => (
                          <span key={`${source}-${i}`}>{source}</span>
                        ))}
                      </div>
                      {item.verification_notes && (
                        <div className="verification-notes">
                          {item.verification_notes}
                        </div>
                      )}
                    </article>
                  ))}
                </div>
              )}

              <div className="section-heading section-heading-spaced">
                <div>
                  <h2>Event groups</h2>
                  <p>Reports grouped by the verification engine.</p>
                </div>
              </div>

              {groups.length === 0 ? (
                <div className="panel">
                  <EmptyState message="No event groups found. Run event analysis to begin." />
                </div>
              ) : (
                <div className="verification-list">
                  {groups.map((group) => (
                    <article
                      className="panel verification-card"
                      key={group.event_fingerprint}
                    >
                      <div className="verification-card-top">
                        <Status value={group.verification_status} />
                        <span>{group.source_count ?? 0} publisher domains</span>
                      </div>
                      <h3>{group.title || "Event group"}</h3>
                      <p>
                        {[group.city, group.state, group.category]
                          .filter(Boolean)
                          .join(" · ") || "Location not extracted"}
                      </p>
                      <div className="source-chips">
                        {(group.sources || []).map((source, i) => (
                          <span key={`${source}-${i}`}>{source}</span>
                        ))}
                      </div>
                      <details>
                        <summary>
                          View {group.articles?.length || 0} linked articles
                        </summary>
                        <ul className="linked-articles">
                          {(group.articles || []).map((article) => (
                            <li key={article.id}>
                              <a href={article.url} target="_blank" rel="noreferrer">
                                {article.title}
                              </a>
                              <small>
                                {article.source} · Match: {article.match_score ?? "—"}
                              </small>
                            </li>
                          ))}
                        </ul>
                      </details>
                    </article>
                  ))}
                </div>
              )}
            </>
          )}

          {activeTab === "selection" && (
            <>
              <div className="welcome-row">
                <div>
                  <div className="eyebrow">EDITORIAL PRIORITISATION</div>
                  <h2>Story selection</h2>
                  <p>
                    Automatically select the five strongest eligible stories, or manually curate an episode.
                  </p>
                </div>

                <button
                  className="button button-primary"
                  disabled={!!busy}
                  onClick={createAutomaticEpisode}
                >
                  {busy === "episode"
                    ? <LoaderCircle className="spin" size={17} />
                    : <Sparkles size={16} />}
                  Generate today's edition
                </button>
              </div>

              {currentEpisode && (
                <div className="panel episode-panel">
                  <div className="episode-heading">
                    <div>
                      <div className="eyebrow">
                        DAILY EDITION · {currentEpisode.edition_date}
                      </div>
                      <h3>{currentEpisode.title}</h3>
                    </div>
                    <Status value={currentEpisode.status} />
                  </div>

                  <p>
                    {currentEpisode.selected_count ??
                      currentEpisode.stories?.length ??
                      0} of 5 stories selected ·{" "}
                    {currentEpisode.shortage ?? 0} remaining
                  </p>

                  {(currentEpisode.stories || []).map((item) => {
                    const article = item.article || item;
                    return (
                      <div className="episode-story" key={article.id}>
                        <span className="rank-number">
                          {String(item.position || 1).padStart(2, "0")}
                        </span>
                        <div className="top-news-copy">
                          <strong>{article.title}</strong>
                          <span>
                            {[
                              article.state,
                              article.city,
                              article.category,
                            ].filter(Boolean).join(" · ")}
                            {" · "}
                            {article.importance_score ?? "—"}/100
                          </span>
                        </div>
                        {article.url && (
                          <a href={article.url} target="_blank" rel="noreferrer">
                            Source ↗
                          </a>
                        )}
                      </div>
                    );
                  })}

                  {currentEpisode.status === "ready" && (
                    <button
                      className="button button-primary"
                      onClick={() => {
                        window.sessionStorage.setItem(
                          "publicnewsbrief_episode_id",
                          String(currentEpisode.id)
                        );
                        setActiveTab("scripts");
                      }}
                    >
                      <Video size={16} /> Open Script Studio
                    </button>
                  )}

                  {currentEpisode.status === "insufficient_stories" && (
                    <div className="notice-panel">
                      <AlertCircle size={18} />
                      <span>
                        Not enough stories passed the freshness, evidence, verification and confidence checks. No weak stories have been added.
                      </span>
                    </div>
                  )}
                </div>
              )}

              <div className="section-heading section-heading-spaced">
                <div>
                  <h2>Top-scoring articles</h2>
                  <p>
                    Ranked by editorial importance. Eligibility is checked separately.
                  </p>
                </div>
              </div>

              <TopNewsList articles={topNews} />

              <div className="section-heading section-heading-spaced">
                <div>
                  <h2>Manual editorial selection</h2>
                  <p>
                    Retain control over the stories selected for an episode.
                  </p>
                </div>
              </div>

              <SelectionWorkspace
                onOpenStudio={(id) => {
                  window.sessionStorage.setItem(
                    "publicnewsbrief_episode_id",
                    String(id)
                  );
                  setActiveTab("studio");
                }}
              />
            </>
          )}

          {activeTab === "locations" && <LocationReview />}
          {activeTab === "scripts" && <ScriptStudio />}
          {activeTab === "studio" && <VideoStudio />}
          {activeTab === "voiceover" && <VoiceoverStudio />}

          {activeTab === "episodes" && <EpisodeManagement onOpenStudio={(id) => {
            window.sessionStorage.setItem("publicnewsbrief_episode_id", String(id));
            setActiveTab("studio");
          }} />}

          {activeTab === "settings" && (
            <div className="settings-page">
              <div className="eyebrow">CONFIGURATION</div>
              <h2>System settings</h2>
              <p>Local development environment.</p>

              <div className="panel settings-card">
                <div>
                  <strong>Backend API</strong>
                  <span>FastAPI development server</span>
                </div>
                <code>http://127.0.0.1:8000</code>
              </div>

              <div className="panel settings-card">
                <div>
                  <strong>Frontend</strong>
                  <span>React + Vite development server</span>
                </div>
                <code>http://localhost:5173</code>
              </div>

              <div className="panel settings-card">
                <div>
                  <strong>Data refresh</strong>
                  <span>Dashboard refreshes automatically every 5 seconds.</span>
                </div>
                <Status value={error ? "failed" : "completed"} />
              </div>
            </div>
          )}
        </section>

        <footer className="main-footer">
          <span>Publicnewsbrief.com</span>
          <span>5 STORIES · 1 DAILY EDITION</span>
        </footer>

        {showScrollTop && (
          <button
            className="scroll-to-top"
            type="button"
            aria-label="Scroll to top"
            title="Back to top"
            onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
          >
            <ArrowUp size={19} />
            <span>Top</span>
          </button>
        )}
      </main>
    </div>
  );
}

function TopNewsList({ articles }) {
  if (!articles?.length) {
    return (
      <div className="panel">
        <EmptyState message="No scored articles available yet. Run AI scoring first." />
      </div>
    );
  }

  return (
    <div className="panel top-news-list">
      {articles.map((article, index) => (
        <div className="top-news-row" key={article.id}>
          <div className="rank-number">
            {String(index + 1).padStart(2, "0")}
          </div>
          <div className="top-news-copy">
            <a href={article.url} target="_blank" rel="noreferrer">
              {article.title}
            </a>
            <span>
              {[
                article.source,
                article.city,
                article.state,
                article.category,
              ].filter(Boolean).join(" · ")}
            </span>
          </div>
          <div className="score-pill">
            {article.importance_score ?? "—"}
            <small>/100</small>
          </div>
        </div>
      ))}
    </div>
  );
}

function SelectionWorkspace({ onOpenStudio }) {
  const [items, setItems] = useState([]);
  const [selected, setSelected] = useState([]);
  const [episode, setEpisode] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const candidateData = await getSelectionCandidates();
      setItems(candidateData.candidates || []);
    } catch (e) {
      setError(e.message || "Unable to load selection candidates.");
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const toggle = (item) => {
    setSelected((current) =>
      current.includes(item.id)
        ? current.filter((id) => id !== item.id)
        : current.length < 5
          ? [...current, item.id]
          : current
    );
  };

  const createDraft = async () => {
    if (!selected.length || busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await saveEpisodeDraft(selected);
      setEpisode(result.episode || null);
      setMessage(result.message || "Episode draft created.");
      setSelected([]);
      await refresh();
    } catch (e) {
      setError(e.message || "Unable to create episode draft.");
    } finally {
      setBusy(false);
    }
  };

  const approve = async (id) => {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await approveEpisode(id);
      setEpisode(result.episode || null);
      setMessage(result.message || "Episode approved.");
      await refresh();
    } catch (e) {
      setError(e.message || "Unable to approve episode.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="selection-workspace">
      <div className="panel selection-toolbar">
        <div>
          <strong>{selected.length}/5 stories selected</strong>
          <p>Each episode is saved separately. You can create multiple episodes on the same date; each keeps its own stories and scripts.</p>
        </div>
        <button
          className="button button-primary"
          disabled={busy || selected.length < 1}
          onClick={createDraft}
        >
          {busy ? "Saving…" : "Create new episode"}
        </button>
      </div>

      {message && <div className="alert alert-success">{message}</div>}
      {error && <div className="alert alert-error">{error}</div>}

      {episode && (
        <div className="panel selection-toolbar">
          <div>
            <strong>Episode #{episode.id} · {episode.status}</strong>
            <p>{episode.selected_count ?? episode.stories?.length ?? 0}/5 stories.</p>
          </div>
          {episode.status === "ready" ? (
            <button
              className="button button-primary"
              onClick={() => onOpenStudio(episode.id)}
            >
              Open Script Studio
            </button>
          ) : (
            <button
              className="button button-primary"
              disabled={busy || episode.selected_count !== 5}
              onClick={() => approve(episode.id)}
            >
              Approve episode
            </button>
          )}
        </div>
      )}

      <div className="section-heading section-heading-spaced">
        <div>
          <h2>Available stories</h2>
          <p>Select up to five distinct stories for a new episode.</p>
        </div>
      </div>

      <div className="selection-list">
        {items.map((item) => {
          const chosen = selected.includes(item.id);
          const disabled = !chosen && selected.length >= 5;
          return (
            <article
              className={`panel selection-card ${chosen ? "selection-card-chosen" : ""}`}
              key={item.id}
            >
              <label className="selection-check">
                <input
                  type="checkbox"
                  checked={chosen}
                  disabled={disabled}
                  onChange={() => toggle(item)}
                />
              </label>
              <div className="selection-card-main">
                <div className="selection-card-meta">
                  <span>#{item.id}</span>
                  <span>{item.importance_score ?? "—"}/100</span>
                  <span>{item.verification_status || "unverified"}</span>
                </div>
                <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
                <p>{[item.source, item.city, item.state, item.category].filter(Boolean).join(" · ")}</p>
                {!item.eligible_for_selection && (
                  <small className="eligibility-reasons">
                    AI review warning: {(item.eligibility_reasons || []).join("; ")}.
                  </small>
                )}
              </div>
            </article>
          );
        })}
      </div>

      {!items.length && (
        <div className="panel">
          <EmptyState message="No extracted candidate stories yet. Run extraction and verification, then refresh this page." />
        </div>
      )}
    </div>
  );
}