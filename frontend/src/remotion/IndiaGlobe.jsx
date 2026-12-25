import { useEffect, useRef } from "react";
import Globe from "globe.gl";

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
  if (!points.length) return { lat: 22.5, lng: 79 };
  const lng = points.reduce((sum, point) => sum + point[0], 0) / points.length;
  const lat = points.reduce((sum, point) => sum + point[1], 0) / points.length;
  return { lat, lng };
}

export default function IndiaGlobe({ story, previousStory, phase, progress = 0 }) {
  const hostRef = useRef(null);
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
    }).catch((error) => {
      console.error("Video Studio map assets:", error);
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
      globe.polygonsData([]);
      globe.arcsData([]);
      globe.pointsData([]);
      globe.ringsData([]);
      globe.pathsData(dataRef.current.outline);
      const lng = -250 + 322 * progress;
      const lat = 14 + 6 * progress;
      globe.pointOfView({ lat, lng, altitude: 2.9 }, 0);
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
      globe.pointOfView({ lat: 18, lng: 72 + 20 * progress, altitude: 2.9 }, 0);
      previousKeyRef.current = "outro";
      return;
    }

    if (!story) return;
    const key = String(story.position);
    if (previousKeyRef.current !== key) {
      const selected = dataRef.current.states.filter((feature) => stateName(feature) === normalize(story.state));
      const center = selected.length ? centroidFor(selected[0]) : { lat: 22.5, lng: 79 };
      const prior = previousStory?.state
        ? dataRef.current.states.find((feature) => stateName(feature) === normalize(previousStory.state))
        : null;
      const priorCenter = prior ? centroidFor(prior) : null;
      globe.pathsData([]);
      globe.polygonsData(selected);
      globe.pointOfView({ lat: center.lat, lng: center.lng, altitude: 0.42 }, 1800);
      globe.arcsData(priorCenter ? [{
        startLat: priorCenter.lat,
        startLng: priorCenter.lng,
        endLat: center.lat,
        endLng: center.lng,
      }] : []);
      globe.pointsData([{
        lat: center.lat,
        lng: center.lng,
        alt: 0.05,
        radius: 0.18,
        color: "#e3120b",
      }]);
      globe.ringsData([{
        lat: center.lat,
        lng: center.lng,
        maxR: 1,
        speed: 0.8,
        period: 1450,
      }]);
      previousKeyRef.current = key;
    }
  }, [story, previousStory, phase, progress]);

  return <div className="pnb-globe" ref={hostRef} />;
}
