import {
  AbsoluteFill,
  Audio,
  Composition,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const COLORS = [
  ["#101c36", "#1b4770", "#e6a34b"],
  ["#1c172e", "#56345f", "#f1a36b"],
  ["#102b2b", "#176b62", "#e7bd61"],
  ["#271b19", "#74402f", "#e5b75d"],
  ["#171d35", "#3a4778", "#efb66c"],
];

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

function Caption({ text, frame, durationFrames }) {
  const words = String(text || "").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  const chunkSize = 6;
  const chunkCount = Math.ceil(words.length / chunkSize);
  const chunkIndex = clamp(Math.floor((frame / Math.max(1, durationFrames)) * chunkCount), 0, chunkCount - 1);
  const caption = words.slice(chunkIndex * chunkSize, (chunkIndex + 1) * chunkSize).join(" ");
  return (
    <div style={{
      position: "absolute", left: 74, right: 74, bottom: 210,
      display: "flex", justifyContent: "center", textAlign: "center",
    }}>
      <div style={{
        maxWidth: 900, padding: "22px 28px", borderRadius: 18,
        background: "rgba(3, 8, 18, .82)", color: "white",
        fontSize: 43, fontWeight: 850, lineHeight: 1.2,
        textShadow: "0 2px 8px rgba(0,0,0,.55)",
      }}>{caption}</div>
    </div>
  );
}

function Scene({ story, beat, beatIndex, storyIndex, storyFrame, storyFrames, fps }) {
  const frame = useCurrentFrame();
  const { width } = useVideoConfig();
  const [top, bottom, accent] = COLORS[storyIndex % COLORS.length];
  const fadeIn = interpolate(frame, [0, 14], [0, 1], { extrapolateRight: "clamp" });
  const lift = spring({ frame, fps, config: { damping: 18, stiffness: 85 } });
  const beatStart = Math.round(beat.start_seconds * fps);
  const beatEnd = Math.round(beat.end_seconds * fps);
  const localFrame = clamp(storyFrame - beatStart, 0, Math.max(1, beatEnd - beatStart));
  const beatDuration = Math.max(1, beatEnd - beatStart);
  const progress = interpolate(localFrame, [0, beatDuration], [0, 1], { extrapolateRight: "clamp" });
  const titleScale = interpolate(lift, [0, 1], [0.94, 1]);
  const headline = story.title || "Latest news";
  const sceneLabel = beat.on_screen_text || beat.visual || headline;

  return (
    <AbsoluteFill style={{
      background: `radial-gradient(circle at 78% 18%, ${accent}44 0, transparent 34%), linear-gradient(145deg, ${top}, ${bottom})`,
      color: "#fff", opacity: fadeIn, overflow: "hidden", fontFamily: "Arial, sans-serif",
    }}>
      <AbsoluteFill style={{ opacity: .14 }}>
        <div style={{ position: "absolute", width: 900, height: 900, border: `3px solid ${accent}`, borderRadius: "50%", right: -360, top: 180, transform: `scale(${1 + progress * .08})` }} />
        <div style={{ position: "absolute", width: 650, height: 650, border: "2px solid white", borderRadius: "50%", left: -350, bottom: 100 }} />
        <div style={{ position: "absolute", top: 0, bottom: 0, left: width * .72, width: 2, background: "white" }} />
      </AbsoluteFill>
      <div style={{ position: "absolute", top: 72, left: 72, right: 72, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div style={{ fontSize: 25, fontWeight: 900, letterSpacing: 4 }}>PUBLICNEWSBRIEF.COM</div>
        <div style={{ fontSize: 20, fontWeight: 700, opacity: .8 }}>INDIA · IN 5 STORIES</div>
      </div>
      <div style={{ position: "absolute", top: 165, left: 72, right: 72 }}>
        <div style={{ display: "inline-flex", padding: "12px 18px", borderRadius: 40, background: accent, color: "#111827", fontSize: 21, fontWeight: 900, letterSpacing: 2 }}>
          STORY {story.position} / 5 {story.state ? ` · ${String(story.state).toUpperCase()}` : ""}
        </div>
        <div style={{ marginTop: 44, fontSize: 65, lineHeight: 1.06, fontWeight: 900, letterSpacing: -2, transform: `scale(${titleScale})`, transformOrigin: "left top" }}>{headline}</div>
      </div>
      <div style={{
        position: "absolute", left: 72, right: 72, top: 790, minHeight: 430,
        padding: "46px 42px", borderRadius: 30,
        background: "rgba(4, 11, 25, .55)", border: "1px solid rgba(255,255,255,.2)",
        display: "flex", flexDirection: "column", justifyContent: "center",
      }}>
        <div style={{ color: accent, fontSize: 22, fontWeight: 900, letterSpacing: 3, marginBottom: 24 }}>DEVELOPING STORY · {String(beatIndex + 1).padStart(2, "0")}</div>
        <div style={{ fontSize: 49, lineHeight: 1.16, fontWeight: 850 }}>{sceneLabel}</div>
        {beat.visual && <div style={{ marginTop: 26, color: "rgba(255,255,255,.78)", fontSize: 26, lineHeight: 1.35 }}>{beat.visual}</div>}
      </div>
      <div style={{ position: "absolute", left: 72, right: 72, bottom: 110, display: "flex", alignItems: "center", gap: 14 }}>
        <div style={{ height: 5, flex: 1, background: "rgba(255,255,255,.2)", borderRadius: 9, overflow: "hidden" }}>
          <div style={{ height: "100%", width: `${progress * 100}%`, background: accent }} />
        </div>
        <div style={{ fontSize: 20, fontWeight: 800 }}>{story.position}.05</div>
      </div>
      <Caption text={story.narration} frame={storyFrame} durationFrames={storyFrames} />
    </AbsoluteFill>
  );
}

function Story({ story, storyIndex, fps }) {
  const frame = useCurrentFrame();
  const storyFrames = Math.max(1, Math.ceil(story.duration_seconds * fps));
  const beats = story.beats || [];
  const active = beats.find((beat) => frame >= Math.floor(beat.start_seconds * fps) && frame < Math.ceil(beat.end_seconds * fps)) || beats[beats.length - 1];
  const activeIndex = Math.max(0, beats.indexOf(active));
  return (
    <AbsoluteFill>
      {active && <Scene story={story} beat={active} beatIndex={activeIndex} storyIndex={storyIndex} storyFrame={frame} storyFrames={storyFrames} fps={fps} />}
      <Audio src={staticFile(story.audio_src)} />
    </AbsoluteFill>
  );
}

export function EpisodeVideo({ stories = [] }) {
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ backgroundColor: "#07111f" }}>
      {stories.map((story, index) => {
        const duration = Math.max(1, Math.ceil(Number(story.duration_seconds || 0) * fps));
        const from = stories.slice(0, index).reduce(
          (total, item) => total + Math.max(1, Math.ceil(Number(item.duration_seconds || 0) * fps)),
          0,
        );
        return (
          <Sequence key={`${story.article_id}-${story.audio_id}`} from={from} durationInFrames={duration}>
            <Story story={story} storyIndex={index} fps={fps} />
          </Sequence>
        );
      })}
      <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 9, background: "#f3b64a", opacity: .9 }} />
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
    defaultProps={{ episode_id: 0, stories: [], total_duration_seconds: 120 }}
    calculateMetadata={({ props }) => ({
      durationInFrames: Math.max(1, Math.ceil((props.stories || []).reduce((sum, story) => sum + Number(story.duration_seconds || 0), 0) * 30)),
      fps: 30,
      width: 1080,
      height: 1920,
    })}
  />
);
