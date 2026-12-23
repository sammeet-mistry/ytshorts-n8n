
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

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
      typeof data === "object" ? data.detail || data.message : data;
    throw new Error(message || `API error: ${response.status}`);
  }

  return data;
}

export const getNewsStats = () => request("/news/stats");
export const getArticles = () => request("/news/?limit=200");
export const getTopNews = () => request("/news/top?limit=20");

export const getScoringProgress = () => request("/news/score/progress");
export const getExtractionProgress = () => request("/news/extract/progress");
export const stopScoring = () =>
  request("/news/score/stop", { method: "POST" });

export const getEventGroups = () => request("/verification/groups");
export const getCandidates = () => request("/verification/candidates");

export const collectNews = () =>
  request("/news/collect", { method: "POST" });

export const startScoring = (batchSize = 1) =>
  request(`/news/score/all?batch_size=${batchSize}`, { method: "POST" });

export const startExtraction = (batchSize = 2) =>
  request(`/news/extract/all?batch_size=${batchSize}`, { method: "POST" });

export const stopExtraction = () =>
  request("/news/extract/stop", { method: "POST" });

export const analyzeEvents = () =>
  request("/verification/analyze", { method: "POST" });

export const getEpisodes = () => request("/selection/episodes");
export const generateEpisode = () =>
  request("/selection/episodes/generate", { method: "POST" });
export const generateEpisodeScripts = (episodeId) =>
  request(`/scripting/episodes/${episodeId}/generate`, { method: "POST" });
export const getEpisodeScripts = (episodeId) =>
  request(`/scripting/episodes/${episodeId}`);
export const updateScript = (scriptId, content) =>
  request(`/scripting/scripts/${scriptId}`, {
    method: "PUT",
    body: JSON.stringify({ content }),
  });
export const approveScript = (scriptId) =>
  request(`/scripting/scripts/${scriptId}/approve`, { method: "POST" });
