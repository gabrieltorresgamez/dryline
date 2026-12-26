<script lang="ts">
  import type { GeoJSONSource, Map, Marker } from "maplibre-gl";
  import "maplibre-gl/dist/maplibre-gl.css";
  import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
  import { onMount } from "svelte";
  import type { Loop, Position, Start, Waypoint } from "./api";
  import { LAST_ZOOM } from "./offline";
  import { MAP_STYLE } from "./swisstopo";

  let {
    start,
    end = null,
    loops,
    selected,
    waypoints = [],
    onpick,
    onmove,
  }: {
    start: Start | null;
    end?: Start | null;
    loops: Loop[];
    selected: Loop | null;
    /** Numbered, and the rider can drag them. */
    waypoints?: Waypoint[];
    onpick: (position: Position) => void;
    onmove?: (index: number, position: Position) => void;
  } = $props();

  // MapLibre takes only plain colours, and the base map is light in every theme.
  const ROUTE = "#ff4f00";
  const OUTLINE = "#201515";
  const OTHER = "#605d52";
  const SWITZERLAND: [Position, Position] = [
    [5.9, 45.8],
    [10.55, 47.85],
  ];

  let container: HTMLDivElement;
  let map = $state.raw<Map>();
  let ready = $state(false);
  let missing = $state(false);
  let MarkerClass: typeof Marker | undefined;
  let fitted = false;

  /** Without a network, there are no closer tiles than those of a saved ride. */
  function limitZoom() {
    map?.setMaxZoom(navigator.onLine ? null : LAST_ZOOM + 0.99);
  }

  onMount(() => {
    let gone = false;
    let created: Map | undefined;
    void (async () => {
      try {
        const maplibre = await import("maplibre-gl");
        if (gone) return;
        maplibre.setWorkerUrl(workerUrl);
        MarkerClass = maplibre.Marker;
        created = new maplibre.Map({
          container,
          style: MAP_STYLE,
          bounds: SWITZERLAND,
          fitBoundsOptions: { padding: 8 },
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          cooperativeGestures: matchMedia("(pointer: coarse)").matches,
        });
        created.touchZoomRotate.disableRotation();
        created.addControl(new maplibre.NavigationControl({ showCompass: false }));
        created.addControl(
          new maplibre.AttributionControl({
            compact: false,
            customAttribution:
              '<a href="https://www.swisstopo.admin.ch">© swisstopo</a>, routes: <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>',
          }),
        );
        created.on("click", ({ lngLat }) => onpick([lngLat.lng, lngLat.lat]));
        let styled = false;
        created.on("style.load", () => (styled = true));
        // One missing tile is no problem, but a missing style or layer is.
        created.on("error", (event) => {
          const { sourceId, tile } = event as { sourceId?: string; tile?: unknown };
          if (sourceId ? !tile : !styled) missing = true;
        });
        created.on("load", () => {
          addLayers(created!);
          map = created;
          ready = true;
          limitZoom();
        });
      } catch {
        missing = true; // For example without WebGL.
      }
    })();
    return () => {
      gone = true;
      created?.remove();
    };
  });

  function addLayers(target: Map) {
    const empty = { type: "FeatureCollection" as const, features: [] };
    const round = { "line-cap": "round" as const, "line-join": "round" as const };
    for (const id of ["others", "route"]) target.addSource(id, { type: "geojson", data: empty });
    const line = (id: string, source: string, color: string, width: number) =>
      target.addLayer({
        id,
        source,
        type: "line",
        layout: round,
        paint: { "line-color": color, "line-width": width },
      });
    line("others", "others", OTHER, 3);
    line("route-outline", "route", OUTLINE, 8);
    line("route", "route", ROUTE, 4);
  }

  // Spreading into Math.min fails in Safari above 65,000 points.
  const least = (values: number[]) => values.reduce((a, b) => Math.min(a, b));
  const most = (values: number[]) => values.reduce((a, b) => Math.max(a, b));

  const lines = (shown: Loop[]) => ({
    type: "FeatureCollection" as const,
    features: shown.map((loop) => ({
      type: "Feature" as const,
      properties: {},
      geometry: { type: "LineString" as const, coordinates: loop.line },
    })),
  });

  $effect(() => {
    if (!map || !ready) return;
    const current = selected;
    map
      .getSource<GeoJSONSource>("others")!
      .setData(lines(loops.filter((loop) => loop !== current)));
    map.getSource<GeoJSONSource>("route")!.setData(lines(current ? [current] : []));
    if (!current) return;
    const lons = current.line.map(([lon]) => lon);
    const lats = current.line.map(([, lat]) => lat);
    map.resize(); // The elevation below it may have just appeared.
    const southWest: Position = [least(lons), least(lats)];
    const northEast: Position = [most(lons), most(lats)];
    const shown = map.getBounds();
    // The map must not jump while the rider moves waypoints.
    if (onmove && fitted && shown.contains(southWest) && shown.contains(northEast)) return;
    fitted = true;
    map.fitBounds([southWest, northEast], {
      // The marker stands above its point.
      padding: { top: 56, right: 32, bottom: 32, left: 32 },
      animate: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    });
  });

  $effect(() => {
    if (!map || !MarkerClass) return;
    const target = map;
    const Pin = MarkerClass;
    const pins = [start, end].flatMap((place) =>
      place ? [new Pin({ color: OUTLINE }).setLngLat(place.position).addTo(target)] : [],
    );
    return () => pins.forEach((pin) => pin.remove());
  });

  $effect(() => {
    if (!map || !MarkerClass || !onmove) return;
    const target = map;
    const Numbered = MarkerClass;
    const move = onmove;
    const markers = waypoints.map(({ position }, i) => {
      const element = document.createElement("div");
      element.className = "waypoint";
      element.textContent = String(i + 1);
      const numbered = new Numbered({ element, draggable: true }).setLngLat(position).addTo(target);
      // The list of waypoints does the same with buttons.
      element.setAttribute("aria-hidden", "true");
      element.removeAttribute("tabindex");
      element.addEventListener("click", (event) => event.stopPropagation());
      numbered.on("dragend", () => {
        const { lng, lat } = numbered.getLngLat();
        move(i, [lng, lat]);
      });
      return numbered;
    });
    return () => markers.forEach((one) => one.remove());
  });
