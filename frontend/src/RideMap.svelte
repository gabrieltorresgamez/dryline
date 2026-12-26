<script lang="ts">
  import type { GeoJSONSource, Map, Marker } from "maplibre-gl";
  import "maplibre-gl/dist/maplibre-gl.css";
  import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
  import { onMount } from "svelte";
  import type { Loop, Position, Start } from "./api";
  import { MAP_STYLE } from "./swisstopo";

  let {
    start,
    loops,
    selected,
    onpick,
  }: {
    start: Start | null;
    loops: Loop[];
    selected: Loop | null;
    onpick: (position: Position) => void;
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
  let marker: Marker | undefined;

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
        // One missing tile is no problem, but without the style there is no map.
        created.on("error", () => (missing = !created?.isStyleLoaded() && !ready));
        created.on("load", () => {
          addLayers(created!);
          map = created;
          ready = true;
          missing = false;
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
    map.fitBounds(
      [
        [Math.min(...lons), Math.min(...lats)],
        [Math.max(...lons), Math.max(...lats)],
      ],
      {
        // The marker stands above its point.
        padding: { top: 56, right: 32, bottom: 32, left: 32 },
        animate: !matchMedia("(prefers-reduced-motion: reduce)").matches,
      },
    );
  });

  $effect(() => {
    marker?.remove();
    if (map && start && MarkerClass) {
      marker = new MarkerClass({ color: OUTLINE }).setLngLat(start.position).addTo(map);
    }
  });
</script>

<div class="map">
  <div
    bind:this={container}
    class="canvas"
    role="region"
    aria-label={selected ? `Map of ${selected.name}` : "Map of Switzerland"}
  ></div>
  {#if missing}
    <p role="status">
      The map can't be loaded. Everything else still works. Type a place to set your start.
    </p>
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
    inset: 0;
    display: grid;
    place-content: center;
    max-width: 24rem;
    margin: auto;
    padding: var(--space-5);
    text-align: center;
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
