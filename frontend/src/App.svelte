<script lang="ts">
  import { onMount, tick } from "svelte";
  import { MediaQuery } from "svelte/reactivity";
  import {
    findLoops,
    legalNotice,
    type Loop,
    makeLoops,
    message,
    type Position,
    type RadarImage,
    type Ride,
    rideOver,
    type Start,
    type Suggestions,
    together,
    type Waypoint,
  } from "./api";
  import Export from "./Export.svelte";
  import { dayName, duration, minutesLater, nextSaturday, swissDate } from "./format";
  import GoogleMaps from "./GoogleMaps.svelte";
  import { readGpx } from "./gpx";
  import { fromLink, isRideLink, type Shared } from "./link";
  import LoopDetails from "./LoopDetails.svelte";
  import LoopFacts from "./LoopFacts.svelte";
  import LoopList, { type Making } from "./LoopList.svelte";
  import { dropMaps, keepMap } from "./offline";
  import { calculate, fromFile, type Own } from "./own";
  import RideChart, { type Dock } from "./RideChart.svelte";
  import RideForm from "./RideForm.svelte";
  import Radar from "./Radar.svelte";
  import RideMap from "./RideMap.svelte";
  import {
    addHeights,
    drop,
    dropEverything,
    fuelOf,
    isKept,
    keep,
    keepPreferences,
    loadPreferences,
    loadRides,
    rideId,
    type Saved,
  } from "./saved";
  import SavedRides from "./SavedRides.svelte";
  import Share from "./Share.svelte";
  import SheetBar, { type Size } from "./SheetBar.svelte";
  import Tag from "./Tag.svelte";
  import Sources from "./Sources.svelte";
  import type { Height } from "./swisstopo";
  import ThemeSelect from "./ThemeSelect.svelte";
  import { ahead, isTrouble, rest, whereAmI } from "./trip";
  import WaypointEditor from "./WaypointEditor.svelte";
  import { aged, clock, dayAndClock } from "./weather";

  let view = $state<"form" | "loops" | "own" | "shared">("form");
  let start = $state<Start | null>(null);
  let end = $state<Start | null>(null);
  let isOneWay = $state(false);
  let aim = $state<"start" | "end">("start");
  let date = $state(nextSaturday(new Date()));
  let entries = $state(loadPreferences());
  /** The rides on this device. */
  let rides = $state.raw(loadRides());
  let hasPreferences = $state(isKept());
  /** When the ride on the screen was loaded, if it comes from this device. */
  let loaded = $state<string | null>(null);
  let radar = $state.raw<RadarImage | null>(null);
  /** What the rider chose. Otherwise they only show if the range of the bike is known (FR8). */
  let wantsPlaces = $state<boolean | null>(null);
  /** Only on phones, where the panel is below the map. */
  let sheet = $state<Size>("half");
  /** Only on a computer, where the chart is below the map. */
  let dock = $state<Dock>("compact");
  // There is room for the heights and the weather below the map.
  const isWide = new MediaQuery("(width >= 60rem) and (height > 30rem)");
  /** The height of the button of the form, which stays at the end of the panel. */
  let covered = $state(0);
  let told = $state("");
  let ride = $state.raw<Ride | null>(null);
  let found = $state.raw<Suggestions | null>(null);
  let selected = $state.raw<Loop | null>(null);
  /** The place on the ride that the rider looks at, on the chart or on the map. */
  let share = $state<number | null>(null);
  /** Whether the list of loops shows only the selected one, with everything about it. */
  let isOpen = $state(false);
  /** The list to go back to from the rider's own ride. */
  let suggestions = $state.raw<Suggestions | null>(null);
  let own = $state.raw<Own | null>(null);
  let shared = $state.raw<Shared | null>(null);
  /** Goes back to the whole ride, while the rest of it is shown. */
  let leaveTrip = $state.raw<(() => void) | null>(null);
  /** The rest of the rider's own plan, which knows what is private. */
  let restOfPlan = $state.raw<Own | null>(null);
  let locating = $state(false);
  let sharing = $state(false);
  let busy = $state(false);
  let problem = $state("");
  let listener = $state.raw<((place: Start) => void) | null>(null);
  let run = 0;

  /** Otherwise the map is too small for a ride. */
  function makeRoom() {
    if (sheet === "full") sheet = "half";
  }

  // On a phone, the list has no chart that could say something about the place.
  const hasChart = $derived(isWide.current || view !== "loops" || isOpen);
  const line = $derived(selected?.line);
  $effect(() => {
    void [line, hasChart];
    share = null; // It was on another ride, or nothing would explain it any more.
  });

  function setEnd(place: Start | null) {
    end = place;
    isOneWay = place !== null;
    if (!place) aim = "start"; // The other field is gone.
  }
  /** What became of the loops that Dryline makes for this ride. */
  let making = $state.raw<Making>({ isBusy: false, count: 0, problem: "" });
  let search = new AbortController();

  /** Shows the newest request only. Gives back whether it worked. */
  async function show(request: () => Promise<Suggestions>, next: () => void): Promise<boolean> {
    const current = ++run;
    busy = true;
    problem = "";
    try {
      const answer = aged(await request(), Date.now());
      if (current !== run) return true;
      loaded = null;
      told = "";
      found = answer;
      selected = answer.loops[0] ?? null;
      sharing = false;
      isOpen = false;
      makeRoom();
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
    document.getElementById(id)?.focus();
  }

  /** Keeps the ride on the screen on this device, also its forecast and warnings. */
  function keepRide(plan: Saved["plan"], loop: Loop, isFavourite: boolean): boolean {
    const hash = plan ? null : location.hash;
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
    let result = "Saved. You can open it without a network, with the map along it.";
    try {
      await keepMap(loop.line);
    } catch {
      result = "Saved, but the map along it isn't available without a network.";
    }
    if (current === run && selected?.id === loop.id) told = result;
  }

  const isSaved = (id: string) => rides.some((one) => one.id === id && one.isFavourite);

  /** Shows it at once as it was, and loads the current forecast if the day isn't over. */
  async function openSaved(saved: Saved, day?: string) {
    if (!saved.plan) {
      if (location.hash === saved.hash) return openLink();
      location.hash = saved.hash!;
      return;
    }
    const { own: plan, ride: asked } = saved.plan;
    leaveTrip = null;
    run++;
    stopSearch();
    own = plan;
    start = asked.start;
    setEnd(plan.end);
    ride = asked;
    date = day ?? asked.date;
    const { leave, back, roads } = asked;
    const { limits, bike } = entries; // They belong to the rider, not to the ride.
    const breaks = asked.breakMinutes === null ? "auto" : String(asked.breakMinutes);
    entries = { leave, back, riding: asked.maxRidingMinutes, breaks, roads, limits, bike };
    suggestions = null;
    problem = "";
    showSaved(saved);
    view = "own";
    await focus("own-title");
    if (date < swissDate()) return;
    const next = { ...asked, date, limits, fuel: fuelOf(bike) };
    const worked = await show(
      () => calculate(plan, next),
      () => (ride = next),
    );
    if (worked && ride === next && selected) void keepOpened({ own: plan, ride: next }, selected);
  }

  function showSaved(saved: Saved) {
    found = aged(saved.found, Date.now());
    selected = found.loops[0]!;
    loaded = saved.loaded;
    makeRoom();
    sharing = false;
    told = "";
  }

  function forget(saved: Saved) {
    rides = drop(rides, saved.id);
    void dropMaps(linesOf(rides));
    void focus(rides.length ? "saved-title" : "ride");
  }

  const linesOf = (all: Saved[]) => all.map((one) => one.found.loops[0]!.line);

  function forgetEverything() {
    dropEverything();
    rides = [];
    hasPreferences = false;
    entries = loadPreferences();
    window.applyTheme();
    void dropMaps([]);
    void focus("ride");
  }

  /** The rest of a ride from where the rider is, and other ways if it needs them (FR20). */
  async function updateHere(plan: Own, loop: Loop) {
    const current = run;
    locating = true;
    problem = "";
    try {
      const here = await whereAmI();
      if (current === run) void takeRest(plan, loop, here);
    } catch {
      if (current !== run) return;
      problem = "Your location isn't available. Tap the map where you are.";
      listener = ({ position }) => {
        listener = null;
        void takeRest(plan, loop, position);
      };
    } finally {
      locating = false;
    }
  }

  async function takeRest(plan: Own, loop: Loop, here: Position) {
    const whole = { view, isOpen, own, ride, found, selected, suggestions, loaded, making };
    const now = Date.now();
    const start = { name: "Where you are", position: here };
    const left: Own = {
      ...plan,
      name: `${plan.name}, from where you are`,
      waypoints: ahead(loop, plan.waypoints, here, now),
      end: plan.end ?? ride?.start ?? { name: shared!.meeting, position: shared!.stops[0]! },
      // Where the ride began can be the rider's home (FR35).
      privatePlaces: [...plan.privatePlaces, ...(ride ? [ride.start.position] : [])].slice(0, 10),
    };
    const leave = clock(new Date(now).toISOString());
    const { limits } = entries;
    const roads = ride?.roads ?? shared!.roads;
    const breakMinutes = (ride ?? shared)?.breakMinutes === 0 ? 0 : null; // Those before are over.
    let asked: Ride;
    const worked = await show(
      async () => {
        const plain = { start, end: left.end, date: swissDate(now), leave, roads, limits };
        // Nobody knows what is left in the tank now.
        asked = { ...plain, back: "23:59", maxRidingMinutes: 0, breakMinutes, fuel: null };
        const answer = await calculate(left, asked, true);
        const { riding_seconds: riding, break_seconds: breaks } = answer.loops[0]!;
        // Some time to wait for better weather, also if the rider is late.
        const least = minutes(leave) + (riding + breaks) / 60 + 30;
        const back = Math.min(Math.max(minutes(ride?.back ?? "00:00"), least), 24 * 60 - 1);
        asked.back = minutesLater("00:00", Math.ceil(back));
        asked.maxRidingMinutes = Math.max(30, Math.ceil(riding / 60) + 10);
        const hasTime = isTrouble(answer.loops[0]!) && back >= least;
        return rest(answer, hasTime ? await calculate(left, asked) : null);
      },
      () => {
        listener = null;
        own = null;
        ride = asked;
        suggestions = found;
        restOfPlan = left;
        view = "loops";
        search.abort(); // It is for the whole ride.
        leaveTrip = () => {
          run++;
          search.abort();
          busy = false;
          problem = "";
          sharing = false;
          leaveTrip = null;
          ({ view, isOpen, own, ride, found, selected, suggestions, loaded, making } = whole);
          if (making.isBusy) void makeMore(ride!); // It was stopped by the update.
          age();
          void focus(
            view === "loops" && !isOpen
              ? "loops-title"
              : `${view === "loops" ? "loop" : view}-title`,
          );
        };
        making = { isBusy: false, count: 0, problem: "" };
        if (isTrouble(found!.loops.at(-1)!)) void makeMore(asked);
      },
    );
    if (worked) await focus("loops-title");
  }

  async function find(asked: Ride) {
    const from = view;
    const worked = await show(
      () => findLoops(asked),
      () => {
        ride = asked;
        suggestions = found;
        view = "loops";
        void makeMore(asked);
      },
    );
    // The button lost the focus while it was disabled.
    await focus(worked ? "loops-title" : from === "form" ? "find" : "show-unknown");
  }

  function stopSearch() {
    search.abort();
    making = { isBusy: false, count: 0, problem: "" };
  }

  /** Adds them to the list once they are ready, also while the rider looks at something else. */
  async function makeMore(asked: Ride) {
    search.abort(); // Otherwise the server would still calculate the loops before.
    const current = (search = new AbortController());
    making = { isBusy: true, count: 0, problem: "" };
    try {
      const made = await makeLoops(asked, current.signal);
      if (current.signal.aborted) return;
      making = { isBusy: false, count: made.loops.length, problem: "" };
      if (!suggestions) return;
      const now = Date.now();
      // Those made before, without unknown passes, are replaced.
      const before = suggestions.loops.filter((loop) => !loop.isGenerated);
      // The direct way can be what is left of the ride anyway.
      const isNew = (loop: Loop) =>
        loop.id !== "direct" || !before.some((one) => Math.abs(one.metres - loop.metres) < 200);
      const added = leaveTrip ? { ...made, loops: made.loops.filter(isNew) } : made;
      suggestions = together(aged({ ...suggestions, loops: before }, now), aged(added, now), asked);
      if (view !== "loops") return;
      found = suggestions;
      const same = found.loops.find((loop) => loop.id === selected?.id);
      selected = same ?? found.loops[0] ?? null;
      if (!same && isOpen) void closeLoop("loops-title"); // Not another one in its place.
    } catch (error) {
      if (!current.signal.aborted) making = { isBusy: false, count: 0, problem: message(error) };
    }
  }
  let opened = 0;

  function openLoop(loop: Loop) {
    selected = loop;
    opened = run;
    told = "";
    problem = "";
    isOpen = true;
    void focus("loop-title");
  }

  /** Chosen on the map, from the list or while another one is open. */
  async function selectLoop(loop: Loop) {
    if (isOpen) {
      void closeLoop();
      return openLoop(loop);
    }
    selected = loop;
    await tick();
    document.getElementById(`open-${loop.id}`)?.scrollIntoView({ block: "nearest" });
  }

  async function closeLoop(next = selected ? `open-${selected.id}` : "loops-title") {
    if (locating || run !== opened) {
      run++; // An update from here belongs to this ride. A search from the list goes on.
      busy = locating = false;
    }
    isOpen = false;
    sharing = false;
    problem = "";
    listener = null;
    await focus(next);
  }

  async function update(asked: Ride) {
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
    await focus(worked ? "own-title" : "find");
  }

  async function open(file: File, asked: Omit<Ride, "start" | "end">) {
    let opened: Awaited<ReturnType<typeof fromFile>>;
    const worked = await show(
      async () => {
        opened = await fromFile(await readGpx(file), start, asked.roads);
        return calculate(opened.own, { ...asked, start: opened.start, end: opened.own.end });
      },
      () => {
        own = opened.own;
        start = opened.start;
        setEnd(opened.own.end);
        ride = { ...asked, start, end };
        suggestions = null;
        stopSearch();
        view = "own";
      },
    );
    if (worked && view === "own" && own && ride && selected)
      void keepOpened({ own, ride }, selected);
    await focus(worked ? "own-title" : "file");
  }

  function edit(loop: Loop) {
    run++; // A late answer must not close the editor.
    told = "";
    busy = false;
    own = ownOf(loop);
    found = { ...found!, loops: [loop], closed: [], unknown: [] };
    sharing = false;
    problem = "";
    view = "own";
    void focus("own-title");
  }

  const ownOf = (loop: Loop): Own =>
    leaveTrip && loop.id.startsWith("rest")
      ? { ...restOfPlan!, name: loop.name }
      : madeOf(loop, leaveTrip ? restOfPlan!.privatePlaces : []);

  const madeOf = (loop: Loop, privatePlaces: Position[]): Own => ({
    name: loop.name,
    publicName: loop.name,
    waypoints: loop.waypoints.map(({ name, lon, lat }) => ({
      name,
      position: [lon, lat],
      isPublic: !loop.isGenerated,
    })),
    end: ride?.end ?? null,
    privatePlaces,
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

  /** Shows the new order at once, and goes back to the last one that works if this one doesn't. */
  let working: Own | null = null;
  async function change(waypoints: Waypoint[]) {
    if (!busy) working = own;
    const before = own!;
    const isLoop = before.name === before.publicName; // Not from a file
    const name =
      isLoop && !before.name.endsWith(", changed") ? `${before.name}, changed` : before.name;
    own = { ...before, name, publicName: isLoop ? name : before.publicName, waypoints, notes: [] };
    const next = own;
    if (
      !(await show(
        () => calculate(next, ride!),
        () => (working = next),
      ))
    )
      own = working;
  }

  function moveWaypoint(i: number, position: Position) {
    void change(own!.waypoints.with(i, { name: "", position, isPublic: false }));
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
    leaveTrip = null;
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
    void focus("ride");
  }

  async function openLink() {
    if (!isRideLink(location.hash)) return;
    leaveTrip = null;
    stopSearch();
    shared = null;
    ride = null; // The shared one has its own times and roads.
    found = null;
    selected = null;
    own = null;
    view = "shared";
    await show(
      () => {
        const read = (shared = fromLink(location.hash));
        const { date, time, breakMinutes, stops, name, roads } = read;
        const fuel = fuelOf(entries.bike);
        return rideOver(stops, { date, leave: time, breakMinutes, roads, fuel }, name);
      },
      () => {},
    );
    if (view !== "shared") return;
    if (found && selected) void keepOpened(null, selected);
    else {
      const saved = rides.find((one) => one.hash === location.hash);
      if (saved && shared) showSaved(saved); // Without a network
    }
    await focus("shared-title");
  }

  function leaveLink() {
    history.replaceState(null, "", location.pathname);
    shared = null;
    backToForm();
  }

  onMount(openLink);

  /** A forecast can get old while the page stays open. */
  function age() {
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

  /** Gives back whether the place was needed for something. */
  function pick(position: Position): boolean {
    const place = { name: "Position on the map", position };
    if (view !== "form") {
      const needed = listener; // It can be gone after the call.
      needed?.(place); // While loops are shown, a tap would throw them away by accident.
      return needed !== null;
    }
    if (!busy) {
      if (aim === "end") end = place;
      else start = place;
    }
    return true;
  }

  // The smallest sheet has no room for what is wrong.
  $effect(() => {
    if (problem && sheet === "low") sheet = "half";
  });

  const hasPlaces = $derived(wantsPlaces ?? !!selected?.fuel);

  const marked = $derived.by((): Start | null => {
    if (view === "shared") return shared && { name: shared.meeting, position: shared.stops[0]! };
    return view === "form" ? start : (ride?.start ?? null);
  });

  const markedEnd = $derived(
    view === "form" ? end : view === "shared" ? null : (ride?.end ?? null),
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

<svelte:document onvisibilitychange={age} />
<svelte:window onhashchange={openLink} />

{#snippet charts(loop: Loop)}
  <div class="charts">
    {#if isWide.current}
      <RideChart {loop} bind:share bind:dock onheights={keepHeights} />
    {:else}
      <RideChart {loop} bind:share onheights={keepHeights} />
    {/if}
  </div>
{/snippet}

<div class="app" style:--covered="{covered}px">
  <header>
    <a class="wordmark" href="/" aria-label="Dryline">DRYLINE<span>.</span></a>
    <ThemeSelect />
  </header>

  {#snippet summary()}
    {#if ride}
      <div class="summary">
        <p class="meta-small">
          <strong>{ride.start.name}{ride.end ? ` to ${ride.end.name}` : ""}</strong><br />
          {dayName(ride.date)}, {ride.leave} to {ride.back}
        </p>
        {#if leaveTrip}
          <button type="button" class="control" onclick={leaveTrip}>Whole ride</button>
        {:else}
          <button type="button" class="control" onclick={backToForm}>Change</button>
        {/if}
      </div>
    {/if}
  {/snippet}

  {#snippet saving(plan: Saved["plan"], loop: Loop)}
    <button
      type="button"
      class="control"
      aria-label={isSaved(plan ? rideId(plan.own, plan.ride) : location.hash)
        ? "Saved"
        : "Save on this device"}
      disabled={busy ||
        loaded !== null ||
        isSaved(plan ? rideId(plan.own, plan.ride) : location.hash)}
      onclick={() => saveRide(plan, loop)}
    >
      {isSaved(plan ? rideId(plan.own, plan.ride) : location.hash) ? "Saved" : "Save"}
    </button>
  {/snippet}

  {#snippet updating(plan: Own, loop: Loop, day: string)}
    {#if !leaveTrip && day === swissDate()}
      <button
        type="button"
        class="quiet"
        disabled={busy || locating}
        onclick={() => updateHere(plan, loop)}
      >
        {locating ? "Finding out where you are…" : "On the way? Update from here"}
      </button>
    {/if}
  {/snippet}

  {#snippet lastSeen()}
    {#if loaded && !busy}
      <p>
        This is how the ride was on {dayAndClock(loaded)}. The weather and the roads can have
        changed.
      </p>
    {/if}
  {/snippet}

  {#snippet rideActions(loop: Loop, planned: Own, canEdit: boolean)}
    {#if ride}
      <div class="actions">
        {#if !sharing}
          <button
            id="share"
            type="button"
            class="primary"
            disabled={busy}
            onclick={() => (sharing = true)}
          >
            Share
          </button>
        {/if}
        <div class="more">
          <Export
            {loop}
            date={ride.date}
            way={`From ${ride.start.name} ${planned.end ? `to ${planned.end.name}` : "and back"}`}
            isFromLoop={planned.waypoints.some((stop) => stop.isPublic)}
          />
          {@render saving({ own: planned, ride }, loop)}
          {#if canEdit && !sharing}
            <button
              type="button"
              class="control"
              aria-label="Change waypoints"
              onclick={() => edit(loop)}
            >
              Waypoints
            </button>
          {/if}
        </div>
        <div class="links">
          {#if !sharing}<GoogleMaps {loop} roads={ride.roads} look="quiet" />{/if}
          {@render updating(planned, loop, ride.date)}
        </div>
      </div>
      <p role="status" class={{ hidden: !told }}>{told}</p>
      {#if sharing}
        <Share
          {loop}
          own={planned}
          {ride}
          listen={(next) => (listener = next)}
          onclose={() => {
            sharing = false;
            void focus("share");
          }}
        />
      {/if}
      {#if !isWide.current}{@render charts(loop)}{/if}
    {/if}
  {/snippet}

  <main>
    <h1 class="hidden">Find a motorcycle ride that fits your day</h1>
    <div class={["side", sheet]}>
      <SheetBar bind:size={sheet} />
      <div class="scroll">
        <div class="panel">
          <!-- Hidden instead of removed, so your entries stay. -->
          <div hidden={view !== "form" || !(rides.length || hasPreferences)}>
            {#if rides.length || hasPreferences}
              <SavedRides
                {rides}
                limits={entries.limits}
                onopen={openSaved}
                ondelete={forget}
                ondeleteall={forgetEverything}
              />
            {/if}
          </div>
          <div hidden={view !== "form"}>
            <RideForm
              bind:start
              bind:end
              bind:isOneWay
              bind:aim
              bind:date
              bind:entries
              bind:problem
              bind:covered
              {busy}
              own={own?.name ?? null}
              onsubmit={(asked) => {
                if (keepPreferences(entries)) hasPreferences = true;
                if (asked.fuel && !ride?.fuel) wantsPlaces = null; // A new range shows them again.
                void (own ? update(asked) : find(asked));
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
              <button type="button" class="control back" onclick={() => closeLoop()}>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
                {found.loops.length > 1
                  ? `All ${found.loops.length} ${ride.end ? "rides" : "loops"}`
                  : "Back to the list"}
              </button>
              <h2 id="loop-title" tabindex="-1">{selected.name}</h2>
              <p class="meta-small">
                {dayName(ride.date)}, from {ride.start.name}{ride.end ? ` to ${ride.end.name}` : ""}
              </p>
              <Tag loop={selected} />
              <div class="facts">
                <LoopFacts
                  loop={selected}
                  isOneWay={ride.end !== null}
                  isFixed={selected.id === "rest"}
                />
              </div>
              {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
              <LoopDetails loop={selected}>
                {@render rideActions(selected, ownOf(selected), true)}
              </LoopDetails>
              <Sources {found} />
            </section>
          {:else if view === "loops" && ride && found}
            {@render summary()}
            <LoopList
              {found}
              {busy}
              {making}
              isOneWay={ride.end !== null}
              isRest={leaveTrip !== null}
              onunknown={() => {
                const next = { ...ride!, includeUnknown: true };
                if (leaveTrip) void makeMore((ride = next));
                else void find(next);
              }}
              {selected}
              onopen={openLoop}
            />

            {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
          {:else if view === "own" && own && ride && found && selected}
            {@render summary()}
            <section class="ride" aria-labelledby="own-title" aria-busy={busy}>
              <h2 id="own-title" tabindex="-1">{own.name}</h2>
              {@render lastSeen()}
              {#each own.notes as note (note)}<p>{note}</p>{/each}
              {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
              <div class={["facts", { busy }]}>
                <LoopFacts loop={selected} isOneWay={own.end !== null} />
              </div>
              {#if isTooLong}
                <p>
                  This is more than you planned. It takes
                  {duration(selected.riding_seconds + selected.break_seconds)} with breaks.
                </p>
              {/if}
              <LoopDetails loop={selected}>
                {@render rideActions(selected, own, false)}
              </LoopDetails>
              {#if !sharing}
                <WaypointEditor
                  {own}
                  start={ride.start}
                  {problem}
                  onchange={change}
                  listen={(next) => (listener = next)}
                />
              {/if}
              <button type="button" class="control" onclick={backToLoops}>
                {suggestions ? `Back to the ${ride.end ? "rides" : "loops"}` : "Find loops instead"}
              </button>
              <Sources {found} />
            </section>
          {:else if view === "shared"}
            <section class="ride" aria-labelledby="shared-title" aria-busy={busy}>
              <h2 id="shared-title" tabindex="-1">{shared?.name || "Shared ride"}</h2>
              {#if shared}
                <p>
                  <strong>Meet at {shared.meeting}</strong><br />
                  {dayName(shared.date)}, leaving at {shared.time}{shared.end
                    ? `. The ride ends at ${shared.end}`
                    : ""}.
                </p>
              {/if}
              {#if busy}<p role="status">Loading the ride and its forecast…</p>{/if}
              {@render lastSeen()}
              {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
              {#if shared && found && selected}
                <div class="facts">
                  <LoopFacts loop={selected} isFixed isOneWay={shared.end !== null} />
                </div>
                <LoopDetails loop={selected}>
                  <div class="actions">
                    <Export
                      isMain
                      loop={selected}
                      date={shared.date}
                      way={`From ${shared.meeting} ${shared.end ? `to ${shared.end}` : "and back"}`}
                      isFromLoop={shared.isFromLoop}
                    />
                    <div class="more">{@render saving(null, selected)}</div>
                    <div class="links">
                      <GoogleMaps
                        loop={selected}
                        roads={shared.roads}
                        meeting={shared.meeting}
                        look="quiet"
                      />
                      {@render updating(ownOfShared(shared), selected, shared.date)}
                    </div>
                  </div>
                  <p role="status" class={{ hidden: !told }}>{told}</p>
                  {#if !isWide.current}{@render charts(selected)}{/if}
                </LoopDetails>
              {:else if shared && problem}
                <button type="button" class="control" onclick={openLink}>Try again</button>
              {/if}
              <button type="button" class="control" onclick={leaveLink}>Plan your own ride</button>
              {#if found}<Sources {found} />{/if}
            </section>
          {/if}
        </div>
        <section class="about meta-small" aria-label="About Dryline">
          <p>
            Dryline is a planning aid. Road signs and actual conditions come first. Don't use it
            while riding.
          </p>
          <details>
            <summary>Sources and privacy</summary>
            <p>
              Map, addresses, and heights: <a href="https://www.swisstopo.admin.ch">© swisstopo</a>.
              Your browser loads them from there. Roads:
              <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>.
              Loops picked by hand: Dryline contributors,
              <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>.
            </p>
            <p>
              <a href="/api/source">Source code</a> (AGPL-3.0) · <a href="/privacy">Privacy</a>
              {#await legalNotice() then url}
                {#if url}· <a href={url}>Legal notice</a>{/if}
              {/await}
            </p>
          </details>
        </section>
      </div>
    </div>
    <div class="view">
      <div class="map">
        <RideMap
          start={marked}
          end={markedEnd}
          loops={found?.loops ?? []}
          {selected}
          {radar}
          {hasPlaces}
          bind:share={
            () => share,
            (next) => {
              if (hasChart) share = next;
            }
          }
          waypoints={view === "own" && own ? own.waypoints : []}
          onpick={pick}
          onselect={view === "loops" && !sharing && !listener ? selectLoop : undefined}
          onmove={view === "own" && !sharing ? moveWaypoint : undefined}
        />
        <div class="layers">
          <Radar bind:image={radar} />
          {#if selected?.places.length}
            <button
              type="button"
              class="control"
              aria-pressed={hasPlaces}
              onclick={() => (wantsPlaces = !hasPlaces)}
            >
              Fuel and rest ({selected.places.length})
            </button>
          {/if}
        </div>
      </div>
      {#if selected && isWide.current}{@render charts(selected)}{/if}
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

  .ride {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-5);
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
  }

  .ride > button {
    justify-self: start;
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
  .more > :global(.control) {
    flex: 1 0 auto;
  }

  .links {
    display: flex;
    flex-wrap: wrap;
    column-gap: var(--space-5);
  }

  .back {
    display: flex;
    gap: var(--space-2);
    align-items: center;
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
    height: 60svh;
    min-height: 6rem;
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

  .charts {
    border-top: 1px solid var(--hairline);
  }

  .side > :global(.bar) {
    display: none;
  }

  .about {
    padding: var(--space-3) var(--gutter) 0;
    border-top: 1px solid var(--hairline);
    color: var(--ink-muted);
  }

  .about p {
    margin-bottom: var(--space-2);
  }

  summary {
    display: list-item;
    min-height: var(--control-height);
    padding: var(--space-3) 0;
    cursor: pointer;
  }

  /* Without one of the layouts below, the page scrolls as a whole: very small, or zoomed in a lot. */
  .view {
    order: -1;
  }

  .app {
    --go-position: static;
  }

  main {
    display: flex;
    flex-direction: column;
  }

  /* Phones: the panel is a sheet, and the map has the rest. */
  @media (width < 60rem) and (height > 30rem) {
    .app {
      --go-position: sticky;

      display: flex;
      flex-direction: column;
      height: 100dvh;
    }

    main {
      flex: 1;
      min-height: 0;
    }

    .view {
      flex: 1 1 0;
      min-height: 8.5rem; /* For the buttons on the map */
    }

    .map {
      height: 100%;
    }

    .side {
      position: relative;
      z-index: 1; /* What is too high for a small map stays behind it. */
      display: flex;
      flex: 0 1 auto;
      flex-direction: column;
      min-height: 7rem;
      border-top: 1px solid var(--border);
      background: var(--canvas);
    }

    .side.low {
      --go-position: static; /* It would cover all fields. */

      height: 22%;
    }

    .side.half {
      height: 58%;
    }

    .side.full {
      height: 100%;
    }

    .side > :global(.bar) {
      display: flex;
    }

    .scroll {
      flex: 1;
      min-height: 0;
      overflow: auto;
      overscroll-behavior: contain;
      scroll-padding-block: var(--space-4) calc(var(--covered) + var(--space-4));
    }

    .panel {
      padding-top: var(--space-4);
    }
  }

  /* Desktop, and phones held sideways. */
  @media (width >= 60rem) and (height >= 18rem), (width >= 40rem) and (18rem <= height <= 30rem) {
    .app {
      --go-position: sticky;

      display: grid;
      grid-template: auto minmax(0, 1fr) / minmax(20rem, 26rem) minmax(0, 1fr);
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
      display: flex;
      grid-area: 1 / 2 / -1 / 2;
      flex-direction: column;
      min-width: 0;
      min-height: 0;
      border-left: 1px solid var(--hairline);
    }

    .map {
      flex: 1;
      min-height: 35%;
    }

    .charts {
      overflow: auto;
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
      max-height: 40%;
      overflow: auto;
    }
  }
</style>
