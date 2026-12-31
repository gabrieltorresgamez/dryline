<script lang="ts">
  import { onMount, setContext, tick, untrack } from "svelte";
  import { MediaQuery } from "svelte/reactivity";
  import {
    type DayOutlook,
    daysOf,
    findLoops,
    legalNotice,
    isClosed,
    type Loop,
    loopDays,
    loopsOn,
    makeLoops,
    MOST_SHOWN,
    message,
    type Position,
    type RainPicture,
    type Ride,
    rideOver,
    type Roads,
    type Start,
    type Suggestions,
    together,
    type Waypoint,
  } from "./api";
  import { isListMissing } from "./ClosedRoads.svelte";
  import type { Copy } from "./copy";
  import DayBar from "./DayBar.svelte";
  import { nextDaylight, tomorrow } from "./daylight";
  import { agedDays, bestOf, nextDay, nextDays } from "./days";
  import Export from "./Export.svelte";
  import { dayName, duration, minutesLater, shortName, swissDate } from "./format";
  import { readGpx } from "./gpx";
  import { fromLink, isRideLink, type Shared } from "./link";
  import LoopDetails from "./LoopDetails.svelte";
  import LoopFacts from "./LoopFacts.svelte";
  import LoopWeather from "./LoopWeather.svelte";
  import LoopList, { type Making } from "./LoopList.svelte";
  import { dropMaps, keepMap } from "./offline";
  import { allStops, calculate, fromFile, type Own, IN_FILE } from "./own";
  import RideChart, { type Dock } from "./RideChart.svelte";
  import type { MapAccess } from "./PlaceField.svelte";
  import RideForm, { type Kind, unusual } from "./RideForm.svelte";
  import { fromPassportLink, isPassportLink, MOST_CHOSEN, namesOf } from "./passport";
  import Navigate from "./Navigate.svelte";
  import OverPasses from "./OverPasses.svelte";
  import Passport from "./Passport.svelte";
  import Overlays from "./Overlays.svelte";
  import RideMap from "./RideMap.svelte";
  import {
    addCopy,
    addHeights,
    bikeOf,
    drop,
    DEFAULT_PREFERENCES,
    dropEverything,
    keepPanel,
    loadPanel,
    fuelOf,
    isFirstVisit,
    isKept,
    keep,
    keepPreferences,
    keepStart,
    keepStamps,
    keepView,
    loadPreferences,
    loadStart,
    loadRides,
    loadStamps,
    PASSPORT,
    RIDES,
    loadView,
    rideId,
    type Saved,
  } from "./saved";
  import SavedRides from "./SavedRides.svelte";
  import type { Shadows as ShadowPicture } from "./Shadows.svelte";
  import Share from "./Share.svelte";
  import Settings from "./Settings.svelte";
  import Sources from "./Sources.svelte";
  import { surprise } from "./surprise";
  import { noted, warnings } from "./warnings";
  import type { Height } from "./swisstopo";
  import { isUnderway, type Trip } from "./trip";
  import TripStop from "./Trip.svelte";
  import Welcome from "./Welcome.svelte";
  import WaypointEditor from "./WaypointEditor.svelte";
  import { aged, clock, dayAndClock, partAt } from "./weather";

  let view = $state<"form" | "loops" | "own" | "shared" | "trip">("form");
  let start = $state<Start | null>(loadStart());
  let end = $state<Start | null>(null);
  let kind = $state<Kind>("round");
  /** The ids of the passes for a round trip over them (FR62). */
  let chosen = $state.raw<string[]>([]);
  let aim = $state<"start" | "end" | "passes">("start");
  const { date: firstDate, ...firstTimes } = nextDaylight();
  let date = $state(firstDate);
  let entries = $state({ ...loadPreferences(), ...firstTimes });
  /** The rides on this device. */
  let rides = $state.raw(loadRides());
  let hasPreferences = $state(isKept());
  /** The ids of the ridden passes (FR58). */
  let stamps = $state.raw(loadStamps());
  /** In place of everything else in the panel, which stays as it was. */
  let isPassport = $state(false);
  let passportNews = $state("");
  let passportProblem = $state("");
  /** Fewer options, never fewer warnings (FR52). */
  let isSimple = $state(loadView());
  /** Says what Dryline is for, in place of the form (FR55). */
  let isWelcome = $state(isFirstVisit());
  /** When the ride on the screen was loaded, if it comes from this device. */
  let loaded = $state<string | null>(null);
  let rain = $state.raw<RainPicture | null>(null);
  let shadows = $state.raw<ShadowPicture | null>(null);
  /** What the rider chose. Otherwise they only show if the range of the bike is known (FR8). */
  let wantsPlaces = $state<boolean | null>(null);
  /** The size of the chart below the map. */
  let dock = $state<Dock>("compact");
  /** In px, once there was one. The next one takes the same space. */
  let chartHeight = $state(0);
  // There is room for the heights and the weather below the map.
  const isWide = new MediaQuery("(width >= 60rem) and (height > 30rem)");
  // The map is beside the panel. The same as in the styles below.
  const isSide = new MediaQuery(
    "(width >= 60rem) and (height >= 18rem), (width >= 40rem) and (height >= 18rem) and (height <= 30rem)",
  );
  /** Elsewhere, the map covers the screen when the rider asks for it. */
  let isMapOpen = $state(false);
  let wasMapOpen = $state(false); // Before, a phone loads no map.
  const isMapOnTop = $derived(isMapOpen && !isSide.current);
  /** The rider hid the panel to see more of the map. */
  let hidesPanel = $state(false);
  const isPanelHidden = $derived(hidesPanel && isSide.current);
  /** What the hidden panel is about. Its warnings must not go unnoticed. */
  const behind = $derived.by(() => {
    if (!selected) return "Plan a ride";
    const count = warnings(selected).length;
    return `${selected.name}, ${count} ${count === 1 ? "warning" : "warnings"}`;
  });
  const NARROWEST = 320;
  /** As the styles have it: 26rem, which is more with large text. */
  const STANDARD = 26 * (parseFloat(getComputedStyle(document.documentElement).fontSize) || 16);
  let windowWidth = $state(0);
  /** Longer lines are hard to read, and the map needs half of the window, if it has that at first. */
  const widest = $derived(Math.max(STANDARD, Math.min(640, Math.floor(windowWidth / 2))));
  /** In px, once the rider chose one. */
  let panelWidth = $state(loadPanel());
  let sideWidth = $state(0);
  /** Where on the handle the rider holds it, and whether it moved. */
  let grip: number | null = null;
  let isPulled = false;

  function grabEdge(event: PointerEvent & { currentTarget: HTMLElement }) {
    if (event.button || !event.isPrimary) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    grip = event.clientX - event.currentTarget.getBoundingClientRect().left;
    isPulled = false;
  }

  function pullEdge(event: PointerEvent) {
    // Another finger, or the end was never told, because the phone was turned.
    if (grip === null || !event.isPrimary || !event.buttons) return;
    const width = event.clientX - grip;
    if (!isPulled && Math.abs(width - (isPanelHidden ? 0 : sideWidth)) < 4) return; // Only a click
    isPulled = true;
    hidesPanel = width < NARROWEST / 2;
    if (!hidesPanel) resizePanel(width);
  }

  function releaseEdge(event: PointerEvent) {
    if (!event.isPrimary) return;
    if (isPulled && !hidesPanel) keepPanel(panelWidth!);
    else if (isPulled) panelWidth = loadPanel(); // On its way out, it became the narrowest.
    grip = null;
  }

  function resizePanel(width: number) {
    panelWidth = Math.round(Math.max(NARROWEST, Math.min(width, widest)));
  }

  function edgeKey(event: KeyboardEvent) {
    const step = { ArrowLeft: -32, ArrowRight: 32 }[event.key];
    // With another key, it is for the browser, such as the way back.
    if (!step || isPanelHidden || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    resizePanel(Math.min(panelWidth ?? sideWidth, widest) + step);
    keepPanel(panelWidth!);
  }

  function clickEdge({ detail }: MouseEvent) {
    // The end of a drag is a click too, but a key isn't.
    if (!isPulled || !detail) hidesPanel = !hidesPanel;
    isPulled = false;
  }

  let opener: HTMLElement | null = null;
  /** The height of the buttons of the form or ride, which stay at the end of the panel. */
  let covered = $state(0);
  let actionsHeight = $state(0);
  let dockHeight = $state(0);
  let layersHeight = $state(48);
  let told = $state("");
  /** What a new calculation of the rider's own ride brought, for screen readers. */
  let news = $state("");
  let ride = $state.raw<Ride | null>(null);
  /** The rider's choice from the last search that worked, for all further ones until a reload. */
  let included: Pick<Ride, "includeUnknown" | "includeClosed"> = {};
  let found = $state.raw<Suggestions | null>(null);
  let selected = $state.raw<Loop | null>(null);
  /** The one whose card the rider points at in the list. */
  let pointed = $state.raw<Loop | null>(null);
  /** The place on the ride that the rider looks at, on the chart or on the map. */
  let share = $state<number | null>(null);
  /** Whether the list of loops shows only the selected one, with everything about it. */
  let isOpen = $state(false);
  /** The list to go back to from the rider's own ride. */
  let suggestions = $state.raw<Suggestions | null>(null);
  let own = $state.raw<Own | null>(null);
  /** Otherwise the rider only looks at it, in the same order as any other ride. */
  let isEditing = $state(false);
  /** The waypoint whose buttons are shown, and that stands out on the maps. */
  let waypoint = $state.raw<Waypoint | null>(null);
  const markedAt = $derived(own && waypoint ? own.waypoints.indexOf(waypoint) : -1);
  const showsEditor = $derived(view === "own" && isEditing && !isSimple);
  /** It was on this device, and is calculated again. */
  let isReopened = $state(false);
  /** The saved ride that the days are about, until it is changed (FR30). Otherwise the list. */
  let rated = $state.raw<Own | null>(null);
  let shared = $state.raw<Shared | null>(null);
  /** Of the shared ride. The address can be that of a passport for a moment. */
  let rideLink = $state("");
  /** The ride that has begun, for the screen at a stop (FR20). */
  let trip = $state.raw<(Trip & { leave: () => void }) | null>(null);
  /** Where the rider is, or should be by the plan. */
  let here = $state.raw<Position | null>(null);
  let tripBar = $state(0);
  let sharing = $state(false);
  let shareProblem = $state("");
  let busy = $state(false);
  /** The other day that is on its way, as long as the app is busy. */
  let loadingDay = $state("");
  let problem = $state("");
  /** Who gets a tapped place. It can say what became of it. */
  let listener = $state.raw<((place: Start) => string | void) | null>(null);
  /** Gets the place where the rider is, as long as the screen asks for it. */
  let lost: ((place: Start) => void) | null = null;
  /** Shown on the map after a tap, while the map covers everything else. */
  let heard = $state("");
  let run = 0;

  // Only the panel says what is new, or what went wrong.
  $effect(() => {
    void [isPassport, passportNews, passportProblem, view, isOpen, sharing, busy, making];
    void [found, problem, shareProblem, told];
    hidesPanel = false;
  });

  /** The way back of the phone closes it too. */
  function openMap() {
    if (isMapOpen) return;
    opener = document.activeElement as HTMLElement | null;
    heard = "";
    isMapOpen = wasMapOpen = true;
    history.pushState(null, "");
    void focus("close-map");
  }

  let isClosing = false; // A second tap would leave the app.
  function closeMap() {
    if (isClosing) return;
    isClosing = true;
    history.back();
  }

  // A turned phone shows the map beside the panel.
  $effect(() => {
    if (!isSide.current) return;
    wasMapOpen = true; // It stays when the keyboard takes away the height.
    if (untrack(() => isMapOpen)) closeMap();
  });

  async function mapClosed() {
    isClosing = false;
    if (!isMapOpen) return;
    isMapOpen = false;
    await tick();
    if (opener?.isConnected) opener.focus();
  }

  setContext<MapAccess>("map", {
    get isApart() {
      return !isSide.current;
    },
    open: openMap,
    showPanel: () => (hidesPanel = false),
  });

  // On a phone, the list has no chart that could say something about the place.
  const hasChart = $derived(isWide.current || view !== "loops" || isOpen || isMapOpen);
  const line = $derived(selected?.line);
  $effect(() => {
    void [line, hasChart];
    share = null; // It was on another ride, or nothing would explain it any more.
  });

  /** How far each screen is from the start, so that the next one comes from the right side. */
  const depth = $derived.by(() => {
    if (isMapOnTop) return 30;
    if (isPassport) return 20;
    if (view === "form") return isWelcome ? 0 : 2;
    if (view === "shared") return 5; // The form lists it, too.
    if (view === "trip") return 10; // From any of the screens after the list
    if (view === "own") return showsEditor ? 6 : 5;
    return isOpen || isSurprise ? 4 : 3;
  });
  let panel: HTMLElement;
  let passport = $state<HTMLElement>();
  let mapView: HTMLElement;
  let last: number | null = null; // null: the page is only being opened.
  $effect(() => {
    const now = depth;
    if (last !== null && now !== last) {
      const screen = now === 30 ? mapView : now === 20 ? passport! : panel;
      const side = now > last ? "from-right" : "from-left";
      screen.classList.add(side);
      screen.getBoundingClientRect(); // It has to start there.
      screen.classList.remove(side);
    }
    if (last !== null) last = now;
  });

  function showView(simple: boolean) {
    isSimple = simple;
    // The other fields are gone, or there again.
    aim = !simple && kind === "passes" && start ? "passes" : "start";
  }

  function setView(simple: boolean) {
    showView(simple);
    keepView(simple);
  }

  /** The middle of the arrival window at the place that the rider points at (FR53). */
  const arrival = $derived.by(() => {
    const part = share === null || !selected ? null : partAt(selected, share);
    return part ? (Date.parse(part.earliest) + Date.parse(part.latest)) / 2 : null;
  });
  /** From the first to the last arrival of the ride, for the rain on the map (FR54). */
  const span = $derived.by(() => {
    const parts = selected?.forecast.parts;
    if (!parts?.length) return null;
    return { from: Date.parse(parts[0]!.earliest), to: Date.parse(parts.at(-1)!.latest) };
  });

  function closeWelcome() {
    isWelcome = false;
    keepView(isSimple); // From now on, it isn't the first visit.
  }

  const EXAMPLE: Start = { name: "Zürich main station", position: [8.5402, 47.3782] };

  /** A normal search. Nothing of it is kept as the rider's own settings. */
  async function showExample() {
    keepView(isSimple);
    const start = EXAMPLE;
    const { riding, roads, limits } = DEFAULT_PREFERENCES;
    const { date, leave, back } = tomorrow();
    const times = { date, leave, back, maxRidingMinutes: riding, breakMinutes: null };
    await find({ start, end: null, ...times, roads, limits, fuel: null });
  }

  function setEnd(place: Start | null) {
    end = place;
    if (place) kind = "oneWay";
    else if (kind === "oneWay") kind = "round";
    if (!place) aim = kind === "passes" && start ? "passes" : "start"; // The other field is gone.
  }
  /** What became of the loops that Dryline makes for this ride. */
  let making = $state.raw<Making>({ isBusy: false, count: 0, problem: "" });
  /** The next days, each with its best loop of this search. found null: not known yet (FR56). */
  let week = $state.raw<{ days: string[]; found: DayOutlook[] | null }>({ days: [], found: null });
  let dayProblem = $state("");
  /** Of this search, also those that don't fit on the day that is shown. */
  let all = $state.raw<Loop[]>([]);
  /** What the search left out, and for which day. */
  let left: Pick<Suggestions, "closed" | "unknown" | "best_days"> & { date: string };
  let search = new AbortController();

  /** Shows the newest request only. Gives back whether it worked. */
  async function show(request: () => Promise<Suggestions>, next: () => void): Promise<boolean> {
    const current = ++run;
    busy = true;
    loadingDay = "";
    problem = "";
    news = "";
    try {
      const answer = aged(await request(), Date.now());
      if (current !== run) return true;
      loaded = null;
      told = "";
      found = answer;
      selected = answer.loops[0] ?? null;
      sharing = false;
      isOpen = false;
      next();
      return true;
    } catch (error) {
      if (current !== run) return true;
      problem = message(error);
      return false;
    } finally {
      if (current === run) busy = false;
    }
  }

  async function focus(id: string) {
    await tick();
    const target = document.getElementById(id);
    // Safari's engine refuses the focus on the map that just became visible, unless it is asked.
    if (target && getComputedStyle(target).visibility === "visible") target.focus();
  }

  /** Keeps the ride on the screen on this device, also its forecast and warnings. */
  function keepRide(planned: Saved["plan"], loop: Loop, isFavourite: boolean): boolean {
    // One without closed passes avoids those that close later.
    const includeClosed = planned?.ride.includeClosed && isClosed(loop);
    const { passes: _, ...ride } = planned?.ride ?? {}; // Its way is fixed now.
    const plan = planned && { ...planned, ride: { ...(ride as Ride), includeClosed } };
    const hash = plan ? null : rideLink;
    const now = keep(rides, {
      id: plan ? rideId(plan.own, plan.ride) : hash!,
      name: plan ? plan.own.name : shared?.name || "Shared ride",
      isFavourite,
      loaded: new Date().toISOString(),
      found: { ...found!, loops: [loop], closed: [], unknown: [] },
      plan,
      hash,
    });
    if (!now) return false;
    rides = now;
    keepView(isSimple); // Otherwise the ride would give new riders the full view the next time.
    kept = { id: now[0]!.id, line: loop.line };
    if (heights?.line === loop.line) keepHeights(loop, heights.points);
    return true;
  }

  /** The last ride that was kept, and the heights along the last one on the screen. */
  let kept: { id: string; line: Position[] } | null = null;
  let heights: { line: Position[]; points: Height[] } | null = null;

  /** They arrive on their own, often after the ride was kept. */
  function keepHeights({ line }: Loop, points: Height[]) {
    heights = { line, points };
    if (kept?.line === line) rides = addHeights(rides, kept.id, points);
  }

  /** The map along a ride that was opened, and not along those that are no longer kept (FR46). */
  async function keepOpened(plan: Saved["plan"], loop: Loop) {
    if (!keepRide(plan, loop, false)) return;
    try {
      await keepMap(linesOf(rides)[0]!); // As it is kept, with fewer points
      await dropMaps(linesOf(rides));
    } catch {
      // It opens without the map then, and the map says so.
    }
  }

  async function saveRide(plan: Saved["plan"], loop: Loop) {
    if (!keepRide(plan, loop, true)) {
      told = "This browser has no room for it, or doesn't allow saving. Save it as GPX instead.";
      return;
    }
    told = "Saved. Loading the map along it…";
    const current = run;
    const before = wipes;
    let result = "Saved. You can open it without a network, with the map along it.";
    try {
      await keepMap(loop.line);
    } catch {
      result = "Saved, but the map along it isn't available without a network.";
    }
    if (before !== wipes) return dropMaps(linesOf(rides));
    if (current === run && selected?.id === loop.id) told = result;
  }

  const isSaved = (id: string) => rides.some((one) => one.id === id && one.isFavourite);

  /** Shows it at once as it was, and loads the current forecast. */
  async function openSaved(saved: Saved) {
    const isTrip = isUnderway(saved.found.loops[0]!, Date.now());
    if (!saved.plan) {
      if (isTrip && openSharedTrip(saved)) return;
      if (location.hash === saved.hash) return openLink();
      location.hash = saved.hash!;
      return;
    }
    const { own: plan, ride: asked } = saved.plan;
    run++;
    busy = false;
    stopSearch();
    own = plan;
    rated = null;
    isEditing = false;
    isReopened = true;
    start = asked.start;
    setEnd(plan.end);
    ride = asked;
    date = asked.date;
    const { leave, back, roads } = asked;
    const { limits, bike } = entries; // They belong to the rider, not to the ride.
    const breaks = asked.breakMinutes === null ? "auto" : String(asked.breakMinutes);
    entries = { leave, back, riding: asked.maxRidingMinutes, breaks, roads, limits, bike };
    suggestions = null;
    problem = "";
    showSaved(saved);
    view = "own";
    if (isTrip) return openTrip(plan, selected!, () => void renew(saved));
    const renewed = renew(saved);
    await focus("own-title");
    await renewed;
  }

  /** The day on which a saved ride opens, until it is calculated for it. */
  let opensOn = $state("");

  /** The current forecast of a saved ride and its next days, or the next day if it is over. */
  async function renew({ plan, found }: Saved) {
    const { own, ride: asked } = plan!;
    const [loop] = found.loops;
    const isOn = isUnderway(loop!, Date.now());
    const isPast = asked.date < swissDate();
    if (isOn && isPast) return; // After midnight, it stays as it was.
    const isOver = isPast || Date.parse(loop!.forecast.back) <= Date.now();
    const seconds = loop!.riding_seconds + loop!.break_seconds;
    opensOn = date = isOver ? nextDay(asked.back, seconds) : asked.date;
    const next = { ...asked, date, limits: entries.limits, fuel: fuelOf(entries.bike) };
    void rateDays(own, next);
    // The rider hasn't chosen the next day. During a ride, its plan has to stay.
    await reload(own, next, !isOver && !isOn);
  }

  /** On which of the next days a saved ride would be good (FR30). */
  async function rateDays(plan: Own, next: Ride) {
    // A ride of today can end later than planned, and then today still counts.
    const days = nextDays(next.date, next.date === swissDate() ? "24:00" : next.back);
    rated = plan;
    week = { days, found: null };
    const stops = allStops(plan, next.start).map((stop): Position => stop.position);
    const found = await daysOf([stops], next, days).catch(() => null);
    if (week.days === days) week = { days, found: bestOf(days, found) }; // Unknown without an answer
  }

  async function showOwnDay(day: string) {
    if (busy && day === loadingDay) return;
    const kept = keptPlan();
    if (day === ride!.date && !loaded) {
      if (busy && loadingDay) {
        run++; // The other day isn't wanted any more.
        busy = false;
      }
      // The app chose this day, and now the rider did too.
      if (kept?.plan && kept.plan.ride.date !== day)
        void keepOpened({ own: own!, ride: ride! }, selected!);
      return;
    }
    const { limits, bike } = entries; // The ride can still be as it was saved.
    const isOn = !!kept && day === ride!.date && isUnderway(kept.found.loops[0]!, Date.now());
    const showing = reload(own!, { ...ride!, date: day, limits, fuel: fuelOf(bike) }, !isOn);
    loadingDay = day;
    await showing;
  }

  /** During a ride, the device keeps it as it was planned, or it would no longer be underway. */
  async function reload(plan: Own, next: Ride, keeps: boolean) {
    const before = wipes;
    const warned = allWarnings();
    working = plan;
    const worked = await show(
      () => calculate(plan, next),
      () => {
        ride = next;
        date = next.date;
        news = newsAfter(warned);
      },
    );
    if (keeps && worked && before === wipes && ride === next && selected)
      void keepOpened({ own: plan, ride: next }, selected);
  }

  /** From the device, because at a stop there can be no network. */
  function openSharedTrip(saved: Saved): boolean {
    try {
      shared = fromLink(saved.hash!);
    } catch {
      return false; // From another version. The link says what is wrong.
    }
    run++;
    busy = false;
    stopSearch();
    rideLink = saved.hash!;
    history.replaceState(null, "", rideLink);
    ride = own = null;
    problem = "";
    showSaved(saved);
    view = "shared";
    openTrip(ownOfShared(shared), selected!, openLink);
    return true;
  }

  function showSaved(saved: Saved) {
    found = aged(saved.found, Date.now());
    selected = found.loops[0]!;
    loaded = saved.loaded;
    sharing = false;
    told = "";
  }

  function forget(saved: Saved) {
    rides = drop(rides, saved.id);
    void dropMaps(linesOf(rides));
    void focus(rides.length ? "saved-title" : "ride");
  }

  const linesOf = (all: Saved[]) => all.map((one) => one.found.loops[0]!.line);

  /** Whatever is still loading must not be kept after that. */
  let wipes = 0;
  function showPassport(news = "", problem = "") {
    [passportNews, passportProblem] = [news, problem];
    isPassport = true;
    void focus("passport-title");
  }

  async function closePassport() {
    isPassport = false;
    await focus("passport");
  }

  function setStamps(now: string[]) {
    stamps = now;
    passportProblem = keepStamps(now)
      ? ""
      : "This browser doesn't keep your passes. Copy the link below, or they are gone once you leave.";
  }

  const count = (many: number, what: string, more = `${what}s`) =>
    `${many} ${many === 1 ? what : more}`;

  /** Only adds stamps. */
  function openPassportLink() {
    try {
      const added = fromPassportLink(location.hash).filter((id) => !stamps.includes(id));
      showPassport(added.length ? `${count(added.length, "pass", "passes")} added` : "Nothing new");
      if (added.length) setStamps([...stamps, ...added]);
    } catch (error) {
      showPassport("", message(error));
    }
    // Otherwise, loading the page again would bring back a stamp that was removed since.
    // A shared ride behind it keeps its own link.
    history.replaceState(null, "", location.pathname + rideLink);
  }

  function addSaved(copy: Copy): string | null {
    const added = addCopy(copy);
    if (!added) return null;
    rides = loadRides();
    stamps = loadStamps();
    hasPreferences = isKept();
    entries = { ...entries, ...loadPreferences() };
    if (copy.start && !own) start = loadStart();
    panelWidth = loadPanel();
    showView(loadView());
    isWelcome = false;
    return `Added ${count(added.rides, "ride")} and ${count(added.passes, "pass", "passes")}.`;
  }

  function forgetEverything() {
    wipes++;
    told = "";
    dropEverything();
    start = null;
    rides = [];
    stamps = [];
    hasPreferences = false;
    panelWidth = null;
    const { date: day, ...times } = nextDaylight();
    date = day;
    entries = { ...loadPreferences(), ...times };
    showView(loadView());
    window.applyTheme();
    void dropMaps([]);
    if (view === "form") void focus(isWelcome ? "welcome-title" : "ride");
  }

  const LOST = "Your location isn't available. Tap the map where you are.";

  /** The screen for a stop, in place of the whole ride (FR20). */
  function openTrip(plan: Own, loop: Loop, refresh?: () => void) {
    const whole = { view, isOpen, own, ride, found, selected, loaded };
    const before = wipes;
    sharing = false;
    listener = null;
    told = "";
    problem = "";
    trip = {
      own: plan,
      loop,
      start: ride?.start ?? { name: shared!.meeting, position: shared!.stops[0]! },
      roads: ride?.roads ?? shared!.roads,
      breakMinutes: (ride ?? shared)!.breakMinutes,
      back: ride?.back ?? null,
      leave: () => {
        ({ view, isOpen, own, ride, found, selected, loaded } = whole);
        // More loops can have arrived in the meantime.
        if (view === "loops") found = suggestions;
        trip = null;
        age();
        void focus(`${view === "loops" ? "loop" : view}-title`);
        if (before === wipes) refresh?.(); // It would keep the ride again.
      },
    };
    found = { ...found!, loops: [loop], closed: [], unknown: [] };
    selected = loop;
    view = "trip";
    void focus("trip-title");
  }

  /** The next tap on the map says where the rider is (FR38). */
  function waitForPlace(next: ((place: Position) => void) | null) {
    if (problem === LOST) problem = "";
    lost = null;
    if (!next) return;
    problem = LOST;
    lost = ({ position }) => {
      if (isMapOnTop) closeMap();
      next(position);
    };
  }

  /** The ids of the random rides so far. null: the rider sees the list (FR57). */
  let surprises = $state.raw<string[] | null>(null);
  let noSurprise = $state("");
  const isSurprise = $derived(surprises !== null);

  function showSurprise() {
    age(); // An old forecast must not look good (QR18).
    const loop = surprise(found!.loops, surprises!);
    if (loop && loop.id !== surprises!.at(-1)) {
      surprises = [...surprises!, loop.id];
      void closeLoop(); // What is open belongs to the one before.
      return openLoop(loop);
    }
    const [what, other] = surprises!.length ? ["No other surprise", "other "] : ["No surprise", ""];
    surprises = null;
    // An empty list says itself why there is none.
    noSurprise = found!.loops.length
      ? `${what} this time: no ${other}ride is sure to meet your weather limits without a danger. Here are all of them.`
      : "";
    void closeLoop("loops-title");
  }

  async function find(
    asked: Ride,
    wantsSurprise = false,
    pressed = wantsSurprise ? "surprise" : "find",
  ) {
    const days = nextDays(asked.date, asked.back);
    const worked = await show(
      () => findLoops(asked, ratedOf(asked, days)),
      () => {
        ride = asked;
        included = { includeUnknown: asked.includeUnknown, includeClosed: asked.includeClosed };
        suggestions = found;
        left = { ...found!, date: asked.date };
        week = { days, found: null };
        dayProblem = "";
        surprises = wantsSurprise ? [] : null;
        noSurprise = "";
        view = "loops";
        if (isWelcome) {
          // The example, as if the rider had entered it, so that it can be changed.
          ({ start, date } = asked);
          entries = { ...entries, leave: asked.leave, back: asked.back };
          isWelcome = false;
        }
        const none = surprises;
        if (none) selected = null;
        void makeMore(asked).then(() => {
          if (none && none === surprises && ride === asked) showSurprise(); // Still wanted
        });
      },
    );
    if (!worked) isWelcome = false; // An answer that came too late leaves it open.
    // The button lost the focus while it was disabled.
    await focus(worked ? "loops-title" : pressed);
  }

  /** Not only the rides that are there, because some passes were avoided on the other day (FR61). */
  async function searchOn(day: string, pressed = "other-day") {
    const asked = { ...ride!, date: day };
    await find(asked, false, pressed);
    if (ride === asked) date = day;
  }

  const closed = $derived(found?.passes_closed ?? []);

  function stopSearch() {
    search.abort();
    making = { isBusy: false, count: 0, problem: "" };
  }

  /**
   * Adds them to the list once they are ready, also while the rider looks at something else.
   * Further ones come on top of those made before.
   */
  async function makeMore(asked: Ride, isFurther = false) {
    search.abort(); // Otherwise the server would still calculate the loops before.
    const current = (search = new AbortController());
    // Otherwise those made before, without unknown passes, are replaced.
    const kept = () => suggestions?.loops.filter((loop) => isFurther || !loop.isGenerated) ?? [];
    const count = kept().filter((loop) => loop.isGenerated).length;
    const added = isFurther ? 0 : undefined;
    making = { isBusy: true, count, added, problem: "" };
    const rated = ratedOf(asked, week.days);
    /** The bar, with the days of the new loops. */
    const rate = (...more: Suggestions["best_days"][]) => {
      if (!rated.length) return;
      week = {
        days: rated,
        found: bestOf(rated, isFurther ? week.found : left.best_days, ...more),
      };
    };
    const add = (made: Suggestions, isLater: boolean) => {
      const isBusy = !!made.has_more;
      if (!isBusy) rate(made.best_days);
      const more = made.loops.length;
      making = {
        isBusy,
        count: making.count + more,
        added: isFurther ? more : added,
        problem: "",
      };
      if (!suggestions) return;
      const now = Date.now();
      const isLast = isFurther || isLater;
      // The last ones that were added stay marked if there are no others.
      const before = (isLater ? suggestions.loops : kept()).map((loop) =>
        more ? { ...loop, isNew: false } : loop,
      );
      const fresh = made.loops.map((loop) => ({ ...loop, isNew: isLast }));
      // A further search doesn't always meet the same unknown roads.
      made.avoids_unknown ||= isLast && suggestions.avoids_unknown;
      suggestions = together(
        aged({ ...suggestions, loops: before }, now),
        aged({ ...made, loops: fresh }, now),
        asked,
        isLast,
      );
      all = isFurther ? [...all, ...fresh] : suggestions.loops;
      if (view !== "loops") return;
      found = suggestions;
      const same = found.loops.find((loop) => loop.id === selected?.id);
      selected = same ?? found.loops[0] ?? null;
      if (!same && isOpen) void closeLoop("loops-title"); // Not another one in its place.
    };
    try {
      const parts = makeLoops(
        asked,
        asked.end ? [] : (isFurther ? all : kept()).slice(0, MOST_SHOWN),
        current.signal,
        rated,
        // A surprise is one of all loops, and those over chosen passes come all at once.
        !isFurther && !asked.end && !asked.passes && !surprises,
      );
      let isLater = false; // The first ones are in the list already.
      for await (const made of parts) {
        if (current.signal.aborted) return;
        add(made, isLater);
        isLater = true;
      }
    } catch (error) {
      if (current.signal.aborted) return;
      // Those that came before the problem, also in a search that was stopped and repeated.
      const count = suggestions?.loops.filter((loop) => loop.isGenerated).length ?? 0;
      making = { isBusy: false, count, added, problem: message(error) };
      if (!isFurther) all = suggestions?.loops ?? [];
      if (count && !isFurther)
        rate(null); // Nobody has compared their days.
      else rate();
    }
  }

  /** Beyond the forecast, there is nothing to ask for. */
  const ratedOf = (asked: Ride, days: string[]) => (days.includes(asked.date) ? days : []);

  let dayRun = 0;

  /** The same loops on another day. */
  async function showDay(day: string): Promise<boolean> {
    dayProblem = "";
    if (day === ride!.date) {
      if (!busy || run !== dayRun) return true;
      run++; // The other day that is still loading isn't wanted any more.
      busy = false;
      return true;
    }
    const asked = { ...ride!, date: day };
    dayRun = run + 1;
    const showing = show(
      () => loopsOn(all, asked),
      () => {
        ride = asked;
        date = day;
        noSurprise = "";
        const { loops, unknown, closures_checked, closures_old, passes_closed } = found!;
        found = suggestions = {
          ...suggestions!,
          loops,
          // A closure can be over on another day. Those rides aren't compared again.
          closed: day === left.date ? left.closed : [],
          unknown: [...left.unknown, ...unknown],
          closures_checked,
          closures_old,
          passes_closed, // Bans depend on the day (FR61).
          searched: day === left.date ? undefined : left.date,
        };
      },
    );
    loadingDay = day;
    const worked = await showing;
    if (!worked) [dayProblem, problem] = [problem, ""];
    return worked;
  }

  /** From a day beyond the forecast. */
  async function showNextDays() {
    if (busy || making.isBusy) return;
    const current = ++run;
    const days = nextDays(swissDate(), ride!.back);
    busy = true;
    dayProblem = "";
    try {
      const answer = await loopDays(all, ride!, days);
      if (current !== run) return;
      const first = answer[0]?.date ?? days[0]!;
      if (!(await showDay(first)) || ride?.date !== first) return;
      week = { days, found: answer };
      await focus(`day-${first}`);
    } catch (error) {
      if (current !== run) return;
      busy = false;
      dayProblem = message(error);
    }
  }

  function openLoop(loop: Loop) {
    selected = loop;
    told = "";
    problem = "";
    isOpen = true;
    void focus("loop-title");
  }

  /** Chosen on the map, from the list or while another one is open. */
  async function selectLoop(loop: Loop) {
    isPassport = false;
    hidesPanel = false; // Only the panel shows the warnings of this ride.
    if (isOpen) {
      void closeLoop();
      return openLoop(loop);
    }
    selected = loop;
    pointed = null; // After a tap on the map, a card can keep the focus.
    await tick();
    document.getElementById(`open-${loop.id}`)?.scrollIntoView({ block: "nearest" });
  }

  async function closeLoop(next = selected ? `open-${selected.id}` : "loops-title") {
    isOpen = false;
    sharing = false;
    problem = "";
    listener = null;
    await focus(next);
  }

  async function update(changed: Ride) {
    const asked = { ...changed, includeClosed: ride?.includeClosed }; // Of this ride, not of the searches
    const current = { ...own!, end: asked.end };
    const worked = await show(
      () => calculate(current, asked),
      () => {
        own = current;
        ride = asked;
        suggestions = null; // They are for the old start and times.
        stopSearch();
        view = "own";
      },
    );
    if (worked && isReopened && ride === asked) void rateDays(current, asked);
    await focus(worked ? "own-title" : "find");
  }

  async function open(file: File, asked: Omit<Ride, "start" | "end">) {
    let opened: Awaited<ReturnType<typeof fromFile>>;
    const before = wipes;
    const worked = await show(
      async () => {
        opened = await fromFile(await readGpx(file), start, asked.roads);
        return calculate(opened.own, { ...asked, start: opened.start, end: opened.own.end });
      },
      () => {
        own = opened.own;
        isEditing = isReopened = false;
        start = opened.start;
        setEnd(opened.own.end);
        ride = { ...asked, start, end };
        suggestions = null;
        stopSearch();
        view = "own";
      },
    );
    if (worked && before === wipes && view === "own" && own && ride && selected)
      void keepOpened({ own, ride }, selected);
    await focus(worked ? "own-title" : isSimple ? "find" : "file");
  }

  function edit(loop: Loop) {
    surprises = null;
    run++; // A late answer must not close the editor.
    told = "";
    news = "";
    busy = false;
    own = ownOf(loop);
    isEditing = true;
    isReopened = false;
    found = { ...found!, loops: [loop], closed: [], unknown: [] };
    sharing = false;
    problem = "";
    view = "own";
    void focus("own-title");
  }

  const ownOf = (loop: Loop): Own => ({
    name: loop.name,
    publicName: loop.name,
    waypoints: loop.waypoints.map(({ name, lon, lat }) => ({
      name,
      position: [lon, lat],
      isPublic: !loop.isGenerated,
    })),
    end: ride?.end ?? null,
    privatePlaces: [],
    notes: [],
  });

  const ownOfShared = ({ name, stops, end, meeting }: Shared): Own => ({
    name: name || "Shared ride",
    publicName: name || "Shared ride",
    waypoints: stops.slice(1, -1).map((position) => ({ name: "", position, isPublic: false })),
    end: { name: end ?? meeting, position: stops.at(-1)! },
    privatePlaces: [],
    notes: [],
  });

  function startEditing() {
    isEditing = true;
    void focus("own-title");
  }

  /** Shows the new order at once, and goes back to the last one that works if this one doesn't. */
  let working: Own | null = null;
  let workingMarked: Waypoint | null = null;
  async function change(waypoints: Waypoint[], marked = waypoint) {
    if (!busy) [working, workingMarked] = [own, waypoint];
    waypoint = marked;
    const before = own!;
    const isLoop = before.name === before.publicName; // Not from a file
    const name =
      isLoop && !before.name.endsWith(", changed") ? `${before.name}, changed` : before.name;
    own = { ...before, name, publicName: isLoop ? name : before.publicName, waypoints };
    const next = own;
    const warned = allWarnings();
    if (
      !(await show(
        () => calculate(next, ride!),
        () => {
          [working, workingMarked] = [next, marked];
          news = newsAfter(warned);
        },
      ))
    ) {
      own = working;
      if (waypoint && !own?.waypoints.includes(waypoint)) waypoint = workingMarked;
    }
  }

  /** Of the ride on the screen, with those about the list of closed roads. */
  const allWarnings = () => [
    ...noted(selected!),
    ...(found!.closures_old ? ["Old list of closed roads"] : []),
    ...(isListMissing(found!) ? ["No list of closed roads"] : []),
  ];

  /** The warnings are below the waypoints, where the rider doesn't notice a new one. */
  function newsAfter(before: string[]): string {
    const added = allWarnings().filter((one) => !before.includes(one));
    return `Calculated again. ${added.length ? `New warnings: ${added.join(". ")}.` : "No new warnings."}`;
  }

  function moveWaypoint(i: number, position: Position) {
    isPassport = false;
    const moved = { name: "", position, isPublic: false };
    void change(own!.waypoints.with(i, moved), i === markedAt ? moved : waypoint);
  }

  function backToLoops() {
    run++; // Whatever is still being calculated belongs to the own ride.
    busy = false;
    problem = "";
    own = null;
    sharing = false;
    if (!suggestions) {
      setEnd(null); // It can belong to an opened file.
      return backToForm();
    }
    found = suggestions;
    selected = found.loops[0] ?? null;
    isOpen = false;
    view = "loops";
    age();
    void focus("loops-title");
  }

  function backToForm() {
    surprises = null;
    listener = null;
    if (busy && view === "own") own = working; // The last change isn't checked yet.
    run++;
    stopSearch();
    busy = false;
    problem = "";
    view = "form";
    found = null;
    selected = null;
    sharing = false;
    void focus(isWelcome ? "welcome-title" : "ride");
  }

  async function openLink() {
    if (isPassportLink(location.hash)) return openPassportLink();
    if (!isRideLink(location.hash)) return;
    rideLink = location.hash;
    isPassport = false;
    trip = null;
    stopSearch();
    const before = wipes;
    shared = null;
    ride = null; // The shared one has its own times and roads.
    found = null;
    selected = null;
    own = null;
    view = "shared";
    await show(
      () => {
        const read = (shared = fromLink(location.hash));
        const { date, time, breakMinutes, stops, name, roads, includeClosed } = read;
        const fuel = fuelOf(entries.bike);
        return rideOver(
          stops,
          { date, leave: time, breakMinutes, roads, fuel, includeClosed },
          name,
        );
      },
      () => {},
    );
    if (view !== "shared") return;
    if (found && selected) {
      if (before === wipes) void keepOpened(null, selected);
    } else {
      const saved = rides.find((one) => one.hash === rideLink);
      if (saved && shared) showSaved(saved); // Without a network
    }
    await focus("shared-title");
  }

  function leaveLink() {
    rideLink = "";
    history.replaceState(null, "", location.pathname);
    shared = null;
    backToForm();
  }

  onMount(async () => {
    void openLink();
    await tick();
    last = depth;
  });

  /** A forecast can get old while the page stays open. */
  function age() {
    if (week.found) {
      const found = agedDays(week.found);
      if (found !== week.found) week = { ...week, found };
    }
    if (!found) return;
    const now = aged(found, Date.now());
    if (now === found) return;
    found = now;
    selected = now.loops.find((loop) => loop.id === selected?.id) ?? null;
  }

  $effect(() => {
    const timer = setInterval(age, 60_000);
    return () => clearInterval(timer);
  });

  /** Not each minute, because what depends on it would move while the rider looks at it. */
  let cameBack = $state(Date.now());
  $effect(() => {
    void view;
    cameBack = Date.now();
  });
  /** Then the check from here is the main thing, and no longer sharing (FR20). */
  const isOnRide = $derived.by(() => {
    if (!selected || showsEditor || (view !== "own" && view !== "shared")) return false;
    const kept = keptPlan();
    const isSameDay = !kept?.plan || kept.plan.ride.date === ride?.date;
    return [selected, isSameDay && kept?.found.loops[0]].some(
      (loop) => loop && isUnderway(loop, cameBack),
    );
  });
  /** The ride on the screen as it is on the device, which can be for another day. */
  function keptPlan(): Saved | undefined {
    const id = view === "shared" ? rideLink : own && ride && rideId(own, ride);
    return rides.find((one) => one.id === id);
  }

  /** The buttons can be others now, and the focus must not get lost with them. */
  async function comeBack() {
    age();
    const before = document.activeElement;
    cameBack = Date.now();
    await tick();
    if (before && !before.isConnected)
      await focus(view === "form" ? "saved-title" : `${view}-title`);
  }

  /** Gives back whether the place was needed for something. */
  function pick(position: Position): boolean {
    isPassport = false; // The tap is for what is behind it.
    const place = { name: "Position on the map", position };
    if (view !== "form") {
      const needed = problem === LOST ? lost : listener; // It can be gone after the call.
      heard = needed?.(place) ?? ""; // While loops are shown, a tap would throw them away by accident.
      return needed !== null;
    }
    if (!busy) {
      if (isWelcome) closeWelcome();
      if (aim === "end") end = place;
      else if (!choosesPasses || !start || aim === "start") start = place;
    }
    return true;
  }

  /** The passes are on the map, and a tap adds or removes them (FR62). */
  const choosesPasses = $derived(
    view === "form" && kind === "passes" && !own && !isSimple && !isWelcome && !isPassport,
  );

  function choosePass(id: string) {
    if (busy) return;
    problem = "";
    if (chosen.includes(id)) chosen = chosen.filter((one) => one !== id);
    else if (chosen.length < MOST_CHOSEN) chosen = [...chosen, id];
    else problem = `${MOST_CHOSEN} passes are the most. Remove one first.`;
  }

  /** Of the ride on the screen. The form can say something else by now. */
  const others = $derived.by(() => {
    if (!ride) return [];
    const { breakMinutes, roads, limits, fuel } = ride;
    const breaks = breakMinutes === null ? "auto" : String(breakMinutes);
    return unusual({ breaks, roads, limits, bike: bikeOf(fuel) });
  });

  /** What a tap on the map does while it covers the screen. */
  const tapping = $derived.by(() => {
    if (view === "form") {
      if (choosesPasses && (aim !== "start" || !start)) {
        if (chosen.length) return `${chosen.length} chosen: ${namesOf(chosen).join(", ")}`;
        return start ? "Tap the passes that you want" : "Tap to pick the start, or passes";
      }
      const [name, place] = aim === "end" ? ["destination", end] : ["start", start];
      return place ? `Your ${name}: ${place.name}` : `Tap to pick the ${name}`;
    }
    if (problem === LOST) return LOST;
    if (heard) return heard;
    if (sharing) return "Tap to pick the place";
    return showsEditor ? "Tap to add a waypoint, or drag a number" : "";
  });

  const hasPlaces = $derived((isSimple ? null : wantsPlaces) ?? !!selected?.fuel);

  const marked = $derived.by((): Start | null => {
    if (view === "trip") return null;
    if (view === "shared") return shared && { name: shared.meeting, position: shared.stops[0]! };
    return view === "form" ? start : (ride?.start ?? null);
  });

  const markedEnd = $derived(
    view === "form"
      ? end
      : view === "shared"
        ? null
        : trip
          ? (trip.own.end ?? trip.start)
          : (ride?.end ?? null),
  );

  const isTooLong = $derived.by(() => {
    if (view !== "own" || !selected || !ride) return false;
    const { riding_seconds: riding, break_seconds: breaks, forecast } = selected;
    const total = Date.parse(forecast.back) - Date.parse(forecast.departure);
    return (
      clock(forecast.back) > ride.back ||
      total > 1000 * 60 * 60 * 24 ||
      riding + breaks > minutes(ride.back) * 60 - minutes(ride.leave) * 60 ||
      riding > ride.maxRidingMinutes * 60
    );
  });
  const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
</script>

<svelte:document onvisibilitychange={comeBack} />
<svelte:window
  bind:innerWidth={windowWidth}
  onhashchange={openLink}
  onpopstate={mapClosed}
  onstorage={({ key }) => {
    // Another tab. What this one couldn't keep stays on the screen.
    if (key === null || key === PASSPORT) stamps = loadStamps();
    if (key === null || key === RIDES) rides = loadRides();
  }}
/>

<!-- Screen readers get the full name. -->
{#snippet short(name: string)}
  {const its = $derived(shortName(name))}
  {#if its !== name}<span class="hidden">{name.slice(0, -its.length - 1)}</span>{" "}{/if}{its}
{/snippet}

{#snippet charts(loop: Loop)}
  <div class="charts" bind:offsetHeight={chartHeight}>
    {#if isWide.current || !isSide.current}
      <RideChart {loop} {isSimple} bind:share bind:dock onheights={keepHeights} />
    {:else}
      <RideChart {loop} {isSimple} bind:share onheights={keepHeights} />
    {/if}
  </div>
{/snippet}

<div
  class={["app", { wide: isPanelHidden }]}
  style:--covered="{view === 'form'
    ? covered
    : view === 'trip'
      ? tripBar
      : isWide.current
        ? actionsHeight
        : isSide.current
          ? 0
          : dockHeight}px"
  style:--panel={panelWidth && `clamp(${NARROWEST}px, ${panelWidth}px, ${widest}px)`}
>
  <header inert={isMapOnTop}>
    <a class="wordmark" href="/" aria-label="Dryline CH">DRYLINE<span>/</span>CH</a>
    <div class="settings">
      <button
        id="passport"
        type="button"
        class="control"
        aria-label="Your passport"
        title="Your passport"
        aria-pressed={isPassport}
        onclick={() => (isPassport ? closePassport() : showPassport())}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M5 3h12a2 2 0 0 1 2 2v16H5ZM8 16l4-7 4 7Z" />
        </svg>
        Passport
      </button>
      <Settings
        hasAny={rides.length > 0 || stamps.length > 0 || hasPreferences || panelWidth !== null}
        {isSimple}
        onview={setView}
        ondeleteall={forgetEverything}
        oncopy={addSaved}
      />
    </div>
  </header>

  {#snippet summary()}
    {#if ride}
      <div class="summary">
        <p class="meta-small">
          <strong>{ride.start.name}{ride.end ? ` to ${ride.end.name}` : ""}</strong><br />
          {dayName(ride.date)}, {ride.leave} to {ride.back}
          {#if ride.passes}<br />Over {namesOf(ride.passes).join(", ")}{/if}
          {#if isSimple && others.length}<br />Also set: {others.join(", ")}{/if}
        </p>
        <button type="button" class="control" onclick={backToForm}>Change</button>
      </div>
    {/if}
  {/snippet}

  {#snippet backButton()}
    <button type="button" class="control back" onclick={backToForm}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M19 12H5m6-6-6 6 6 6" />
      </svg>
      Back to the form
    </button>
  {/snippet}

  <!-- In place of the facts and the rest of a ride. -->
  {#snippet comingRide(text: string)}
    <p class="hidden" role="status">{text}</p>
    <div class="coming" aria-hidden="true">
      <i class="placeholder pulse"></i><i class="placeholder pulse"></i>
      <i class="placeholder pulse"></i>
    </div>
  {/snippet}

  {#snippet saving(plan: Saved["plan"], loop: Loop)}
    <button
      type="button"
      class="control"
      aria-label={isSaved(plan ? rideId(plan.own, plan.ride) : rideLink)
        ? "Saved"
        : "Save on this device"}
      disabled={busy || loaded !== null || isSaved(plan ? rideId(plan.own, plan.ride) : rideLink)}
      onclick={() => saveRide(plan, loop)}
    >
      {isSaved(plan ? rideId(plan.own, plan.ride) : rideLink) ? "Saved" : "Save"}
    </button>
  {/snippet}

  {#snippet updating(plan: Own, loop: Loop, day: string)}
    {#if day === swissDate() && !isOnRide}
      <button
        type="button"
        class="control way"
        disabled={busy}
        onclick={() => openTrip(plan, loop)}
      >
        On the way? Check from here
      </button>
    {/if}
  {/snippet}

  {#snippet checkButton(plan: Own, loop: Loop)}
    <button
      type="button"
      class="primary onward"
      disabled={busy}
      onclick={() => openTrip(plan, loop)}
    >
      Check from here
    </button>
  {/snippet}

  {#snippet lastSeen()}
    {#if loaded && !busy}
      <p>
        This is how the ride was on {dayAndClock(loaded)}. The weather and the roads can have
        changed.
      </p>
    {/if}
  {/snippet}

  <!-- While sharing, nothing else about the ride is in the way. Whoever shares it still has to
       confirm its warnings. -->
  {#snippet rideOrSharing(loop: Loop, planned: Own, problem = "")}
    {#if sharing && ride}
      <Share
        {loop}
        own={planned}
        {ride}
        {isSimple}
        bind:problem={shareProblem}
        listen={(next) => (listener = next)}
        onclose={() => {
          sharing = false;
          void focus("share");
        }}
      />
    {:else}
      <LoopDetails found={found!} {loop} {isSimple}>
        {#if !isWide.current}{@render rideActions(loop, planned)}{/if}
        {#if isSide.current && !isWide.current}{@render charts(loop)}{/if}
      </LoopDetails>
      <Sources found={found!} loops={[loop]} />
      {#if ride}{@render updating(planned, loop, ride.date)}{/if}
      <!-- Here, it pushes nothing away, and the styles keep it in sight. -->
      {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
      {#if isWide.current}{@render rideActions(loop, planned)}{/if}
    {/if}
  {/snippet}

  {#snippet shareButton()}
    {#if !sharing}
      <button
        id="share"
        type="button"
        class={isOnRide ? "control" : "primary"}
        disabled={busy}
        onclick={() => {
          if (problem === LOST) problem = ""; // Now a tap means the meeting point.
          sharing = true;
        }}
      >
        Share
      </button>
    {/if}
  {/snippet}

  <!-- Its place stays when it goes away, or the title could get other lines and move the rest. -->
  {#snippet editing(onclick: () => void, isHidden = false)}
    {#if !isSimple}
      <button
        type="button"
        class={["control", { later: isHidden }]}
        aria-label="Edit waypoints"
        aria-hidden={isHidden || null}
        disabled={isHidden}
        {onclick}
      >
        Edit
      </button>
    {/if}
  {/snippet}

  {#snippet rideActions(loop: Loop, planned: Own)}
    {#if ride}
      <div class="actions" bind:offsetHeight={actionsHeight}>
        <p role="status" class={["meta-small", { hidden: !told }]}>{told}</p>
        {#if isOnRide && isSide.current}{@render checkButton(planned, loop)}{/if}
        <div class="more">
          {#if isOnRide || isSide.current}{@render shareButton()}{/if}
          {@render taking(loop, ride.roads, {
            date: ride.date,
            way: `From ${ride.start.name} ${planned.end ? `to ${planned.end.name}` : "and back"}`,
            isFromLoop: planned.waypoints.some((stop) => stop.isPublic),
          })}
          {@render saving({ own: planned, ride }, loop)}
        </div>
      </div>
    {/if}
  {/snippet}

  <!-- A menu with one entry would only be one more tap. -->
  {#snippet taking(
    loop: Loop,
    roads: Roads,
    file: { date: string; way: string; isFromLoop: boolean },
    isMain = false,
    meeting?: string,
  )}
    {#if isSimple}<Export {isMain} {loop} {...file} />{:else}
      <Navigate {isMain} {loop} {roads} {meeting} {file} />
    {/if}
  {/snippet}

  {#snippet sharedActions(loop: Loop, plan: Shared)}
    <div class="actions" bind:offsetHeight={actionsHeight}>
      <p role="status" class={["meta-small", { hidden: !told }]}>{told}</p>
      {#if isOnRide && isSide.current}{@render checkButton(ownOfShared(plan), loop)}{/if}
      <div class="more">
        {@render taking(
          loop,
          plan.roads,
          {
            date: plan.date,
            way: `From ${plan.meeting} ${plan.end ? `to ${plan.end}` : "and back"}`,
            isFromLoop: plan.isFromLoop,
          },
          !isOnRide,
          plan.meeting,
        )}
        {@render saving(null, loop)}
      </div>
    </div>
  {/snippet}

  <main>
    {#if view !== "form" || !isWelcome}
      <h1 class="hidden">Find a motorcycle ride that fits your day</h1>
    {/if}
    <div class="side" inert={isMapOnTop} bind:offsetWidth={sideWidth}>
      <div class="scroll">
        {#if isPassport}
          <div class="panel" bind:this={passport}>
            <Passport
              {stamps}
              news={passportNews}
              problem={passportProblem}
              onstamp={(id) => {
                passportNews = "";
                setStamps(
                  stamps.includes(id) ? stamps.filter((one) => one !== id) : [...stamps, id],
                );
              }}
              onclose={closePassport}
            />
          </div>
        {/if}
        <div class={["panel", view]} hidden={isPassport} bind:this={panel}>
          <!-- Hidden instead of removed, so your entries stay. -->
          {#if view === "form" && isWelcome}
            <Welcome
              {busy}
              onplan={() => {
                closeWelcome();
                void focus("start");
              }}
              onexample={showExample}
            />
          {/if}
          <div hidden={view !== "form" || isWelcome || !rides.length}>
            {#if rides.length}
              <SavedRides {rides} now={cameBack} onopen={openSaved} ondelete={forget} />
            {/if}
          </div>
          <div hidden={view !== "form" || isWelcome}>
            <RideForm
              bind:start
              bind:end
              bind:kind
              bind:chosen
              bind:aim
              bind:date
              bind:entries
              bind:problem
              bind:covered
              {busy}
              {isSimple}
              onview={setView}
              own={own?.name ?? null}
              onsubmit={(asked, isSurprise) => {
                if (keepPreferences(entries)) hasPreferences = true;
                keepView(isSimple); // As above
                // An open ride or a file can start where someone else wants to meet.
                const isTheirs = asked.start.name === EXAMPLE.name || asked.start.name === IN_FILE;
                if (!own && !isTheirs) keepStart(asked.start);
                if (asked.fuel && !ride?.fuel) wantsPlaces = null; // A new range shows them again.
                void (own ? update(asked) : find({ ...asked, ...included }, isSurprise));
              }}
              onfile={open}
              onloops={() => {
                own = null;
                setEnd(null); // It can belong to an opened file.
                void focus("ride");
              }}
            />
          </div>
          {#if view === "loops" && ride && found && isOpen && selected}
            <section class="ride" aria-labelledby="loop-title">
              {#if isSurprise}
                <div class="surprise">
                  {@render backButton()}
                  {#if found.loops.length > 1}
                    <button type="button" class="control" onclick={showSurprise}>
                      Another one
                    </button>
                  {/if}
                </div>
              {:else}
                <button type="button" class="control back" onclick={() => closeLoop()}>
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M19 12H5m6-6-6 6 6 6" />
                  </svg>
                  {found.loops.length > 1 ? `All ${found.loops.length} rides` : "Back to the list"}
                </button>
              {/if}
              <div class="title">
                <h2 id="loop-title" tabindex="-1">{@render short(selected.name)}</h2>
                {@render editing(() => edit(selected!), sharing)}
              </div>
              <p class="meta-small">
                {dayName(ride.date)}, from {ride.start.name}{ride.end ? ` to ${ride.end.name}` : ""}
              </p>
              {#if !sharing}<OverPasses loop={selected} />{/if}
              <div class="facts">
                <LoopFacts loop={selected} isOneWay={ride.end !== null} />
                <LoopWeather loop={selected} />
              </div>
              <!-- Above the ride, it would push its name down. -->
              {#if isSurprise && (making.problem || found.is_partial)}
                <p role="status">
                  Some rides couldn't be loaded, so there are fewer to choose from.
                </p>
              {/if}
              {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
              {@render rideOrSharing(selected, ownOf(selected))}
            </section>
          {:else if view === "loops" && ride && isSurprise}
            <!-- Like the ride that comes, so that little changes its place. -->
            <section class="ride" aria-labelledby="loops-title">
              <div class="surprise">
                {@render backButton()}
                <!-- It can need a second row. -->
                <button type="button" class="control later" disabled aria-hidden="true">
                  Another one
                </button>
              </div>
              <div class="title">
                <h2 id="loops-title" tabindex="-1">
                  <span class="hidden">Looking for your ride…</span>
                  <i class="placeholder pulse" aria-hidden="true"></i>
                </h2>
                {@render editing(() => {}, true)}
              </div>
              <p class="meta-small">
                {dayName(ride.date)}, from {ride.start.name}
              </p>
              {@render comingRide("This takes a few seconds.")}
            </section>
          {:else if view === "loops" && ride && found}
            {@render summary()}
            {#if noSurprise}<p role="status">{noSurprise}</p>{/if}
            <LoopList
              {found}
              {busy}
              {making}
              isOneWay={ride.end !== null}
              chosen={ride.passes?.length ?? 0}
              day={ride.date}
              start={ride.start.position}
              hasMaps={!isSide.current}
              includesUnknown={!!ride.includeUnknown}
              onunknown={(isIn) =>
                void find(
                  { ...ride!, includeUnknown: isIn },
                  false,
                  isIn ? "show-unknown" : "leave-unknown",
                )}
              {closed}
              onday={searchOn}
              includesClosed={!!ride.includeClosed}
              onclosed={(isIn) =>
                void find(
                  { ...ride!, includeClosed: isIn },
                  false,
                  isIn ? "plan-closed" : "leave-closed",
                )}
              isFull={all.length > MOST_SHOWN}
              onfurther={() => {
                noSurprise = "";
                return makeMore(ride!, true);
              }}
              {selected}
              onopen={openLoop}
              bind:pointed
            >
              {#snippet days()}
                <DayBar
                  {...week}
                  chosen={ride!.date}
                  isWaiting={making.isBusy}
                  isBusy={busy}
                  loading={busy ? loadingDay : ""}
                  onday={showDay}
                  onnext={showNextDays}
                />
                {#if dayProblem}<p class="problem" role="alert">{dayProblem}</p>{/if}
              {/snippet}
            </LoopList>

            {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
          {:else if view === "own" && own && ride && found && selected}
            <section class="ride" aria-labelledby="own-title" aria-busy={busy}>
              <div class="surprise">
                <button type="button" class="control back" onclick={backToLoops}>
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M19 12H5m6-6-6 6 6 6" />
                  </svg>
                  {suggestions ? "All rides" : "Find rides"}
                </button>
                <button type="button" class="control" onclick={backToForm}>Change times</button>
              </div>
              <!-- Nothing above the waypoints may change its height, or they would move away from
                   the finger. So the name stays, and all that depends on the ride comes later. -->
              <div class="title">
                <h2 id="own-title" tabindex="-1">
                  {@render short(own.name.replace(/, changed$/, ""))}
                </h2>
                {@render editing(startEditing, showsEditor || sharing)}
              </div>
              <p class="meta-small">
                {dayName(ride.date)}, {ride.leave} to {ride.back}, from {ride.start.name}{ride.end
                  ? ` to ${ride.end.name}`
                  : ""}
                {#if isSimple && others.length}<br />Also set: {others.join(", ")}{/if}
              </p>
              {#if rated === own && !showsEditor && !sharing}
                <DayBar
                  {...week}
                  label="This ride on each day"
                  chosen={loaded && opensOn ? opensOn : ride.date}
                  isUnderway={isOnRide}
                  isWaiting={false}
                  isBusy={busy || !week.found}
                  loading={busy ? loadingDay : ""}
                  onday={showOwnDay}
                  onnext={async () => {
                    if (busy || !week.found) return;
                    const first = week.found[0]?.date;
                    await showOwnDay(first ?? week.days[0]!);
                    await focus(first ? `day-${first}` : "own-title");
                  }}
                />
              {/if}
              {#if isReopened}
                <p class="seen">
                  {#if loaded}
                    This is how the ride was on {dayAndClock(loaded)}. The weather and the roads can
                    have changed.
                  {:else}
                    Calculated again since you opened it.
                  {/if}
                </p>
              {/if}
              {#if !sharing}{#each own.notes as note (note)}<p>{note}</p>{/each}{/if}
              <div class={["facts", { busy }]}>
                <LoopFacts loop={selected} isOneWay={own.end !== null} />
                {#if !showsEditor}<LoopWeather loop={selected} />{/if}
              </div>
              {#if showsEditor && !sharing}
                <WaypointEditor
                  bind:marked={waypoint}
                  line={selected.line}
                  {own}
                  start={ride.start}
                  {problem}
                  onchange={change}
                  listen={(next) => (listener = next)}
                />
              {/if}
              <p role="status" class="hidden">{news}</p>
              {#if showsEditor}
                <div class={["facts", { busy }]}><LoopWeather loop={selected} /></div>
              {/if}
              {#if isTooLong && !sharing}
                <p>
                  This is more than you planned. It takes
                  {duration(selected.riding_seconds + selected.break_seconds)} with breaks.
                </p>
              {/if}
              {@render rideOrSharing(selected, own, problem)}
            </section>
          {:else if view === "trip" && trip && found && selected}
            <TripStop
              {trip}
              limits={entries.limits}
              bind:found
              bind:selected
              bind:here
              bind:covered={tripBar}
              onback={trip.leave}
              onlost={waitForPlace}
            />
          {:else if view === "shared"}
            <section class="ride" aria-labelledby="shared-title" aria-busy={busy}>
              <h2 id="shared-title" tabindex="-1">
                {@render short(shared?.name || "Shared ride")}
              </h2>
              {#if shared}
                <p>
                  <strong>Meet at {shared.meeting}</strong><br />
                  {dayName(shared.date)}, leaving at {shared.time}{shared.end
                    ? `. The ride ends at ${shared.end}`
                    : ""}.
                </p>
              {/if}
              {#if busy && !found}{@render comingRide("Loading the ride and its forecast…")}{/if}
              {@render lastSeen()}
              {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
              {#if shared && found && selected}
                <div class="facts">
                  <LoopFacts loop={selected} isFixed isOneWay={shared.end !== null} />
                  <LoopWeather loop={selected} />
                </div>
                <LoopDetails {found} loop={selected} {isSimple}>
                  {#if !isWide.current}{@render sharedActions(selected, shared)}{/if}
                  {#if isSide.current && !isWide.current}{@render charts(selected)}{/if}
                </LoopDetails>
              {:else if shared && problem}
                <button type="button" class="control" onclick={openLink}>Try again</button>
              {/if}
              <button type="button" class="control" onclick={leaveLink}>Plan your own ride</button>
              {#if found && selected}<Sources {found} loops={[selected]} />{/if}
              {#if shared && found && selected}
                {@render updating(ownOfShared(shared), selected, shared.date)}
              {/if}
              {#if isWide.current && shared && selected}
                {@render sharedActions(selected, shared)}
              {/if}
            </section>
          {/if}
        </div>
        <div class="about meta-small">
          <p>
            Dryline is a planning aid. Road signs and actual conditions come first. Don't use it
            while riding.
          </p>
          <p>
            <!-- In a new tab, so that a search or an open ride isn't lost. -->
            <a href="/sources" target="_blank">
              Sources and limits<span class="hidden">, opens in a new tab</span>
            </a>
            ·
            <a href="/privacy" target="_blank">
              Privacy<span class="hidden">, opens in a new tab</span>
            </a>
            · <a href="/api/source">Source code</a>
            {#await legalNotice() then url}
              {#if url}· <a href={url}>Legal notice</a>{/if}
            {/await}
          </p>
        </div>
      </div>
      {#if !isSide.current && view !== "form" && view !== "trip" && selected && !isPassport}
        <div class="dock" bind:offsetHeight={dockHeight}>
          <button id="show-map" type="button" class="control" onclick={openMap}>
            Map & weather
          </button>
          {#if isOnRide}
            {#if !sharing}{@render checkButton(own ?? ownOfShared(shared!), selected)}{/if}
          {:else if isOpen || view === "own"}{@render shareButton()}{/if}
        </div>
      {/if}
    </div>
    <div class={["view", { open: isMapOpen }]} bind:this={mapView}>
      {#if isSide.current}
        <button
          type="button"
          class="edge"
          aria-expanded={!isPanelHidden}
          aria-label={isPanelHidden ? `Show panel: ${behind}` : "Hide panel"}
          title={isPanelHidden
            ? "Drag or click to show the panel"
            : "Click to hide. Drag, or use the left and right arrow keys, to resize"}
          onpointerdown={grabEdge}
          onpointermove={pullEdge}
          onpointerup={releaseEdge}
          onpointercancel={releaseEdge}
          onkeydown={edgeKey}
          onclick={clickEdge}
        >
          <span class="knob">
            <svg viewBox="0 0 12 24" aria-hidden="true">
              <path d={isPanelHidden ? "m4 7 5 5-5 5" : "M4 5v14M8 5v14"} />
            </svg>
          </span>
        </button>
      {/if}
      {#if !isSide.current}
        <div class="top">
          <button id="close-map" type="button" class="control back" onclick={closeMap}>
            {#if tapping}Done{:else}
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
              {isOpen || view !== "loops" ? "Back to the ride" : "Back to the list"}
            {/if}
          </button>
          <div>
            {#if problem && problem !== LOST}<p role="alert">{problem}</p>{/if}
            <p role="status">
              {#if !problem || problem === LOST}
                {#if tapping}{tapping}{:else if selected}{@render short(selected.name)}{/if}
              {/if}
            </p>
          </div>
        </div>
      {/if}
      <div class="map">
        {#if isSide.current || wasMapOpen}<RideMap
            start={marked}
            end={markedEnd}
            rider={view === "trip" ? here : null}
            loops={isSurprise && view !== "trip"
              ? isOpen && selected
                ? [selected]
                : []
              : (found?.loops ?? [])}
            {selected}
            {pointed}
            {closed}
            {rain}
            {shadows}
            {hasPlaces}
            onlyFill={isSimple}
            covered={layersHeight}
            bind:share={
              () => share,
              (next) => {
                if (hasChart) share = next;
              }
            }
            waypoints={view === "own" && own ? own.waypoints : []}
            marked={markedAt}
            chosen={choosesPasses ? chosen : null}
            onchoose={choosePass}
            onpick={pick}
            onselect={problem === LOST || sharing || listener
              ? undefined
              : view === "loops"
                ? selectLoop
                : view === "trip"
                  ? (loop) => {
                      isPassport = hidesPanel = false; // Only the panel shows its warnings.
                      selected = loop;
                    }
                  : undefined}
            onmove={showsEditor && !sharing ? moveWaypoint : undefined}
          />{/if}
        <div class="layers" bind:offsetHeight={layersHeight}>
          {#if !isSimple}
            <Overlays bind:rain bind:shadows {arrival} ride={span} />
          {/if}
          {#if selected?.places.length && !isSimple}
            <button
              type="button"
              class="control"
              aria-pressed={hasPlaces}
              onclick={() => (wantsPlaces = !hasPlaces)}
            >
              <span class="long">Fuel and rest</span> stops ({selected.places.length})
            </button>
          {/if}
        </div>
      </div>
      <!-- On a phone also before the map is opened, because a kept ride needs its heights. -->
      {#if selected && (isWide.current || (!isSide.current && hasChart))}
        {@render charts(selected)}
      {:else if !selected && isWide.current && (busy || making.isBusy)}
        <!-- Otherwise the map would shrink when the first ride arrives. -->
        <div
          class="charts"
          style:height={dock !== "compact" && chartHeight ? `${chartHeight}px` : null}
        >
          <div class="kept"></div>
        </div>
      {/if}
    </div>
  </main>
</div>

<style>
  .panel {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-content: start;
    gap: var(--space-6);
    padding: var(--space-6) var(--gutter) 0;
  }

  /* Space at the end. As padding, it would keep the button of the form away from the edge. */
  .panel::after {
    content: "";
  }

  .scroll {
    position: relative; /* For hidden texts, which would make the page longer. */
    overflow-x: clip; /* While a screen comes from the right */
  }

  .summary {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .summary p {
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .settings {
    display: flex;
    flex: 1 1 10.75rem; /* Below the wordmark with large text. */
    flex-wrap: wrap;
    gap: var(--space-2);
    justify-content: flex-end;
    min-width: 0;
  }

  #passport {
    display: flex;
    gap: var(--space-2);
    padding: 0 var(--space-2); /* All fits beside the wordmark on a phone. */
    align-items: center;
  }

  #passport svg {
    width: 1.5rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
    stroke-linejoin: round;
  }

  .ride {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-4);
  }

  .ride h2 {
    font: var(--text-title);
    overflow-wrap: anywhere;
    outline: none;
  }

  .ride > p {
    font: var(--text-meta);
  }

  .facts {
    display: grid;
    gap: var(--space-2);
    transition: opacity 160ms ease;
  }

  h2 > .placeholder {
    width: 80%;
    height: 1lh;
  }

  .coming {
    display: grid;
    gap: var(--space-3);
  }

  .coming i {
    height: 2.5rem;
  }

  .coming i:last-child {
    height: 75dvh; /* So that what is below the ride doesn't come into sight before. */
    border-radius: var(--radius);
  }

  .ride > button {
    justify-self: start;
  }

  .ride > .way {
    justify-self: stretch;
  }

  .title {
    display: flex;
    gap: var(--space-3);
    align-items: start;
  }

  /* Its first line is in the middle of the button. */
  .title h2:not(:only-child) {
    padding-top: calc((var(--control-height) - 1lh) / 2);
  }

  .title h2 {
    flex: 1;
    min-width: 0;
  }

  /* As high as the longer text, so that nothing moves once the ride is calculated again. */
  .seen {
    min-height: 3lh;
  }

  /* The one before is gone at once, and everything can be used while the new one moves. */
  .panel,
  .view {
    transition:
      opacity 180ms var(--ease-out),
      translate 180ms var(--ease-out);
  }

  :global(:is(.from-left, .from-right)) {
    opacity: 0;
    transition: none !important;
  }

  @media (prefers-reduced-motion: no-preference) {
    :global(.from-left) {
      translate: -12px;
    }

    :global(.from-right) {
      translate: 12px;
    }
  }

  /* In sight wherever the rider is on the page. */
  .own .problem {
    position: var(--go-position);
    z-index: 1;
    bottom: var(--covered);
    background: var(--canvas);
  }

  .busy {
    opacity: 0.5;
  }

  .actions {
    display: grid;
    gap: var(--space-3);
  }

  .more {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }

  /* As wide as there is room, and never cut. */
  .more > :global(button) {
    min-width: var(--control-height);
    flex: 1 0 auto;
  }

  .surprise {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }

  .later {
    visibility: hidden;
  }

  .back {
    display: flex;
    gap: var(--space-2);
    align-items: center;
  }

  /* For gloves. Only the knob can be seen. */
  .edge {
    position: absolute;
    z-index: 3;
    top: 50%;
    left: 0;
    display: flex;
    align-items: center;
    width: var(--control-height);
    height: 6rem;
    padding: 0;
    border: 0;
    outline: none;
    background: none;
    translate: 0 -50%;
    touch-action: none;
    cursor: col-resize;
  }

  /* All of the edge can be dragged. */
  .edge::before {
    position: absolute;
    top: -100vh;
    bottom: -100vh;
    left: 0;
    width: 0.5rem;
    content: "";
  }

  .edge:active::before {
    border-left: 3px solid var(--ink);
  }

  @media (hover: hover) and (pointer: fine) {
    .edge:hover::before {
      border-left: 3px solid var(--ink);
    }
  }

  .knob {
    display: grid;
    place-items: center;
    width: 1.5rem;
    height: 4rem;
    border: 1px solid var(--border);
    border-left: 0;
    border-radius: 0 var(--radius) var(--radius) 0;
    background: var(--canvas);
    color: var(--ink);
  }

  .edge:focus-visible .knob {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }

  .knob svg {
    width: 0.75rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  .back svg {
    width: 1.25rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  .panel .charts {
    margin-inline: calc(-1 * var(--gutter));
    border-bottom: 1px solid var(--hairline);
  }

  .map {
    position: relative;
    flex: 1 0 max(35%, 11rem);
  }

  .layers {
    position: absolute;
    top: 0.625rem; /* In line with the buttons for the zoom. */
    right: calc(var(--control-height) + var(--space-6));
    left: 0.625rem;
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    pointer-events: none; /* The map between them stays usable. */
  }

  .layers > :global(*) {
    pointer-events: auto;
  }

  .layers :global(.control::first-letter) {
    text-transform: uppercase;
  }

  /* All switches fit into one row. Out of sight only, so that their names stay the same. */
  @media (max-width: 40rem) {
    .layers :global(.long) {
      position: absolute;
      overflow: hidden;
      width: 1px;
      height: 1px;
      clip-path: inset(50%);
    }
  }

  .charts {
    container: charts / inline-size;
    flex: none;
    border-top: 1px solid var(--hairline);
  }

  .kept {
    height: var(--chart-compact);
  }

  /* As high as the compact chart gets with rain and every sign explained, for each width. */
  .charts > :global(*) {
    --chart-compact: 22.75rem;
  }

  @container charts (width >= 37rem) {
    .charts > :global(*) {
      --chart-compact: 20.125rem;
    }
  }

  @container charts (width >= 53rem) {
    .charts > :global(*) {
      --chart-compact: 16.5rem;
    }
  }

  @container charts (width >= 64rem) {
    .charts > :global(*) {
      --chart-compact: 15.5rem;
    }
  }

  .about {
    padding: var(--space-3) var(--gutter) var(--space-2);
    border-top: 1px solid var(--hairline);
    color: var(--ink-muted);
  }

  /* Phones, and windows that are very small or zoomed in a lot: the page scrolls as a whole, and
     the map covers it while it is open. */
  .app {
    --go-position: sticky;
  }

  .view {
    position: fixed;
    z-index: 2;
    inset: 0;
    display: flex;
    flex-direction: column;
    overflow: auto; /* If it is very small */
    visibility: hidden;
    background: var(--canvas);
  }

  .view.open {
    visibility: visible;
  }

  :global(html:has(.view.open)) {
    overflow: hidden;
  }

  :global(html) {
    scroll-padding-block: var(--space-4) 9rem; /* For the buttons that stay in sight. */
  }

  .top {
    display: flex;
    flex: none;
    gap: var(--space-3);
    align-items: center;
    min-height: 4.5rem;
    padding: var(--space-2) var(--gutter);
    border-bottom: 1px solid var(--hairline);
  }

  .top div {
    flex: 1;
    min-width: 0;
    font: var(--text-meta-small);
    overflow-wrap: anywhere;
  }

  .top [role="alert"] {
    font-weight: 600;
  }

  .dock {
    position: var(--go-position);
    z-index: 1;
    bottom: 0;
    display: flex;
    flex-wrap: wrap; /* With large text */
    gap: var(--space-3);
    padding: var(--space-2) var(--gutter);
    border-top: 1px solid var(--hairline);
    background: var(--canvas);
  }

  .dock button {
    flex: 1;
  }

  /* Each on one line, also at 360 px */
  .dock:has(.onward) button {
    flex: 1 1 auto;
    padding-inline: var(--space-2);
  }

  .view .charts {
    flex: 0 1 auto;
    max-height: 65%;
    overflow: auto;
  }

  /* The buttons would cover everything else. */
  @media (height < 20rem) {
    .app {
      --go-position: static;
    }

    :global(html) {
      scroll-padding-block: var(--space-4);
    }
  }

  @media (width < 60rem) and (height > 30rem) {
    .panel {
      padding-top: var(--space-4);
    }
  }

  /* Desktop, and phones held sideways. */
  @media (width >= 60rem) and (height >= 18rem), (width >= 40rem) and (18rem <= height <= 30rem) {
    .app {
      --go-position: sticky;

      display: grid;
      grid-template: auto minmax(0, 1fr) / var(--panel, minmax(20rem, 26rem)) minmax(0, 1fr);
      height: 100dvh;
    }

    header {
      z-index: 1; /* `main` lies over it, to reach both columns. */
      grid-area: 1 / 1;
    }

    main {
      display: grid;
      grid-area: 1 / 1 / -1 / -1;
      grid-template: subgrid / subgrid;
    }

    .side {
      grid-area: 2 / 1;
      min-height: 0;
    }

    .scroll {
      height: 100%;
      overflow: auto;
      scroll-padding-block: var(--space-4) calc(var(--covered) + var(--space-4));
    }

    .view {
      position: relative;
      z-index: auto;
      inset: auto;
      overflow: clip;
      grid-area: 1 / 2 / -1 / 2;
      min-width: 0;
      visibility: visible;
      min-height: 0;
      border-left: 1px solid var(--hairline);
    }

    /* The panel keeps its size below the map, so that it is still where the rider left it. */
    .wide :is(header, .side) {
      visibility: hidden;
    }

    .wide .view {
      z-index: 2;
      grid-column: 1 / -1;
      border-left: 0;
    }
  }

  /* With enough height, the notice stays in sight. */
  @media (width >= 60rem) and (height > 30rem) {
    .scroll {
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }

    .panel {
      position: relative;
      flex: 1;
      min-height: 0;
      overflow: auto;
      scroll-padding-block: var(--space-4) calc(var(--covered) + var(--space-4));
    }

    .about {
      flex: none;
    }

    /* Always in sight, below everything about the ride. */
    .ride .actions {
      position: sticky;
      z-index: 1;
      bottom: 0;
      gap: var(--space-2);
      margin-inline: calc(-1 * var(--gutter));
      padding: var(--space-3) var(--gutter);
      border-top: 1px solid var(--hairline);
      background: var(--canvas);
    }

    /* One row, also in the narrowest panel and with a wide font. They grow to fill it. */
    .more > :global(button) {
      padding-inline: var(--space-1);
    }

    .more > :global(.primary) {
      flex-grow: 2;
    }

    .panel {
      gap: var(--space-4);
      padding-top: var(--space-3);
      --form-gap: 0.625rem; /* The whole form fits into 800 px. */
      --label-gap: 0.25rem;
    }

    /* The buttons at its end are already at the edge. */
    .panel.form::after,
    .panel:has(.actions)::after {
      content: none;
    }
  }
</style>