</script>

<svelte:window ononline={limitZoom} onoffline={limitZoom} />

<div class="map">
  <div
    bind:this={container}
    class="canvas"
    role="region"
    aria-label={selected ? `Map of ${selected.name}` : "Map of Switzerland"}
  ></div>
  {#if missing}
    <p role="status">The map can't be loaded completely. You can still plan a ride.</p>
  {/if}
</div>

<style>
  .map,
  .canvas {
    width: 100%;
    height: 100%;
  }

  .map {
    position: relative;
    background: var(--canvas-soft);
  }

  p {
    position: absolute;
    top: var(--space-3);
    right: calc(var(--control-height) + var(--space-6));
    left: var(--space-3);
    max-width: 24rem;
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--canvas);
    font: var(--text-meta);
  }

  /* 48 px to touch, with a smaller circle inside. In the colours of the base map, like the route. */
  .map :global(.waypoint) {
    display: grid;
    place-items: center;
    width: var(--control-height);
    height: var(--control-height);
    background: radial-gradient(circle, #fffefb 0.8rem, #201515 0.85rem 0.95rem, transparent 1rem);
    color: #201515;
    font: var(--text-label);
    font-weight: 600;
    cursor: grab;
  }

  /* Gloves need larger controls than MapLibre's 29 px. */
  .map :global(.maplibregl-ctrl-group button) {
    width: var(--control-height);
    height: var(--control-height);
  }

  .map :global(.maplibregl-ctrl-attrib) {
    color: #201515;
    font: var(--text-label);
  }

  .map :global(.maplibregl-ctrl-attrib a) {
    color: #201515;
    text-decoration: underline;
  }
</style>
