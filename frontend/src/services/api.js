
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
      typeof data === "object"
        ? data.detail || data.message
        : data;

    throw new Error(
      typeof message === "string"
        ? message
        : JSON.stringify(message) || `API error: ${response.status}`
    );
  }

  return data;
}

// NEWSROOM

export const getNewsStats = () => request("/news/stats");

export const getArticles = (hours = 24) =>
  request(`/news/?limit=200${hours ? `&hours=${hours}` : ""}`);

export const previewNewsCleanup = (hours) =>
  request(`/news/cleanup/preview?older_than_hours=${hours}`);

export const deleteOldNews = (hours) =>
  request(
    `/news/cleanup?older_than_hours=${hours}&confirm=true`,
    { method: "DELETE" }
  );

export const getTopNews = () => request("/news/top?limit=20");

export const getScoringProgress = () =>
  request("/news/score/progress");

export const getExtractionProgress = () =>
  request("/news/extract/progress");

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

// VERIFICATION

export const getEventGroups = () =>
  request("/verification/groups");

export const getCandidates = () =>
  request("/verification/candidates");

export const analyzeEvents = () =>
  request("/verification/analyze", { method: "POST" });

// SCRIPT ENGINE

export const generateEpisodeScripts = (episodeId, force = false) =>
  request(
    `/scripts/episodes/${episodeId}/generate?force=${force}`,
    { method: "POST" }
  );

export const getEpisodeScripts = (episodeId) =>
  request(`/scripts/episodes/${episodeId}`);

export const getScript = (scriptId) =>
  request(`/scripts/${scriptId}`);

export const updateScript = (scriptId, scriptData) =>
  request(`/scripts/${scriptId}`, {
    method: "PUT",
    body: JSON.stringify({
      script_data: scriptData,
    }),
  });

export const regenerateScript = (scriptId) =>
  request(`/scripts/${scriptId}/regenerate`, {
    method: "POST",
  });

export const approveScript = (scriptId) =>
  request(`/scripts/${scriptId}/approve`, {
    method: "POST",
  });

export const getScriptVersions = (scriptId) =>
  request(`/scripts/${scriptId}/versions`);
