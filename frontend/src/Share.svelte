<script lang="ts">
  import { onMount } from "svelte";
  import {
    ApiError,
    type Loop,
    type MeetingPoint,
    meetingPoints,
    message,
    type Position,
    type Ride,
    rideOver,
    type Start,
    stopsForOthers,
  } from "./api";
  import Confirm from "./Confirm.svelte";
  import { duration, kilometres, minutesLater, swissDate } from "./format";
  import GoogleMaps from "./GoogleMaps.svelte";
  import { fileName, gpx, save } from "./gpx";
  import { MAX_LINK, toLink } from "./link";
  import { allStops, type Own } from "./own";
  import PlaceField from "./PlaceField.svelte";
  import Warning from "./Warning.svelte";
  import { clock } from "./weather";

  let {
    loop,
    own,
    ride,
    isSimple,
    onclose,
    problem = $bindable(),
    listen,
  }: {
    loop: Loop;
    own: Own;
    ride: Ride;
    isSimple: boolean;
    onclose: () => void;
    /** What went wrong. The panel opens for it. */
    problem: string;
    /** Who gets the next place that the rider taps on the map. */
    listen: (listener: ((place: Start) => string | void) | null) => void;
  } = $props();

  // Fixed while this is open. The rider can't change the ride meanwhile.
  // svelte-ignore state_referenced_locally
  const whole = { stops: allStops(own, ride.start), privatePlaces: own.privatePlaces, ride };
  // svelte-ignore state_referenced_locally
  const isFromLoop = own.waypoints.some((stop) => stop.isPublic);
  // svelte-ignore state_referenced_locally
  const isOneWay = own.end !== null;

  // svelte-ignore state_referenced_locally
  let name = $state(own.publicName);
  let proposed = $state.raw<MeetingPoint[]>([]);
  let searched = $state(false);
  let choice = $state("");
  let other = $state.raw<Start | null>(null);
  let end = $state.raw<Start | null>(null);
  let time = $state("");
  let isOwnTime = false;
  let seconds = $state<number | null>(null);
  let ready = $state.raw<{ loop: Loop; stops: Position[] } | null>(null);
  let busy = $state(false);
  let done = $state("");
  let shownLink = $state("");
  let title: HTMLElement;
  let run = 0;

  const meeting = $derived.by((): Start | null => {
    const station = proposed[Number(choice)];
    if (choice === "" || choice === "other" || !station) return choice === "other" ? other : null;
    return { name: station.name, position: [station.lon, station.lat] };
  });
  const link = $derived(
    ready &&
      time &&
      meeting &&
      toLink(
        {
          name: name.trim() || "Motorcycle ride",
          meeting: meeting.name,
          end: end?.name ?? null,
          date: ride.date,
          time,
          breakMinutes: ride.breakMinutes,
          isFromLoop,
          roads: ride.roads,
          stops: ready.stops,
        },
        location.origin + location.pathname,
      ),
  );

  onMount(async () => {
    title.focus();
    problem = ""; // Of the ride that was shared before
    try {
      proposed = await meetingPoints(whole);
      if (!choice) choice = proposed.length && !proposed[0]!.is_close ? "0" : "";
    } catch (error) {
      problem = message(error);
    }
    searched = true;
  });

  /** Which field gets a place that is tapped on the map: the one used last. */
  let aim: "meeting" | "end" = "meeting";
  $effect(() => {
    if (choice) aim = isOneWay && choice !== "other" ? "end" : "meeting";
  });

  $effect(() => {
    listen((place) => {
      if (aim === "end") {
        end = { ...place, name: "End of the ride" };
        return "The ride ends there";
      }
      choice = "other";
      other = { ...place, name: "Meeting point on the map" };
      return "You meet there";
    });
    return () => listen(null);
  });

  $effect(() => {
    void prepare(meeting, end);
  });

  /** Works out what the others see, with its own forecast and warnings. */
  async function prepare(meeting: Start | null, end: Start | null) {
    const current = ++run;
    ready = null;
    done = "";
    shownLink = "";
    busy = false;
    if (!meeting || (isOneWay && !end)) return;
    busy = true;
    problem = "";
    let isKnown = false;
    try {
      const seen = await stopsForOthers(whole, meeting.position, end?.position ?? null);
      if (current !== run) return;
      seconds = seen.seconds_to_meeting;
      isKnown = true;
      if (!isOwnTime) {
        const there = Date.parse(loop.forecast.departure) + seconds * 1000;
        const leaving = Math.ceil(there / 300_000) * 300_000;
        if (swissDate(leaving) !== swissDate(Date.parse(loop.forecast.departure))) {
          throw new ApiError("You only get there on the next day. Leave earlier.");
        }
        time = clock(new Date(leaving).toISOString());
      }
      const found = await rideOver(
        seen.stops,
        { date: ride.date, leave: time, breakMinutes: ride.breakMinutes, roads: ride.roads },
        "",
      );
      if (current === run) ready = { loop: found.loops[0]!, stops: seen.stops };
    } catch (error) {
      if (current === run) {
        problem = message(error);
        if (!isKnown) seconds = null; // It belongs to another place.
      }
    }
    if (current === run) busy = false;
  }

  function changeTime() {
    isOwnTime = Boolean(time);
    void prepare(meeting, end);
  }

  async function copy() {
    shownLink = link!;
    try {
      await navigator.clipboard.writeText(link!);
      done = "Link copied.";
    } catch {
      done = "The link can't be copied on its own. Copy it from the field below."; // Without HTTPS.
    }
  }

  async function send() {
    try {
      await navigator.share({ title: name, url: link! });
    } catch (error) {
      // The rider closed the list of apps.
      if (!(error instanceof DOMException && error.name === "AbortError")) await copy();
    }
  }

  function saveFile() {
    const way = `From ${meeting!.name} ${end ? `to ${end.name}` : "and back"}`;
    const shared = { ...ready!.loop, name: name.trim() || "Motorcycle ride" };
    save(fileName(shared, ride.date), gpx(shared, way, isFromLoop));
    done = "Shared GPX saved.";
  }
