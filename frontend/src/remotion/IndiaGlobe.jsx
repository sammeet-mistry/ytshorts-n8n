import { useEffect, useRef } from "react";
import Globe from "globe.gl";
import { cancelRender, continueRender, delayRender } from "remotion";

const COUNTRY_URL = "https://raw.githubusercontent.com/vasturiano/globe.gl/master/example/datasets/ne_110m_admin_0_countries.geojson";
const STATES_URL = "https://raw.githubusercontent.com/india-in-data/india-states-2019/master/india_states.geojson";

function normalize(value) {
  return String(value || "").trim().toLowerCase().replace(/&/g, "and").replace(/\s+/g, " ");
}

function stateName(feature) {
  const properties = feature?.properties || {};
  return normalize(
    properties.ST_NM ||
    properties.State_Name ||
    properties.state_name ||
    properties.NAME_1 ||
    properties.name
  );
}

function ringsFor(feature) {
  const geometry = feature?.geometry;
  if (!geometry) return [];
  if (geometry.type === "Polygon") return geometry.coordinates;
  if (geometry.type === "MultiPolygon") return geometry.coordinates.flat();
  return [];
}

function centroidFor(feature) {
  const points = [];
  const visit = (coordinates) => {
    if (!Array.isArray(coordinates)) return;
    if (typeof coordinates[0] === "number" && typeof coordinates[1] === "number") {
      points.push(coordinates);
      return;
    }
    coordinates.forEach(visit);
  };
  visit(feature?.geometry?.coordinates || []);
  if (!points.length) return { lat: 20, lng: 78 };
  const lng = points.reduce((sum, point) => sum + point[0], 0) / points.length;
  const lat = points.reduce((sum, point) => sum + point[1], 0) / points.length;
  return { lat, lng };
}

function findState(features, value) {
  const name = normalize(value);
  if (!name) return null;
  const aliases = {
    delhi: ["delhi", "nct of delhi", "national capital territory of delhi"],
    "jammu and kashmir": ["jammu and kashmir", "jammu & kashmir", "jammu kashmir"],
  };
  const candidates = aliases[name] || [name];
  return features.find((feature) => candidates.includes(stateName(feature))) || null;
}

function smooth(value) {
  const t = Math.max(0, Math.min(1, value));
  return t * t * (3 - 2 * t);
}

