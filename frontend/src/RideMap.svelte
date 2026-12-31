<script lang="ts">
  import type {
    CanvasSource,
    GeoJSONSource,
    ImageSource,
    Map,
    Marker,
    Popup,
    PositionAnchor,
    StyleSpecification,
  } from "maplibre-gl";
  import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
  import { onMount, untrack } from "svelte";
  import { follow } from "./along";
  import type { Loop, PassStatus, Position, RainPicture, Start, Waypoint } from "./api";
  import { OTHER_DARK, OUTLINE, ROUTE } from "./cardmap";
  import { calm, mapTheme, rainPaint, themed } from "./darkmap.svelte";
  import { isLink, kilometres, reasons } from "./format";
  import { LAST_ZOOM } from "./offline";
  import type { Shadows } from "./Shadows.svelte";
  import { hours, KINDS } from "./Stops.svelte";
  import { type Pass, PASSES } from "./passport";
  import { MAP_STYLE } from "./swisstopo";

  let {
    start,
    end = null,
    rider = null,
    loops,
    selected,
    pointed = null,
    closed = [],
    rain = null,
    shadows = null,
    hasPlaces = true,
    onlyFill = false,
    share = $bindable(null),
    waypoints = [],
    marked = -1,
    chosen = null,
    covered = 48,
    onchoose,
    onpick,
    onselect,
    onmove,
  }: {
    start: Start | null;
    end?: Start | null;
    /** Where the rider is, or should be by the plan. */
    rider?: Position | null;
    loops: Loop[];
    selected: Loop | null;
    /** The one whose card the rider points at in the list. */
    pointed?: Loop | null;
    /** The passes that are closed, wherever they are. */
    closed?: PassStatus[];
    rain?: RainPicture | null;
    shadows?: Shadows | null;
    /** Whether fuel stations and rest stops are shown. */
    hasPlaces?: boolean;
    /** Only those where the rider has to fill up. */
    onlyFill?: boolean;
    /** The place on the ride that the rider looks at, from 0 at the start to 1 at the end. */
    share?: number | null;
    /** Numbered, and the rider can drag them. */
    waypoints?: Waypoint[];
    /** The one that stands out. */
    marked?: number;
    /** The ids of the chosen passes, while the rider chooses some (FR62). Otherwise none show. */
    chosen?: string[] | null;
    /** Adds the pass, or removes it. The field beside the map does the same. */
    onchoose?: (id: string) => void;
    /** The height of the buttons at its top, in px. */
    covered?: number;
    /** Gives back whether the place was needed. If not, the tap can show what is there. */
    onpick: (position: Position) => boolean;
    /** The rider can choose one of the other loops here. The list does the same with buttons. */
    onselect?: (loop: Loop) => void;
    onmove?: (index: number, position: Position) => void;
  } = $props();

  const OTHER = "#605d52";
  const PLATE = "#fffefb";
  const SIGNS = ["fuel", "rest", "fill"];
  const OFFERED = ["offered-outline", "offered"];
  const SWITZERLAND: [Position, Position] = [
    [5.9, 45.8],
    [10.55, 47.85],
  ];

  let container: HTMLDivElement;
  let map = $state.raw<Map>();
  let theme: ReturnType<typeof themed> | undefined;
  /** Added while they are wanted, above or below others. */
  const WEATHER = ["rain", "shadows"];
  const isDark = $derived(mapTheme.isDark);
  /** Not while the browser has taken the graphics away, as it may do in the background. */
  let ready = $state(false);
  let missing = $state(false);
  let MarkerClass: typeof Marker | undefined;
  let PopupClass: typeof Popup | undefined;
  let fitted = false;
  /** By the rider, who then decides what is in sight. */
  let isMoved = false;
  const REACH = 20; // Pixels, for gloves
  const line = $derived(selected?.line);
  const way = $derived(line && follow(line));
  type Way = ReturnType<typeof follow>;
  const others = $derived(
    onselect
      ? loops.filter((loop) => loop !== selected).map((loop) => [loop, follow(loop.line)] as const)
      : [],
  );
  let hint: Popup | undefined;

  /** Without a network, there are no closer tiles than those of a saved ride. */
  function limitZoom() {
    map?.setMaxZoom(navigator.onLine ? null : LAST_ZOOM + 0.99);
  }

  onMount(() => {
    let gone = false;
    let created: Map | undefined;
    void (async () => {
      try {
        const [maplibre] = await Promise.all([
          import("maplibre-gl"),
          import("maplibre-gl/dist/maplibre-gl.css"), // A phone needs it once the map is opened.
        ]);
        if (gone) return;
        maplibre.setWorkerUrl(workerUrl);
        MarkerClass = maplibre.Marker;
        PopupClass = maplibre.Popup;
        created = new maplibre.Map({
          container,
          style: MAP_STYLE,
          // MapLibre asks again when it gets the graphics back, then with the layers from below.
          transformStyle: (_, style) =>
            theme ? withoutWeather(style) : (theme = themed(calm(style))).first(),
          bounds: SWITZERLAND,
          fitBoundsOptions: { padding: 8 },
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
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
        created.on("click", ({ lngLat, point }) => {
          if (tapPasses(point)) return;
          if (onpick([lngLat.lng, lngLat.lat])) return;
          const place: Position = [lngLat.lng, lngLat.lat];
          const own = chosenAt(place, point);
          const other = otherAt(place, point, own);
          if (!tell(point) && other) {
            offer(undefined);
            return onselect!(other);
          }
          look(own);
          isHovering = false;
        });
        // After a tap here or beside the map, a phone also says that a mouse left. The rider still
        // wants to read then.
        let isHovering = false;
        created.on("mousemove", ({ lngLat, point, originalEvent }) => {
          isHovering = true;
          const place: Position = [lngLat.lng, lngLat.lat];
          if (chosen) return namePasses(point);
          const own = chosenAt(place, point);
          // A click on a sign opens the sign.
          const isSign = (originalEvent.target as Element).closest(".closed");
          offer(isSign ? undefined : otherAt(place, point, own), place);
          look(own);
        });
        created.on("mouseout", () => {
          offer(undefined);
          if (isHovering) share = null;
          isHovering = false;
        });
        created.on("movestart", ({ originalEvent }) => {
          if (originalEvent) isMoved = true;
        });
        // The chart below it changed its size.
        created.on("resize", () => {
          if (!isMoved) fit(false);
        });
        created.on("webglcontextlost", () => (ready = false));
        let styled = false;
        created.on("style.load", () => {
          styled = true;
          if (!map) return;
          ready = true; // It has the graphics back. Its signs are loaded again too, a little later.
          created!.once("idle", () => theme!.signs(created!, isDark, SIGNS));
        });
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

  /** They are added again once the map is ready, with what is right by then. */
  const withoutWeather = (style: StyleSpecification): StyleSpecification => ({
    ...style,
    sources: Object.fromEntries(
      Object.entries(style.sources).filter(([id]) => !WEATHER.includes(id)),
    ),
    layers: style.layers.filter(({ id }) => !WEATHER.includes(id)),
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
        paint: {
          "line-color": color,
          "line-width": width,
          "line-opacity": 0,
          "line-opacity-transition": { duration: 400, delay: 0 },
        },
      });
    line("others", "others", OTHER, 3);
    line("route-outline", "route", OUTLINE, 8);
    line("route", "route", ROUTE, 4);
    // Above the chosen one, or it would have gaps where both use the same road.
    line("offered-outline", "others", PLATE, 10);
    line("offered", "others", OUTLINE, 6);
    for (const id of OFFERED) {
      target.setFilter(id, ["==", ["get", "id"], ""]);
      target.setPaintProperty(id, "line-opacity", 1); // Under the mouse, there is no time to fade.
    }
    target.addSource("places", { type: "geojson", data: empty });
    for (const kind of SIGNS) target.addImage(kind, sign(kind), { pixelRatio: 2 });
    target.addLayer({
      id: "places",
      source: "places",
      type: "symbol",
      layout: {
        "icon-image": ["get", "sign"],
        "symbol-sort-key": ["get", "order"], // Where they don't all fit, the most important stay.
      },
    });
    addPasses(target);
  }

  /** At the top, so that no name of a place covers them. */
  function addPasses(target: Map) {
    target.addSource("passes", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });
    const isIn = ["get", "isIn"] as unknown as boolean;
    target.addLayer({
      id: "passes",
      source: "passes",
      type: "circle",
      paint: { "circle-radius": ["case", isIn, 8, 5], "circle-stroke-width": 2 },
    });
    if (!target.getStyle().glyphs) return;
    target.addLayer({
      id: "pass-names",
      source: "passes",
      type: "symbol",
      layout: {
        // Below this zoom, there is only space for those that the rider chose.
        "text-field": [
          "step",
          ["zoom"],
          ["case", isIn, ["get", "name"], ""],
          NAMES_FROM,
          ["get", "name"],
        ],
        "text-font": ["Frutiger Neue Condensed Bold"], // Of swisstopo, as in its style
        "text-size": 14,
        "text-variable-anchor": ["top", "bottom", "left", "right"],
        "text-radial-offset": 0.8,
        "symbol-sort-key": ["case", isIn, 0, 1],
      },
      paint: { "text-halo-width": 2 },
    });
  }

  const passes = (its: string[] | null) => ({
    type: "FeatureCollection" as const,
    features: (its ? PASSES : []).map(({ id, name, lon, lat }) => ({
      type: "Feature" as const,
      properties: { name, isIn: its!.includes(id) },
      geometry: { type: "Point" as const, coordinates: [lon, lat] },
    })),
  });

  $effect(() => {
    if (map && ready) map.getSource<GeoJSONSource>("passes")!.setData(passes(chosen));
  });
  $effect(() => {
    if (!map || !ready) return;
    const [ink, paper] = isDark ? [PLATE, OUTLINE] : [OUTLINE, PLATE];
    map.setPaintProperty("passes", "circle-color", ["case", ["get", "isIn"], ink, paper]);
    map.setPaintProperty("passes", "circle-stroke-color", ink);
    if (!map.getStyle().glyphs) return;
    map.setPaintProperty("pass-names", "text-color", ink);
    map.setPaintProperty("pass-names", "text-halo-color", paper);
  });

  /** Those within reach, the nearest first. */
  function passesAt({ x, y }: Point): Pass[] {
    if (!map || !chosen) return [];
    const reach = matchMedia("(pointer: coarse)").matches ? REACH : 10;
    return PASSES.map((pass) => {
      const at = map!.project([pass.lon, pass.lat]);
      return { pass, away: Math.hypot(at.x - x, at.y - y) };
    })
      .filter(({ away }) => away <= reach)
      .sort((a, b) => a.away - b.away)
      .map(({ pass }) => pass);
  }

  /** Below the mouse. A finger sees the name once it has chosen the pass. */
  function namePasses(point: Point) {
    const its = passesAt(point);
    map!.getCanvas().style.cursor = its.length ? "pointer" : "";
    if (!its.length || question?.isOpen() || !PopupClass) {
      hint?.remove();
      hint = undefined;
      return;
    }
    hint ??= new PopupClass({ closeButton: false, closeOnClick: false, offset: 12 });
    hint
      .setLngLat([its[0]!.lon, its[0]!.lat])
      .setText(its.map(({ name }) => name).join(", "))
      .addTo(map!);
  }

  /** Asks which of several passes the rider means. */
  let question: Popup | undefined;
  $effect(() => {
    if (chosen) return;
    question?.remove();
    hint?.remove();
    hint = undefined;
  });

  /** Gives back whether the tap was for passes. */
  function tapPasses(point: Point): boolean {
    const its = passesAt(point);
    if (!its.length) return !!question?.isOpen(); // The tap only closes it.
    hint?.remove();
    hint = undefined;
    if (its.length === 1) onchoose!(its[0]!.id);
    else ask(its);
    return true;
  }

  function ask(its: Pass[]) {
    const box = document.createElement("div");
    box.className = "question";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", "Which passes?");
    // The tap can be anywhere, and what doesn't fit scrolls.
    box.style.maxHeight = `${Math.max(120, container.clientHeight / 2 - 40)}px`;
    for (const { id, name } of its) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "control";
      button.lang = "de";
      button.textContent = name;
      const show = () => button.setAttribute("aria-pressed", String(chosen!.includes(id)));
      show();
      button.addEventListener("click", () => {
        onchoose!(id);
        show();
      });
      box.append(button);
    }
    box.addEventListener("keydown", ({ key }) => {
      if (key !== "Escape") return;
      question?.remove();
      map!.getCanvas().focus();
    });
    question?.remove();
    const at: Position = [its[0]!.lon, its[0]!.lat];
    question = new PopupClass!({ closeButton: false, offset: 14, anchor: sideOf(at) })
      .setLngLat(at)
      .setDOMContent(box)
      .addTo(map!);
  }

  /**
   * Which side of its box touches the place, so that the box is where there is more room. MapLibre
   * would choose again whenever the map comes to rest, and then the box can jump.
   */
  function sideOf(at: Position): PositionAnchor {
    const { x, y } = map!.project(at);
    const { clientWidth: width, clientHeight: height } = container;
    const side = x < width / 3 ? "-left" : x > (width * 2) / 3 ? "-right" : "";
    return `${y < (covered + height) / 2 ? "top" : "bottom"}${side}`;
  }

  /** The letter that road signs use, on a plate. Where to fill up is the other way round. */
  function sign(kind: string): ImageData {
    const size = kind === "fill" ? 56 : 40;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = size;
    const draw = canvas.getContext("2d")!;
    const [plate, letter] = kind === "fill" ? [OUTLINE, PLATE] : [PLATE, OUTLINE];
    draw.fillStyle = plate;
    draw.strokeStyle = isDark ? letter : OUTLINE;
    draw.lineWidth = 3;
    draw.beginPath();
    draw.roundRect(2, 2, size - 4, size - 4, 8);
    draw.fill();
    draw.stroke();
    draw.fillStyle = letter;
    draw.font = `600 ${size * 0.6}px sans-serif`;
    draw.textAlign = "center";
    draw.textBaseline = "middle";
    draw.fillText(kind === "rest" ? "P" : "F", size / 2, size / 2 + 2);
    return draw.getImageData(0, 0, size, size);
  }

  $effect(() => {
    if (!map || !ready) return;
    theme!.colours(map, isDark);
    theme!.signs(map, isDark, SIGNS);
    for (const kind of SIGNS) map.updateImage(kind, sign(kind));
    map.setPaintProperty("others", "line-color", isDark ? OTHER_DARK : OTHER);
    map.setPaintProperty("route-outline", "line-color", isDark ? PLATE : OUTLINE);
  });

  type Point = { x: number; y: number };

  /** How far a point of the screen is from a ride, in pixels, and where on the ride. */
  function near(way: Way, place: Position, { x, y }: Point): [number, number] {
    const closest = way.shareAt(place);
    const on = map!.project(way.placeAt(closest));
    return [Math.hypot(on.x - x, on.y - y), closest];
  }

  /** How far the ride on the screen is from there, and where on it. */
  const chosenAt = (place: Position, point: Point): [number, number] =>
    map && way ? near(way, place, point) : [Infinity, 0];

  /** The chart shows the same place, if it is on the ride. */
  function look([away, closest]: [number, number]) {
    if (!map || !way) return;
    share = away <= REACH ? closest : null;
  }

  /** The grey ride there. On a road that both use, the ride on the screen comes first. */
  function otherAt(place: Position, point: Point, [chosen]: [number, number]): Loop | undefined {
    if (!map || !others.length) return;
    const reach = matchMedia("(pointer: coarse)").matches ? REACH : 9;
    let least = Math.min(reach, chosen - 4);
    let found: Loop | undefined;
    const { x, y } = point;
    // All four corners, because the rider can turn the map with the keyboard.
    const corners = [-reach, reach].flatMap((right) =>
      [-reach, reach].map((down) => map!.unproject([x + right, y + down])),
    );
    const [lons, lats] = [corners.map(({ lng }) => lng), corners.map(({ lat }) => lat)];
    const low: Position = [Math.min(...lons), Math.min(...lats)];
    const high: Position = [Math.max(...lons), Math.max(...lats)];
    for (const [loop, way] of others) {
      if (!way.canCross(low, high)) continue;
      const [away] = near(way, place, point);
      if (away < least) [least, found] = [away, loop];
    }
    return found;
  }

  let highlighted = ""; // Setting a filter takes a while, even if it changes nothing.

  /** Shows which ride a click would choose, or else the one that the rider points at in the list. */
  function offer(loop: Loop | undefined, place?: Position) {
    if (!map || !ready || !PopupClass) return;
    const next = (loop ?? pointed)?.id ?? "";
    if (next !== highlighted)
      for (const id of OFFERED) map.setFilter(id, ["==", ["get", "id"], next], { validate: false });
    highlighted = next;
    map.getCanvas().style.cursor = loop ? "pointer" : "";
    if (!loop) {
      hint?.remove();
      hint = undefined;
      return;
    }
    hint ??= new PopupClass({ closeButton: false, closeOnClick: false, offset: 12 });
    hint
      .setLngLat(place!)
      .setText(`Click to select: ${loop.name} (${kilometres(loop.metres)})`)
      .addTo(map);
  }

  $effect(() => {
    void others; // Nothing on offer may stay from the list before.
    offer(undefined);
  });

  const fill = $derived(selected?.fuel?.stops ?? []);
  /** The places with a sign on the map, by their number in the ride. */
  const signed = $derived(
    [...((hasPlaces && selected?.places) || []).entries()].filter(
      ([index]) => !onlyFill || fill.includes(index),
    ),
  );

  /** What the sign of a place stands for. */
  const meaning = (place: Loop["places"][number]) =>
    [
      place.name,
      place.name === KINDS[place.kind] ? "" : KINDS[place.kind],
      `After ${kilometres(place.metres)}`,
      hours(place),
    ]
      .filter(Boolean)
      .join(". ");

  /** Only by mouse or touch. For the keyboard and screen readers, a list says the same. */
  function tell(point: Point): boolean {
    if (!map || !PopupClass || !selected) return false;
    const [hit] = map.queryRenderedFeatures(
      [
        [point.x - REACH, point.y - REACH],
        [point.x + REACH, point.y + REACH],
      ],
      { layers: ["places"] },
    );
    const place = hit && selected.places[hit.properties.index];
    if (!place) return false;
    new PopupClass({ closeButton: false, offset: 12 })
      .setLngLat([place.lon, place.lat])
      .setText(meaning(place))
      .addTo(map);
    return true;
  }

  /** What is below this layer leaves the names of the places easy to read. */
  const names = (target: Map) => target.getStyle().layers.find(({ type }) => type === "symbol")?.id;

  const hasRain = $derived(!!rain);
  $effect(() => {
    if (!map || !ready || !hasRain) return;
    const target = map;
    const { image: url, corners: coordinates } = untrack(() => rain!);
    target.addSource("rain", { type: "image", url, coordinates });
    target.addLayer(
      {
        id: "rain",
        source: "rain",
        type: "raster",
        paint: {
          "raster-resampling": "nearest",
          "raster-fade-duration": 0,
          ...untrack(() => rainPaint(isDark)),
        },
      },
      "others",
    );
    return () => {
      if (!target.getSource("rain")) return; // The map is gone.
      target.removeLayer("rain");
      target.removeSource("rain");
    };
  });
  // The one before stays until the next is ready, so that the map doesn't flicker.
  $effect(() => {
    if (!map || !ready || !rain) return;
    const { image: url, corners: coordinates } = rain;
    map.getSource<ImageSource>("rain")?.updateImage({ url, coordinates });
  });

  const canvas = $derived(shadows?.canvas);
  $effect(() => {
    if (!map || !ready || !canvas) return;
    const target = map;
    const coordinates = untrack(() => shadows!.corners);
    target.addSource("shadows", { type: "canvas", canvas, coordinates, animate: false });
    target.addLayer(
      { id: "shadows", source: "shadows", type: "raster", paint: { "raster-fade-duration": 0 } },
      names(target),
    );
    return () => {
      if (!target.getSource("shadows")) return; // The map is gone.
      target.removeLayer("shadows");
      target.removeSource("shadows");
    };
  });
  $effect(() => {
    if (!map || !ready || !shadows) return;
    const source = map.getSource<CanvasSource>("shadows");
    source?.play(); // Takes the new picture from the canvas once.
    source?.pause();
  });
  $effect(() => {
    if (!map || !ready || !hasRain) return;
    void canvas; // The rain is above the shadows.
    for (const [name, value] of Object.entries(rainPaint(isDark)))
      map.setPaintProperty("rain", name as "raster-hue-rotate", value);
    // Light names can't be read through light rain.
    map.moveLayer("rain", isDark ? names(map) : "others");
  });

  $effect(() => {
    if (!map || !ready) return;
    map.getSource<GeoJSONSource>("places")!.setData({
      type: "FeatureCollection",
      features: signed.map(([index, { kind, lon, lat }]) => {
        const sign = fill.includes(index) ? "fill" : kind === "fuel" ? "fuel" : "rest";
        return {
          type: "Feature" as const,
          properties: { index, sign, order: ["fill", "fuel", "rest"].indexOf(sign) },
          geometry: { type: "Point" as const, coordinates: [lon, lat] },
        };
      }),
    });
  });

  // Spreading into Math.min fails in Safari above 65,000 points.
  const least = (values: number[]) => values.reduce((a, b) => Math.min(a, b));
  const most = (values: number[]) => values.reduce((a, b) => Math.max(a, b));

  const lines = (shown: Loop[]) => ({
    type: "FeatureCollection" as const,
    features: shown.map((loop) => ({
      type: "Feature" as const,
      properties: { id: loop.id },
      geometry: { type: "LineString" as const, coordinates: loop.line },
    })),
  });

  /** The whole ride, between the buttons on the map. */
  function fit(animate: boolean) {
    if (!map || !line) return;
    const lons = line.map(([lon]) => lon);
    const lats = line.map(([, lat]) => lat);
    const southWest: Position = [least(lons), least(lats)];
    const northEast: Position = [most(lons), most(lats)];
    const shown = map.getBounds();
    // The map must not jump while the rider moves waypoints.
    if (onmove && fitted && shown.contains(southWest) && shown.contains(northEast)) return;
    fitted = true;
    isMoved = false;
    // The marker stands above its point, and below the switches.
    const top = Math.min(untrack(() => covered) + 56, container.clientHeight * 0.45);
    map.fitBounds([southWest, northEast], {
      padding: container.clientHeight < 260 ? 16 : { top, right: 68, bottom: 48, left: 32 },
      // Otherwise it takes longer the farther the rider has zoomed in, up to 3.5 s.
      linear: true,
      duration: 300,
      animate: animate && !matchMedia("(prefers-reduced-motion: reduce)").matches,
    });
  }

  $effect(() => {
    if (!map || !ready) return;
    const target = map;
    const current = selected;
    const others = loops.filter((loop) => loop !== current);
    const drawn = [
      map.getSource<GeoJSONSource>("others")!.setData(lines(others)),
      map.getSource<GeoJSONSource>("route")!.setData(lines(current ? [current] : [])),
    ];
    let isOver = false;
    // The first rides appear softly, once they are ready. Later ones replace them at once.
    const fade = (opacity: number) => {
      for (const id of ["others", "route-outline", "route"])
        if (!isOver) target.setPaintProperty(id, "line-opacity", opacity);
    };
    if (current || others.length) void Promise.allSettled(drawn).then(() => fade(1));
    else fade(0);
    const stop = () => void (isOver = true);
    if (!current) return stop;
    const before = isMoved;
    isMoved = true; // One fit is enough if the size changes now.
    map.resize(); // The elevation below it may have just appeared.
    isMoved = before;
    fit(true);
    return stop;
  });

  $effect(() => {
    if (!map || !MarkerClass) return;
    const target = map;
    const Pin = MarkerClass;
    const pins = [start, end].flatMap((place) =>
      place
        ? [new Pin({ color: isDark ? PLATE : OUTLINE }).setLngLat(place.position).addTo(target)]
        : [],
    );
    if (rider) {
      const element = document.createElement("div");
      element.className = "rider";
      pins.push(new Pin({ element }).setLngLat(rider).addTo(target));
    }
    return () => pins.forEach((pin) => pin.remove());
  });

  /** A sign keeps the focus when the next answer has the same passes. */
  const closedNow = $derived(JSON.stringify(closed));
  const NAMES_FROM = 9; // Below this zoom, there is only space for the signs.

  /** With what the rider has to know about it. The list beside the map says it for those nearby. */
  function about(pass: PassStatus): HTMLElement {
    const { name } = pass;
    const text = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `${name} is closed`;
    text.append(title);
    for (const [i, { text: reason, source }] of reasons(pass).entries()) {
      text.append(i ? ` Also ${reason}. ` : `${reason.replace("closed", "")}. `);
      if (!isLink(source)) continue;
      const link = document.createElement("a");
      link.href = source!;
      link.textContent = "Source";
      link.setAttribute("aria-label", `${i ? "Second source" : "Source"} for ${name}`);
      link.setAttribute("aria-describedby", "others-closed"); // It gets the focus, not the text.
      text.append(link);
    }
    const others = document.createElement("div");
    others.id = "others-closed";
    others.textContent = "Passes without a sign can be closed too.";
    text.append(others);
    return text;
  }

  let held = ""; // The pass with the keyboard focus, while its sign is replaced.

  /** All signs can have the keyboard focus, also those outside of what the map shows. */
  function reveal(at: Position) {
    const { x, y } = map!.project(at);
    const { clientWidth: width, clientHeight: height } = container;
    const edge = 24; // Half a sign
    if (x >= edge && x <= width - edge && y >= covered + edge && y <= height - edge) return;
    isMoved = true;
    map!.jumpTo({ center: at });
  }

  $effect(() => {
    if (!map || !MarkerClass || !PopupClass) return;
    const target = map;
    const Sign = MarkerClass;
    let open: Popup | undefined;
    let opened = "";
    const signs = (JSON.parse(closedNow) as PassStatus[]).map((pass) => {
      const at: Position = [pass.lon!, pass.lat!];
      const element = document.createElement("button");
      element.type = "button";
      element.className = "closed";
      element.setAttribute(
        "aria-label",
        `${pass.name} ${reasons(pass)
          .map(({ text }) => text)
          .join(", and ")}`,
      );
      const name = document.createElement("span");
      name.textContent = `${pass.name} closed`;
      element.append(icon.content.cloneNode(true), name);
      element.addEventListener("click", (event) => {
        event.stopPropagation();
        // The rider can want the place beside the pass. With the keyboard, there is only the pass.
        const { left, top } = container.getBoundingClientRect();
        const tapped = target.unproject([event.clientX - left, event.clientY - top]);
        if (onpick(event.detail ? [tapped.lng, tapped.lat] : at)) return;
        const wasOpen = open?.isOpen() && opened === pass.name;
        open?.remove();
        if (wasOpen) return;
        opened = pass.name;
        const text = about(pass);
        text.addEventListener("keydown", ({ key }) => {
          if (key !== "Escape") return;
          open?.remove();
          element.focus();
        });
        open = new PopupClass!({ closeButton: false, offset: 16, anchor: sideOf(at) })
          .setLngLat(at)
          .setDOMContent(text)
          .addTo(target);
      });
      element.addEventListener("focus", () => {
        if (element.matches(":focus-visible")) reveal(at);
      });
      const added = new Sign({ element }).setLngLat(at).addTo(target);
      if (held === pass.name) untrack(() => element.focus());
      return { name: pass.name, element, added };
    });
    if (held && !signs.some(({ name }) => name === held)) target.getCanvas().focus();
    held = "";
    const zoomed = () => container.classList.toggle("near", target.getZoom() >= NAMES_FROM);
    zoomed();
    target.on("zoom", zoomed);
    return () => {
      target.off("zoom", zoomed);
      const focused = document.activeElement;
      const isInside = open?.getElement()?.contains(focused);
      held = isInside ? opened : (signs.find(({ element }) => element === focused)?.name ?? "");
      open?.remove();
      signs.forEach(({ added }) => added.remove());
    };
  });
  let icon = $state<HTMLTemplateElement>()!;

  let here: Marker | undefined;
  const isLooking = $derived(share !== null && !!way);
  $effect(() => {
    if (!map || !MarkerClass || !isLooking) return;
    const element = document.createElement("div");
    element.className = "here";
    const added = new MarkerClass({ element }).setLngLat([0, 0]).addTo(map);
    element.setAttribute("aria-hidden", "true"); // The chart says where it is.
    here = added;
    return () => added.remove();
  });
  // On its own, because it moves with every movement of the mouse.
  $effect(() => {
    if (map && isLooking && way) here?.setLngLat(way.placeAt(share!));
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
    numbered = markers.map((one) => one.getElement());
    return () => markers.forEach((one) => one.remove());
  });
  let numbered = $state.raw<HTMLElement[]>([]);
  $effect(() => numbered.forEach((one, i) => one.classList.toggle("marked", i === marked)));
</script>

<svelte:window ononline={limitZoom} onoffline={limitZoom} />

<div class="map">
  <div
    bind:this={container}
    class="canvas"
    role="region"
    aria-label={selected ? `Map of ${selected.name}` : "Map of Switzerland"}
  ></div>
  <template bind:this={icon}>
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M8 2.5h8L21.5 8v8L16 21.5H8L2.5 16V8Z" /><path class="bar" d="M7 12h10" />
    </svg>
  </template>
  {#if signed.length}
    <!-- For the keyboard and screen readers, which can't open the signs. -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="signs" role="region" aria-label="Fuel stations and rest stops" tabindex="0">
      <ul>
        {#each signed as [index, place] (index)}
          <li>{meaning(place)}</li>
        {/each}
      </ul>
    </div>
  {/if}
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
    right: var(--space-3);
    bottom: var(--space-12);
    left: var(--space-3);
    max-width: 24rem;
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--canvas);
    font: var(--text-meta);
  }

  .signs {
    position: absolute;
    right: var(--space-3);
    bottom: var(--space-12);
    left: var(--space-3);
    z-index: 2; /* Above the signs and their boxes */
    max-width: 24rem;
    margin-left: auto; /* Away from the handle of the panel */
    max-height: min(16rem, 50%);
    padding: var(--space-3);
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--canvas);
    font: var(--text-meta-small);
  }

  /* Like a link that skips the menu */
  .signs:not(:focus) {
    width: 1px;
    height: 1px;
    padding: 0;
    overflow: hidden;
    border: 0;
    clip-path: inset(50%);
  }

  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .map :global(.closed svg) {
    flex: none;
    width: 1.25rem;
    height: 1.25rem;
    fill: var(--danger-line);
  }

  .map :global(.closed .bar) {
    stroke: var(--danger);
    stroke-width: 3;
  }

  .map :global(.closed) {
    display: grid;
    place-items: center;
    width: var(--control-height);
    height: var(--control-height);
    padding: 0;
    border: 0;
    background: none;
    cursor: pointer;
  }

  .map :global(.rider) {
    width: 1.5rem;
    height: 1.5rem;
    border: 0.5rem solid #fffefb;
    border-radius: 50%;
    outline: 2px solid #201515;
    background: #201515;
  }

  /* The start, the waypoints, and what the rider reads stay above the signs. */
  .map :global(.maplibregl-marker:not(.closed)),
  .map :global(.maplibregl-popup) {
    z-index: 1;
  }

  .map :global(.closed span) {
    display: none;
    position: absolute;
    top: 2.1rem;
    padding: 0 0.375rem;
    border-radius: var(--radius-sm);
    background: var(--danger);
    color: var(--ink);
    font: var(--text-label);
    white-space: nowrap;
  }

  .map :global(.near .closed span) {
    display: block;
  }

  /* 48 px to touch, with a smaller circle inside. In the colours of the base map, like the route. */
  .map :global(.waypoint) {
    display: grid;
    place-items: center;
    width: var(--control-height);
    height: var(--control-height);
    background: radial-gradient(
      circle,
      #fffefb 0.62rem,
      #201515 0.66rem 0.74rem,
      transparent 0.78rem
    );
    color: #201515;
    font: var(--text-label);
    font-weight: 600;
    forced-color-adjust: none; /* Otherwise the browser removes the circles. */
    cursor: grab;
  }

  .map :global(.waypoint.marked) {
    z-index: 4;
    background: radial-gradient(
      circle,
      #201515 0.76rem,
      #fffefb 0.8rem 0.88rem,
      transparent 0.92rem
    );
    color: #fffefb;
  }

  .map :global(.here) {
    width: 1.125rem;
    height: 1.125rem;
    border: 4px solid #201515;
    border-radius: 50%;
    background: #fffefb;
    pointer-events: none;
  }

  /* Inside, because the map fills its place. */
  .map :global(.maplibregl-canvas:focus-visible) {
    outline-offset: -4px;
    border-radius: 0;
  }

  .map :global(.maplibregl-ctrl-attrib a:focus-visible) {
    outline-offset: -2px;
  }

  /* Like the switches beside it. */
  .map :global(.maplibregl-ctrl-group) {
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--canvas);
    box-shadow: none;
  }

  /* Gloves need larger controls than MapLibre's 29 px. */
  .map :global(.maplibregl-ctrl-group button) {
    width: var(--control-height);
    height: var(--control-height);
  }

  .map :global(.maplibregl-ctrl-group button:first-child) {
    border-radius: var(--radius) var(--radius) 0 0;
  }

  .map :global(.maplibregl-ctrl-group button:last-child) {
    border-top: 1px solid var(--hairline);
    border-radius: 0 0 var(--radius) var(--radius);
  }

  /* Instead of MapLibre's blue one. Inside, because the switches are close. */
  .map :global(.maplibregl-ctrl-group button:focus-visible) {
    outline: 2px solid var(--accent);
    outline-offset: -4px;
    box-shadow: none;
  }

  .map :global(.maplibregl-ctrl-attrib) {
    color: #201515;
    font: var(--text-label);
  }

  .map :global(.maplibregl-popup-content) {
    border-radius: var(--radius);
    color: #201515;
    font: var(--text-meta-small);
  }

  /* At the edge of the map, the tip is at a corner. It needs a straight edge, so the box moves. */
  .map
    :global(
      :is([class*="anchor-top-left"], [class*="anchor-bottom-left"]) .maplibregl-popup-content
    ) {
    margin-left: calc(-1 * var(--radius));
  }

  .map
    :global(
      :is([class*="anchor-top-right"], [class*="anchor-bottom-right"]) .maplibregl-popup-content
    ) {
    margin-right: calc(-1 * var(--radius));
  }

  .map :global(.question) {
    display: grid;
    gap: var(--space-2);
    min-width: 9rem;
    padding: 0.25rem; /* For the ring of the focus */
    overflow-y: auto;
  }

  .map :global(.maplibregl-ctrl-attrib a) {
    color: inherit;
    text-decoration: underline;
  }

  :global([data-theme$="dark"]) .map {
    & :global(.maplibregl-ctrl.maplibregl-ctrl-attrib),
    & :global(.maplibregl-popup-content) {
      background: var(--canvas);
      color: var(--ink);
    }

    & :global(.maplibregl-ctrl-group button span) {
      filter: invert(1);
    }

    /* The tip is the border towards the text. */
    & :global([class*="popup-anchor-top"] .maplibregl-popup-tip) {
      border-bottom-color: var(--canvas);
    }
    & :global([class*="popup-anchor-bottom"] .maplibregl-popup-tip) {
      border-top-color: var(--canvas);
    }
    & :global(.maplibregl-popup-anchor-left .maplibregl-popup-tip) {
      border-right-color: var(--canvas);
    }
    & :global(.maplibregl-popup-anchor-right .maplibregl-popup-tip) {
      border-left-color: var(--canvas);
    }
  }
</style>
