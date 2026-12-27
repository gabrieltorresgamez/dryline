<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import {
    type RadarImage,
    radarNow,
    type RainForecast,
    rainForecast,
    type RainPicture,
  } from "./api";
  import { clock, OLD_AFTER as OLD_FORECAST } from "./weather";

  let {
    picture = $bindable(),
    told = $bindable(),
    steps = $bindable(),
    time,
    isArrival,
    ride,
  }: {
    /** What the map shows. */
    picture: RainPicture | null;
    /** Which rain that is, or why there is none. "": it is off. */
    told: string;
    steps: RadarImage["steps"];
    /** In ms. The radar only knows about now, and the forecast is for an arrival. */
    time: number;
    isArrival: boolean;
    /** From when to when the ride lasts, in ms */
    ride: { from: number; to: number } | null;
  } = $props();

  const MINUTE = 60_000;
  const HOUR = 60 * MINUTE;
  const REFRESH = 5 * MINUTE;
  const REFRESH_FORECAST = 30 * MINUTE; // There is a new one every 3 hours.
  const OLD_AFTER = 20 * MINUTE; // QR18
  const GONE_AFTER = 60 * MINUTE; // After that, it says nothing about now.

  let isOn = $state(false);
  let now = $state(Date.now());

  let radar = $state.raw<RadarImage | null>(null);
  let isMissing = $state(false);
  let asked = 0;

  let forecast = $state.raw<RainForecast | null>(null);
  let fetched = $state(0);
  let isForecastMissing = $state(false);
  let askedForecast = 0;
  let run = 0;

  const from = $derived(ride && hourOf(ride.from));
  const to = $derived(ride && hourOf(ride.to + 5 * MINUTE));

  function hourOf(at: number) {
    return Math.floor(at / HOUR) * HOUR;
  }

  /** For the hour of the arrival. */
  const hour = $derived.by(() => {
    if (!isArrival) return null;
    const start = hourOf(time);
    const one = forecast?.hours.find((other) => Date.parse(other.start) === start);
    if (!one) return null;
    const span = `${clock(one.start)}–${clock(new Date(start + HOUR).toISOString())}`;
    // The page may have been open for hours.
    const isOld = one.state === "old" || now - fetched > OLD_FORECAST;
    const kind = isOld ? "old forecast" : "forecast";
    return {
      picture: { image: one.image, corners: forecast!.corners },
      text: `${one.state === "unknown" ? "no forecast" : kind} for ${span}`,
    };
  });

  const text = $derived.by(() => {
    if (!isOn) return "";
    if (isArrival) {
      if (hour) return hour.text;
      return isForecastMissing ? "the forecast isn't available right now" : "loading the forecast…";
    }
    if (isMissing) return "the radar isn't available right now";
    if (!radar) return "loading the radar…";
    // The clock of the phone can be wrong.
    const isOld = radar.is_old || now - Date.parse(radar.measured) > OLD_AFTER;
    return `${isOld ? "old radar image, " : ""}measured ${clock(radar.measured)}`;
  });

  $effect(() => {
    told = text;
    picture = !isOn ? null : isArrival ? (hour?.picture ?? null) : radar;
    steps = (isArrival ? forecast : radar)?.steps ?? [];
  });

  async function load() {
    if (document.hidden) return;
    if (radar) dropOld(); // The page may have slept for hours, and the network can be slow.
    asked = Date.now();
    let next: RadarImage | null = null;
    try {
      next = await radarNow();
    } catch {
      next = radar; // The one before is still right for a while, with its time.
    }
    if (!isOn) return;
    radar = next;
    dropOld();
  }

  function dropOld() {
    now = Date.now();
    if (radar && now - Date.parse(radar.measured) > GONE_AFTER) radar = null;
    isMissing = !radar;
  }

  async function loadForecast() {
    if (document.hidden || from === null || to === null) return;
    const current = ++run;
    askedForecast = Date.now();
    isForecastMissing = false;
    try {
      const next = await rainForecast(from, to);
      if (!isOn || current !== run) return;
      forecast = next;
      fetched = now = Date.now();
    } catch {
      if (current === run) isForecastMissing = true; // The hours from before still show.
    }
  }

  $effect(() => {
    if (!isOn) return;
    untrack(() => void load()); // Otherwise each new image would start this again.
    const timer = setInterval(() => {
      dropOld(); // Also while nothing new arrives.
      if (Date.now() - asked >= REFRESH) void load();
      if (Date.now() - askedForecast >= REFRESH_FORECAST) void loadForecast();
    }, MINUTE);
    return () => clearInterval(timer);
  });
  $effect(() => {
    void [from, to];
    if (isOn) untrack(() => void loadForecast());
  });

  // An answer that is still on its way must not bring the picture back (FR52).
  onDestroy(() => {
    isOn = false;
    picture = null;
  });

  function toggle() {
    isOn = !isOn;
    isMissing = false;
    radar = null;
    forecast = null;
  }

  function wake() {
    if (!isOn) return;
    void load();
    void loadForecast();
  }
</script>

<svelte:document onvisibilitychange={wake} />

<button type="button" class="control" aria-pressed={isOn} onclick={toggle}>Rain</button>
