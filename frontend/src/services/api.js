
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8001";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });

  const contentType = response.headers.get("content-type");

  const data = contentType?.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const message =
      typeof data === "object"
        ? data.detail || data.message
        : data;

    throw new Error(
      (typeof message === "string" ? message : JSON.stringify(message)) ||
        `API error: ${response.status}`
    );
  }

  return data;
}

// ==================================================
// NEWS
// ==================================================

export const getNewsStats = () => request("/news/stats");

export const previewOldNews = (hours) =>
  request(`/news/cleanup/preview?hours=${hours}`);

export const deleteOldNews = (hours) =>
  request(`/news/cleanup?hours=${hours}`, {
    method: "DELETE",
  });

export const previewDeleteAllNews = () =>
  request("/news/cleanup/all/preview");

export const deleteAllUnlinkedNews = () =>
  request("/news/cleanup/all", { method: "DELETE" });

export const getArticles = () => request("/news/?limit=200");

export const searchNews = (filters = {}) => {
  const params = new URLSearchParams();

  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== null && String(value).trim() !== "") {
      params.set(key, String(value).trim());
    }
  });

  return request(`/news/search?${params.toString()}`);
};

export const getTopNews = () => request("/news/top?limit=20");

export const getTrendingArticles = () => request("/trending/articles?limit=200");

export const getArticleAnalytics = (articleId) =>
  request(`/trending/analytics/${articleId}`);

 // ==================================================
 // LOCATION INTELLIGENCE
 // ==================================================

 export const getLocationStats = () => request("/locations/stats");

 export const getLocationReview = (status = "needs_review") =>
   request(`/locations/review?status=${encodeURIComponent(status)}&limit=200`);

 export const updateArticleLocation = (articleId, payload) =>
   request(`/locations/articles/${articleId}`, {
     method: "PATCH",
     body: JSON.stringify(payload),
   });

// ==================================================
// SCORING AND EXTRACTION
// ==================================================

export const getScoringProgress = () =>
  request("/news/score/progress");

export const getExtractionProgress = () =>
  request("/news/extract/progress");

export const stopScoring = () =>
  request("/news/score/stop", { method: "POST" });

export const collectNews = () =>
  request("/news/collect", { method: "POST" });

export const startScoring = (batchSize = 1) =>
  request(`/news/score/all?batch_size=${batchSize}`, {
    method: "POST",
  });

export const startExtraction = (batchSize = 2) =>
  request(`/news/extract/all?batch_size=${batchSize}`, {
    method: "POST",
  });

export const stopExtraction = () =>
  request("/news/extract/stop", { method: "POST" });

// ==================================================
// VERIFICATION
// ==================================================

export const getEventGroups = () =>
  request("/verification/groups");

export const getCandidates = () =>
  request("/verification/candidates");

export const analyzeEvents = () =>
  request("/verification/analyze", { method: "POST" });

// ==================================================
// AUTOMATIC EPISODE SELECTION
// ==================================================

export const getEpisodes = () =>
  request("/selection/episodes");

export const generateEpisode = () =>
  request("/selection/episodes/generate", {
    method: "POST",
  });

export const getEligibleStories = () =>
  request("/selection/eligible");

// ==================================================
// MANUAL EDITORIAL SELECTION
// ==================================================

export const getSelectionCandidates = () =>
  request("/selection/candidates?limit=200");

export const saveEpisodeDraft = (articleIds) =>
  request("/selection/episodes/draft", {
    method: "POST",
    body: JSON.stringify({
      article_ids: articleIds,
    }),
  });

export const updateEpisodeStories = (episodeId, articleIds) =>
  request(`/selection/episodes/${episodeId}/stories`, {
    method: "PUT",
    body: JSON.stringify({
      article_ids: articleIds,
    }),
  });

export const approveEpisode = (episodeId) =>
  request(`/selection/episodes/${episodeId}/approve`, {
    method: "POST",
  });

export const getEpisode = (episodeId) =>
  request(`/selection/episodes/${episodeId}`);

// ==================================================
// SCRIPT STUDIO
// ==================================================

export const getScripts = (episodeId) =>
  request(`/scripts/${episodeId}`);

export const generateScripts = (episodeId) =>
  request(`/scripts/generate/${episodeId}`, {
    method: "POST",
  });

export const generateScriptsBatch = (episodeIds) =>
  request("/scripts/generate-batch", {
    method: "POST",
    body: JSON.stringify({ episode_ids: episodeIds }),
  });

export const saveScript = (scriptId, scriptText) =>
  request(`/scripts/${scriptId}`, {
    method: "PUT",
    body: JSON.stringify({
      script_text: scriptText,
    }),
  });


export const deleteEpisode = (episodeId) =>
  request(`/selection/episodes/${episodeId}`, { method: "DELETE" });


export const getCollectionOptions = () => request("/news/collection/options");
export const previewCollection = (payload) => request("/news/collection/preview", {
  method: "POST",
  body: JSON.stringify(payload),
});
export const runFilteredCollection = (payload) => request("/news/collection/run", {
  method: "POST",
  body: JSON.stringify(payload),
});


// ==================================================
// SARVAM VOICEOVER STUDIO
// ==================================================

export const getEpisodeAudio = (episodeId) =>
  request(`/audio/episode/${episodeId}`);

export const generateVoiceover = (scriptId, settings = {}) =>
  request(`/audio/generate/${scriptId}`, {
    method: "POST",
    body: JSON.stringify(settings),
  });

export const generateEpisodeVoiceovers = (episodeId, settings = {}) =>
  request(`/audio/generate-batch/${episodeId}`, {
    method: "POST",
    body: JSON.stringify(settings),
  });

export const approveVoiceover = (audioId) =>
  request(`/audio/${audioId}/approve`, { method: "POST" });

export const getAudioFileUrl = (fileUrl) =>
  fileUrl ? `${API_BASE_URL}${fileUrl}` : "";

// ==================================================
// SCRIPT-SYNCED VIDEO STUDIO
// ==================================================

export const getVideoManifest = (episodeId) =>
  request(`/video/episode/${episodeId}/manifest`);

export const startVideoRender = (episodeId) =>
  request(`/video/episode/${episodeId}/render`, { method: "POST" });

export const getVideoRenderStatus = (renderId) =>
  request(`/video/renders/${renderId}`);

export const getVideoRenderDownloadUrl = (renderId) =>
  `${API_BASE_URL}/video/renders/${renderId}/download`;