export default function IndiaGlobe({ story, previousStory, phase, progress = 0, storyProgress = 0 }) {
  const hostRef = useRef(null);
  const mapHandleRef = useRef(null);
  const mapSettledRef = useRef(false);
  if (mapHandleRef.current === null) mapHandleRef.current = delayRender("Loading India map boundaries");
  const globeRef = useRef(null);
  const dataRef = useRef({ states: [], outline: [], loaded: false });
  const previousKeyRef = useRef("");

  useEffect(() => {
    if (!hostRef.current) return undefined;
    const globe = Globe({
      rendererConfig: { antialias: true, alpha: false, powerPreference: "high-performance" },
    })(hostRef.current)
      .globeImageUrl("https://cdn.jsdelivr.net/npm/three-globe/example/img/earth-blue-marble.jpg")
      .backgroundColor("#030812")
      .showAtmosphere(true)
      .atmosphereColor("#2a7de1")
      .atmosphereAltitude(0.2)
      .polygonAltitude(0.025)
      .polygonCapColor(() => "rgba(227,18,11,.52)")
      .polygonSideColor(() => "rgba(227,18,11,.55)")
      .polygonStrokeColor(() => "rgba(255,255,255,.92)")
      .polygonsTransitionDuration(0)
      .pathPointLat((point) => point[1])
      .pathPointLng((point) => point[0])
      .pathPointAlt(() => 0.004)
      .pathColor(() => "#e3120b")
      .pathStroke(0.35)
      .pathTransitionDuration(0)
      .arcColor(() => ["rgba(255,255,255,.1)", "rgba(255,255,255,.95)"])
      .arcAltitude(0.16)
      .arcStroke(0.1)
      .arcDashLength(0.35)
      .arcDashGap(0.16)
      .arcDashInitialGap(() => 0.15)
      .arcDashAnimateTime(1300)
      .pointAltitude("alt")
      .pointRadius("radius")
      .pointColor("color")
      .ringColor(() => (t) => "rgba(227,18,11," + (1 - t) + ")")
      .ringMaxRadius("maxR")
      .ringPropagationSpeed("speed")
      .ringRepeatPeriod("period");

    globe.renderer().setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    const controls = globe.controls();
    controls.enableDamping = true;
    controls.dampingFactor = 0.075;
    controls.enableZoom = false;
    controls.autoRotate = false;
    globeRef.current = globe;

    const resize = () => {
      if (!hostRef.current) return;
      const rect = hostRef.current.getBoundingClientRect();
      globe.width(Math.max(1, rect.width)).height(Math.max(1, rect.height));
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(hostRef.current);

    Promise.all([
      fetch(COUNTRY_URL).then((response) => response.ok ? response.json() : null).catch(() => null),
      fetch(STATES_URL).then((response) => {
        if (!response.ok) throw new Error("India state boundary data could not be loaded.");
        return response.json();
      }),
    ]).then(([countries, states]) => {
      const india = (countries?.features || []).find((feature) => {
        const properties = feature.properties || {};
        return properties.ADMIN === "India" || properties.ADM0_A3 === "IND" || properties.ISO_A3 === "IND";
      });
      dataRef.current = {
        states: states.features || [],
        outline: ringsFor(india),
        loaded: true,
      };
      globe.pathsData(dataRef.current.outline);
      if (!mapSettledRef.current) {
        mapSettledRef.current = true;
        continueRender(mapHandleRef.current);
      }
    }).catch((error) => {
      console.error("Video Studio map assets:", error);
      if (!mapSettledRef.current) {
        mapSettledRef.current = true;
        cancelRender(new Error("Unable to load India map boundaries: " + error.message));
      }
    });

    return () => {
      observer.disconnect();
      globe._destructor?.();
      globeRef.current = null;
    };
  }, []);

  useEffect(() => {
    const globe = globeRef.current;
    if (!globe || !dataRef.current.loaded) return;

    if (phase === "intro") {
      if (previousKeyRef.current !== "intro") {
        globe.polygonsData([]);
        globe.arcsData([]);
        globe.pointsData([]);
        globe.ringsData([]);
        globe.pathsData(dataRef.current.outline);
      }
      globe.pointOfView({ lat: 14 + 6 * progress, lng: -250 + 322 * progress, altitude: 2.9 }, 0);
      previousKeyRef.current = "intro";
      return;
    }

    if (phase === "outro") {
      if (previousKeyRef.current !== "outro") {
        globe.polygonsData([]);
        globe.arcsData([]);
        globe.pointsData([]);
        globe.ringsData([]);
        globe.pathsData([]);
      }
      const lastFeature = dataRef.current.states.find(
        (feature) => stateName(feature) === normalize(previousStory?.state),
      );
      const lastCenter = lastFeature ? centroidFor(lastFeature) : { lat: 20, lng: 78 };
      const t = Math.max(0, Math.min(1, progress));
      const eased = t * t * (3 - 2 * t);
      globe.pointOfView({
        lat: lastCenter.lat + (18 - lastCenter.lat) * eased,
        lng: lastCenter.lng + (92 - lastCenter.lng) * eased,
        altitude: 0.42 + (2.9 - 0.42) * eased,
      }, 0);
      previousKeyRef.current = "outro";
      return;
    }

    if (!story) return;
    const key = String(story.position);
    if (["national", "multi_state"].includes(String(story.geo_scope || "").toLowerCase())) {
      if (previousKeyRef.current !== key) {
        globe.polygonsData([]);
        globe.pathsData(dataRef.current.outline);
        globe.arcsData([]);
        globe.pointsData([]);
        globe.ringsData([]);
        previousKeyRef.current = key;
      }
      const priorFeature = findState(dataRef.current.states, previousStory?.state);
      const priorIsNational = !previousStory || ["national", "multi_state"].includes(String(previousStory.geo_scope || "").toLowerCase());
      const priorCenter = priorFeature && !priorIsNational ? centroidFor(priorFeature) : { lat: 18, lng: 78 };
      const t = Math.max(0, Math.min(1, storyProgress / 0.48));
      let camera;
      if (t < 0.46) {
        const easedOut = smooth(t / 0.46);
        const startAltitude = priorFeature && !priorIsNational ? 0.46 : 2.9;
        camera = {
          lat: priorCenter.lat + (18 - priorCenter.lat) * easedOut,
          lng: priorCenter.lng + (78 - priorCenter.lng) * easedOut,
          altitude: startAltitude + (2.9 - startAltitude) * easedOut,
        };
      } else {
        const easedIn = smooth((t - 0.46) / 0.54);
        camera = { lat: 18, lng: 78, altitude: 2.9 + (1.55 - 2.9) * easedIn };
      }
      globe.pointOfView(camera, 0);
      return;
    }
    const selectedFeature = findState(dataRef.current.states, story.state);
    const selected = selectedFeature ? [selectedFeature] : [];
    const center = story.map_center
      ? { lat: Number(story.map_center.lat), lng: Number(story.map_center.lng) }
      : selected.length ? centroidFor(selected[0]) : { lat: 18, lng: 78 };
    const priorFeature = findState(dataRef.current.states, previousStory?.state);
    const priorIsNational = !previousStory || ["national", "multi_state"].includes(String(previousStory.geo_scope || "").toLowerCase());
    const priorCenter = priorFeature && !priorIsNational ? centroidFor(priorFeature) : { lat: 18, lng: 78 };

    if (previousKeyRef.current !== key) {
      globe.pathsData(selected.length ? [] : dataRef.current.outline);
      globe.polygonsData(selected);
      globe.arcsData(selected.length && priorFeature && !priorIsNational ? [{
        startLat: priorCenter.lat,
        startLng: priorCenter.lng,
        endLat: center.lat,
        endLng: center.lng,
      }] : []);
      globe.pointsData(selected.length ? [{
        lat: center.lat, lng: center.lng, alt: 0.05,
        radius: 0.18, color: "#e3120b",
      }] : []);
      globe.ringsData(selected.length ? [{
        lat: center.lat, lng: center.lng, maxR: 1, speed: 0.8, period: 1450,
      }] : []);
      previousKeyRef.current = key;
    }

    // Pull back to the full-India view, then travel in to the next state.
    const t = Math.max(0, Math.min(1, storyProgress / 0.48));
    const india = { lat: 18, lng: 78, altitude: 2.9 };
    const startAltitude = priorFeature && !priorIsNational ? 0.46 : india.altitude;
    let camera;
    if (t < 0.46) {
      const easedOut = smooth(t / 0.46);
      camera = {
        lat: priorCenter.lat + (india.lat - priorCenter.lat) * easedOut,
        lng: priorCenter.lng + (india.lng - priorCenter.lng) * easedOut,
        altitude: startAltitude + (india.altitude - startAltitude) * easedOut,
      };
    } else {
      const easedIn = smooth((t - 0.46) / 0.54);
      camera = {
        lat: india.lat + (center.lat - india.lat) * easedIn,
        lng: india.lng + (center.lng - india.lng) * easedIn,
        altitude: india.altitude + ((selected.length ? 0.46 : 1.55) - india.altitude) * easedIn,
      };
    }
    globe.pointOfView(camera, 0);
  }, [story, previousStory, phase, progress, storyProgress]);

  return <div className="pnb-globe" ref={hostRef} />;
}