</script>

<section aria-labelledby="sharing-title">
  <h3 id="sharing-title" class="heading-sm" tabindex="-1" bind:this={title}>Share this ride</h3>
  <p>Others see the ride from the meeting point on. Your own start is never shared.</p>

  <fieldset>
    <legend>Where do you meet?</legend>
    {#if !searched}
      <p role="status">Looking for fuel stations…</p>
    {:else if !proposed.length && !problem}
      <p>No fuel station was found.</p>
    {/if}
    {#each proposed as station, i (i)}
      <label class="choice">
        <input
          type="radio"
          name="meeting"
          value={String(i)}
          bind:group={choice}
          aria-describedby={station.is_close ? `close-${i}` : undefined}
        />
        <span>
          {station.name}, {(station.metres_from_start / 1000).toFixed(1)} km from your start
        </span>
      </label>
      {#if station.is_close}
        <div id="close-{i}">
          <Warning title="Close to your start">
            It is less than 2 km away, so others can guess where you live.
          </Warning>
        </div>
      {/if}
    {/each}
    <label class="choice">
      <input type="radio" name="meeting" value="other" bind:group={choice} />
      <span>Another place</span>
    </label>
    {#if choice === "other"}
      <div onfocusin={() => (aim = "meeting")}>
        <PlaceField id="meeting" label="Meeting point" bind:place={other} />
      </div>
    {/if}
  </fieldset>

  {#if isOneWay}
    <div onfocusin={() => (aim = "end")}>
      <PlaceField id="end" label="Public end point" bind:place={end} />
    </div>
  {/if}

  {#if meeting && seconds !== null}
    <div>
      <label for="meeting-time">Leave the meeting point at</label>
      <input
        id="meeting-time"
        class="control"
        type="time"
        aria-describedby="home-time"
        bind:value={time}
        onchange={changeTime}
      />
      <p id="home-time" class="meta-small">
        It takes {duration(seconds)} to get there, so leave your start by
        {minutesLater(time, -Math.ceil(seconds / 60))}. This isn't shared.
      </p>
    </div>
  {/if}
  <div>
    <label for="ride-name">Name that others see</label>
    <input id="ride-name" class="control" type="text" maxlength="80" bind:value={name} />
  </div>

  {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
  {#if ready}
    <p>
      Others see: {kilometres(ready.loop.metres)}, {duration(ready.loop.riding_seconds)} riding, {end
        ? "there"
        : "back"} around {clock(ready.loop.forecast.back)}.
    </p>
  {/if}
  {#if link && link.length > MAX_LINK}
    <p>This ride is too long for a link. Share the GPX file instead.</p>
  {/if}

  <Confirm loop={ready?.loop ?? null} verb="share">
    {#snippet children(ask)}
      <div class="actions">
        {#if !link || link.length <= MAX_LINK}
          {#if "share" in navigator}
            <button type="button" class="control" disabled={!link} onclick={() => ask(send)}>
              Send link
            </button>
          {/if}
          <button type="button" class="control" disabled={!link} onclick={() => ask(copy)}>
            {busy ? "Preparing…" : "Copy link"}
          </button>
        {/if}
        <button type="button" class="control" disabled={!ready} onclick={() => ask(saveFile)}>
          Save shared GPX
        </button>
        {#if !isSimple}
          <GoogleMaps loop={ready?.loop ?? null} roads={ride.roads} meeting={meeting?.name} />
        {/if}
        <button type="button" class="control" onclick={onclose}>Close</button>
      </div>
    {/snippet}
  </Confirm>
  <p role="status">{done}</p>
  {#if shownLink}
    <div>
      <label for="link">Link</label>
      <input
        id="link"
        class="control"
        type="text"
        readonly
        value={shownLink}
        onfocus={(event) => event.currentTarget.select()}
      />
    </div>
  {/if}
</section>

<style>
  section {
    display: grid;
    gap: var(--space-4);
    padding: var(--space-4);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }

  /* Not hidden while empty, because screen readers would then miss the message. */
  [role="status"]:empty {
    margin-top: calc(-1 * var(--space-4));
  }

  section > div,
  fieldset {
    min-width: 0;
  }

  h3 {
    outline: none;
  }

  p {
    font: var(--text-meta);
  }

  fieldset {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    margin-bottom: var(--space-2);
    padding: 0;
    font: var(--text-meta-small);
    font-weight: 500;
  }

  .choice {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    min-height: var(--control-height);
    margin: 0;
    font: var(--text-meta);
    cursor: pointer;
  }

  .choice input {
    flex: none;
    width: 1.5rem;
    height: 1.5rem;
    margin: 0;
  }

  .choice span {
    min-width: 0;
    overflow-wrap: anywhere;
  }

  #home-time {
    margin-top: var(--space-2);
    color: var(--ink-muted);
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
  }
</style>
