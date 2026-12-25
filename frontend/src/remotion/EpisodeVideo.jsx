import {
  AbsoluteFill,
  Audio,
  Composition,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import IndiaGlobe from "./IndiaGlobe";
import "./template.css";

const INTRO_SECONDS = 3.2;
const OUTRO_SECONDS = 6.5;
const INTRO_FRAMES = Math.round(INTRO_SECONDS * 30);
const OUTRO_FRAMES = Math.round(OUTRO_SECONDS * 30);

function safeText(value, fallback = "") {
  return String(value || fallback).trim();
}

function regionForState(state) {
  const value = safeText(state).toLowerCase();
  if (["maharashtra", "goa", "gujarat"].some((name) => value.includes(name))) return "WESTERN INDIA";
  if (["punjab", "haryana", "rajasthan", "himachal", "uttarakhand", "delhi", "jammu", "ladakh", "uttar pradesh"].some((name) => value.includes(name))) return "NORTHERN INDIA";
  if (["west bengal", "bihar", "jharkhand", "odisha", "sikkim", "assam", "arunachal", "manipur", "meghalaya", "mizoram", "nagaland", "tripura"].some((name) => value.includes(name))) return "EASTERN INDIA";
  if (["kerala", "tamil nadu", "karnataka", "telangana", "andhra", "puducherry"].some((name) => value.includes(name))) return "SOUTHERN INDIA";
  return "";
}

function hasConfirmedLocation(story) {
  if (isNationalScope(story)) return true;
  const state = safeText(story?.state).toLowerCase();
  return Boolean(state && !["unknown", "unconfirmed", "location not specified"].includes(state));
}

function splitCaption(narration, localFrame, durationFrames) {
  const words = safeText(narration).split(/\s+/).filter(Boolean);
  if (!words.length) return "";
  const wordsPerChunk = 6;
  const chunkCount = Math.ceil(words.length / wordsPerChunk);
  const chunkIndex = Math.min(
    chunkCount - 1,
    Math.floor((localFrame / Math.max(1, durationFrames)) * chunkCount),
  );
  return words.slice(chunkIndex * wordsPerChunk, (chunkIndex + 1) * wordsPerChunk).join(" ");
}

function Logo() {
  return (
    <span className="pnb-logo" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
        <circle cx="11.5" cy="12.5" r="7.2" />
        <ellipse cx="11.5" cy="12.5" rx="3" ry="7.2" />
        <path d="M4.3 12.5h14.4" />
        <circle cx="19" cy="5" r="2" fill="currentColor" stroke="none" />
      </svg>
    </span>
  );
}

function isNationalScope(story) {
  return ["national", "multi_state"].includes(String(story?.geo_scope || "").toLowerCase());
}

function editionLabel(editionType) {
  if (editionType === "national") return "NATIONAL NEWS";
  if (editionType === "mixed") return "INDIA · NATIONAL & STATE NEWS";
  return "STATE NEWS";
}

function Intro({ dateText, progress, editionType }) {
  return (
    <AbsoluteFill className="pnb-intro">
      <div className="pnb-intro-lockup" style={{ opacity: interpolate(progress, [0.02, 0.18], [0, 1], { extrapolateRight: "clamp" }) }}>
        <Logo /> PUBLIC NEWS <span className="pnb-tag">BRIEF</span>
      </div>
      <div className="pnb-intro-title">
        <div style={{ opacity: interpolate(progress, [0.08, 0.3], [0, 1], { extrapolateRight: "clamp" }) }}>The day's</div>
        <strong style={{ opacity: interpolate(progress, [0.2, 0.45], [0, 1], { extrapolateRight: "clamp" }) }}>Top <em>5</em></strong>
        <div className="pnb-state-news" style={{ opacity: interpolate(progress, [0.35, 0.58], [0, 1], { extrapolateRight: "clamp" }) }}>{editionLabel(editionType)}</div>
        <span className="pnb-date-pill" style={{ opacity: interpolate(progress, [0.52, 0.75], [0, 1], { extrapolateRight: "clamp" }) }}>{dateText}</span>
      </div>
    </AbsoluteFill>
  );
}

function Outro({ progress, editionType }) {
  return (
    <AbsoluteFill className="pnb-outro">
      <div className="pnb-outro-stack">
        <div className="pnb-outro-big-logo" style={{ opacity: interpolate(progress, [0.08, 0.28], [0, 1], { extrapolateRight: "clamp" }) }}><Logo /></div>
        <div className="pnb-outro-lockup" style={{ opacity: interpolate(progress, [0.18, 0.4], [0, 1], { extrapolateRight: "clamp" }) }}>
          <Logo /> PUBLIC NEWS <span className="pnb-tag">BRIEF</span>
        </div>
        <div className="pnb-thanks" style={{ opacity: interpolate(progress, [0.32, 0.55], [0, 1], { extrapolateRight: "clamp" }) }}>Thanks for watching</div>
        <div className="pnb-outro-sub" style={{ opacity: interpolate(progress, [0.45, 0.68], [0, 1], { extrapolateRight: "clamp" }) }}>{editionType === "national" ? "India's top national stories, in a brief." : editionType === "mixed" ? "National and state news, in a brief." : "India's top state stories, in a brief."}</div>
        <div className="pnb-follow" style={{ opacity: interpolate(progress, [0.58, 0.82], [0, 1], { extrapolateRight: "clamp" }) }}>Follow for your daily news brief</div>
      </div>
    </AbsoluteFill>
  );
}

function StorySegment({ story, index, totalStories }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const durationFrames = Math.max(1, Math.ceil(Number(story.duration_seconds) * fps));
  const seconds = frame / fps;
  const activeBeat = (story.beats || []).find(
    (beat) => seconds >= Number(beat.start_seconds) && seconds < Number(beat.end_seconds),
  ) || story.beats?.[story.beats.length - 1];
  const caption = splitCaption(story.narration, frame, durationFrames);
  const progress = interpolate(frame, [0, durationFrames], [0, 100], { extrapolateRight: "clamp" });
  const date = story.published_at
    ? new Date(story.published_at).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }).toUpperCase()
    : "";
  const source = safeText(story.source, "PUBLIC NEWS BRIEF");

  return (
    <AbsoluteFill className="pnb-story-screen">
      <Audio src={staticFile(story.audio_src)} />
      <div className="pnb-shade" />
      <header className="pnb-top">
        <div className="pnb-brand"><Logo /> PUBLIC NEWS <span className="pnb-tag">BRIEF</span></div>
        <div className="pnb-live"><i /> {isNationalScope(story) ? (story.geo_scope === "multi_state" ? "MULTI-STATE NEWS" : "NATIONAL NEWS") : story.geo_scope === "state" || story.geo_scope === "local" ? "STATE NEWS" : "INDIA NEWS"}</div>
      </header>
      <div className="pnb-progress">
        {Array.from({ length: totalStories }).map((_, segment) => (
          <span key={segment}><b style={{ width: segment < index ? "100%" : segment === index ? `${progress}%` : "0%" }} /></span>
        ))}
      </div>
      <div className="pnb-top-caption">
        <div className="pnb-eyebrow">{isNationalScope(story) ? (story.geo_scope === "multi_state" ? "INDIA · MULTI-STATE" : "INDIA · NATIONAL") : safeText(story.region, regionForState(story.state))}{isNationalScope(story) || safeText(story.region, regionForState(story.state)) ? " · " : "STORY "}{!isNationalScope(story) && safeText(story.region, regionForState(story.state)) ? "STORY " : ""}{String(index + 1).padStart(2, "0")} OF {String(totalStories).padStart(2, "0")}</div>
        <div className="pnb-headline-caption">{caption}</div>
      </div>
      {hasConfirmedLocation(story) && (
        <div className="pnb-location-tag">
          <span>🇮🇳</span><strong>{isNationalScope(story) ? (story.geo_scope === "multi_state" ? "MULTIPLE STATES" : "ACROSS INDIA") : safeText(story.state)}</strong>
          <small>{isNationalScope(story) ? (story.geo_scope === "multi_state" ? "MULTI-STATE" : "NATIONAL") : safeText(story.city)}</small>
        </div>
      )}
      <article className="pnb-story-card">
        <div className="pnb-card-head">
          <div className="pnb-source"><i />{source}</div>
          <div className="pnb-date">{date}</div>
        </div>
        <div className="pnb-card-body">
          <h1>{safeText(story.title, "Top state news")}</h1>
          <p>{safeText(story.summary, story.narration)}</p>
          <div className="pnb-scene-panel">
            <span>ON THE MAP · {String(index + 1).padStart(2, "0")}</span>
            <strong>{safeText(activeBeat?.on_screen_text, story.title).slice(0, 64)}</strong>
          </div>
        </div>
        <div className="pnb-card-foot"><span>{safeText(story.state, isNationalScope(story) ? "INDIA" : "")}</span><strong>{String(index + 1).padStart(2, "0")} / {String(totalStories).padStart(2, "0")}</strong></div>
      </article>
      <div className="pnb-map-credit">Imagery © Esri, Maxar, Earthstar Geographics</div>
    </AbsoluteFill>
  );
}

export function EpisodeVideo({ stories = [], episode_date = "", edition_type = "mixed" }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const introFrames = Math.round(INTRO_SECONDS * fps);
  const outroFrames = Math.round(OUTRO_SECONDS * fps);
  const durations = stories.map((story) => Math.max(1, Math.ceil(Number(story.duration_seconds || 0) * fps)));
  const totalStoryFrames = durations.reduce((sum, duration) => sum + duration, 0);

  let storyIndex = -1;
  let storyStart = introFrames;
  if (frame >= introFrames && frame < introFrames + totalStoryFrames) {
    let cursor = introFrames;
    for (let index = 0; index < stories.length; index += 1) {
      if (frame < cursor + durations[index]) {
        storyIndex = index;
        storyStart = cursor;
        break;
      }
      cursor += durations[index];
    }
  }

  const phase = frame < introFrames ? "intro" : frame >= introFrames + totalStoryFrames ? "outro" : "story";
  const currentStory = storyIndex >= 0 ? stories[storyIndex] : null;
  const previousStory = storyIndex > 0 ? stories[storyIndex - 1] : phase === "outro" ? stories[stories.length - 1] : null;
  const storyProgress = storyIndex >= 0 ? (frame - storyStart) / Math.max(1, durations[storyIndex]) : 0;
  const introProgress = Math.min(1, frame / Math.max(1, introFrames));
  const outroProgress = phase === "outro"
    ? Math.min(1, (frame - introFrames - totalStoryFrames) / Math.max(1, outroFrames))
    : 0;
  const episodeDate = episode_date || new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "long", year: "numeric" });

  return (
    <AbsoluteFill className="pnb-stage">
      <IndiaGlobe
        story={currentStory}
        previousStory={previousStory}
        phase={phase}
        progress={phase === "intro" ? introProgress : outroProgress}
        storyProgress={storyProgress}
      />
      <div className="pnb-globe-shade" />
      {phase === "intro" && <Intro dateText={episodeDate} progress={introProgress} editionType={edition_type} />}
      {phase === "story" && currentStory && (
        <Sequence from={storyStart} durationInFrames={durations[storyIndex]}>
          <StorySegment story={currentStory} index={storyIndex} totalStories={stories.length} />
        </Sequence>
      )}
      {phase === "outro" && <Outro progress={outroProgress} editionType={edition_type} />}
    </AbsoluteFill>
  );
}

export const RemotionRoot = () => (
  <Composition
    id="PublicNewsEpisode"
    component={EpisodeVideo}
    durationInFrames={3600}
    fps={30}
    width={1080}
    height={1920}
    defaultProps={{ episode_id: 0, stories: [], episode_date: "", edition_type: "mixed" }}
    calculateMetadata={({ props }) => {
      const storyFrames = (props.stories || []).reduce(
        (sum, story) => sum + Math.max(1, Math.ceil(Number(story.duration_seconds || 0) * 30)),
        0,
      );
      return {
        durationInFrames: Math.max(1, INTRO_FRAMES + storyFrames + OUTRO_FRAMES),
        fps: 30,
        width: 1080,
        height: 1920,
      };
    }}
  />
);
