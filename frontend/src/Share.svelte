<script lang="ts">
  import { onMount } from "svelte";
  import {
    ApiError,
    isClosed,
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
  import { roadsWarnings } from "./ClosedRoads.svelte";
  import Confirm from "./Confirm.svelte";
  import type { Warning } from "./warnings";
  import { duration, kilometres, minutesLater, shortName, swissDate } from "./format";
  import GoogleMaps from "./GoogleMaps.svelte";
  import { fileName, gpx, save } from "./gpx";
  import { MAX_LINK, toLink } from "./link";
  import { allStops, type Own } from "./own";
  import PlaceField from "./PlaceField.svelte";
  import { aged, clock } from "./weather";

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
  let name = $state(shortName(own.publicName));
  let proposed = $state.raw<MeetingPoint[]>([]);
  let searched = $state(false);
  let choice = $state("");
  let other = $state.raw<Start | null>(null);
  let end = $state.raw<Start | null>(null);
  let time = $state("");
  let isOwnTime = false;
  let seconds = $state<number | null>(null);
  let ready = $state.raw<{ loop: Loop; stops: Position[]; roads: Warning[] } | null>(null);
  let busy = $state(false);
  let done = $state("");
  const canSend = "share" in navigator;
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
          includeClosed: ride.includeClosed && isClosed(ready.loop),
          stops: ready.stops,
        },
        location.origin + location.pathname,
      ),
  );

  const hasLink = $derived(!!link && link.length <= MAX_LINK);
  /** What the buttons still need, and then what the others get. */
  const progress = $derived.by(() => {
    if (!searched) return "";
    if (!meeting && isOneWay && !end) return "Choose where you meet and where the ride ends first.";
    if (!meeting) return "Choose where you meet first.";
    if (isOneWay && !end) return "Choose where the ride ends first.";
    if (problem) return "";
    if (!ready || !link) return busy ? "Preparing the ride for the others…" : "";
    if (link.length > MAX_LINK)
      return "This ride is too long for a link. Share the GPX file instead.";
    const { metres, riding_seconds, forecast } = ready.loop;
    return `Others see: ${kilometres(metres)}, ${duration(riding_seconds)} riding, ${end ? "there" : "back"} around ${clock(forecast.back)}.`;
  });

  onMount(async () => {
    title.focus();
    problem = ""; // Of the ride that was shared before
    try {
      proposed = await meetingPoints(whole);
      // Close to the start, it can show where the rider lives, so only the rider chooses that.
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
      const found = aged(
        await rideOver(
          seen.stops,
          {
            date: ride.date,
            leave: time,
            breakMinutes: ride.breakMinutes,
            roads: ride.roads,
            includeClosed: ride.includeClosed,
          },
          "",
        ),
        Date.now(),
      );
      if (current === run)
        ready = { loop: found.loops[0]!, stops: seen.stops, roads: roadsWarnings(found) };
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
  <div class="top">
    <h3 id="sharing-title" class="heading-sm" tabindex="-1" bind:this={title}>Share this ride</h3>
    <button type="button" class="control" onclick={onclose}>Close</button>
  </div>
  <p>Your own start is never shared.</p>

  <fieldset>
    <legend>Where do you meet? Distances are from your start.</legend>
    <div class="stations">
      {#if !searched}
        <p class="hidden" role="status">Looking for fuel stations…</p>
        {#each { length: 3 }}<i class="placeholder pulse" aria-hidden="true"></i>{/each}
      {:else if !proposed.length && !problem}
        <p>No fuel station was found.</p>
      {/if}
      {#each proposed as station, i (i)}
        <label class="choice">
          <input type="radio" name="meeting" value={String(i)} bind:group={choice} />
          <span>
            {station.name}, {(station.metres_from_start / 1000).toFixed(1)} km
          </span>
        </label>
      {/each}
    </div>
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

  <div>
    <label for="meeting-time">Leave the meeting point at</label>
    <input
      id="meeting-time"
      class="control"
      type="time"
      aria-describedby="home-time"
      disabled={!meeting || seconds === null}
      bind:value={time}
      onchange={changeTime}
    />
    <p id="home-time" class="meta-small">
      {#if meeting && seconds !== null && time}
        It's {duration(seconds)} away, so leave your start by
        {minutesLater(time, -Math.ceil(seconds / 60))}. Not shared.
      {:else}
        Dryline fills this in once it knows {isOneWay ? "both places" : "where you meet"}.
      {/if}
    </p>
  </div>
  <div>
    <label for="ride-name">Name that others see</label>
    <input id="ride-name" class="control" type="text" maxlength="80" bind:value={name} />
  </div>

  <p class="progress" role="status">{progress}</p>

  <Confirm loop={ready?.loop ?? null} verb="share" notice={ready?.roads}>
    {#snippet children(ask)}
      <div class="actions">
        {#if canSend}
          <button type="button" class="primary" disabled={!hasLink} onclick={() => ask(send)}>
            Send link
          </button>
        {/if}
        <button
          type="button"
          class={canSend ? "control" : "primary"}
          disabled={!hasLink}
          onclick={() => ask(copy)}
        >
          Copy link
        </button>
        <button type="button" class="control" disabled={!ready} onclick={() => ask(saveFile)}>
          Save shared GPX
        </button>
        {#if !isSimple}
          <GoogleMaps
            loop={ready?.loop ?? null}
            roads={ride.roads}
            meeting={meeting?.name}
            about={ready?.roads}
          />
        {/if}
      </div>
    {/snippet}
  </Confirm>
  <!-- Below the buttons, so that they stay where they are. -->
  {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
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
    border-radius: var(--radius);
  }

  .top {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
    align-items: center;
    justify-content: space-between;
  }

  /* Room for what arrives later, so that nothing below it moves: three stations and two lines. */
  .stations {
    display: grid;
    gap: var(--space-2);
    align-content: start;
    min-height: calc(3 * max(var(--control-height), 2lh) + 2 * var(--space-2));
    font: var(--text-meta);
  }

  .stations i {
    height: 1.5rem;
    margin-block: calc((var(--control-height) - 1.5rem) / 2);
  }

  .stations i:nth-of-type(2) {
    width: 80%;
  }

  #meeting-time:disabled {
    border-color: var(--hairline);
    color: var(--ink-muted);
  }

  .progress,
  #home-time {
    min-height: 2lh;
  }

  /* Not hidden while empty, because screen readers would then miss the message. */
  [role="status"]:not(.progress):empty {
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

  /* As wide as the row, and never wider with large text. */
  .actions > :global(button) {
    flex: 1 0 auto;
    max-width: 100%;
    height: auto;
    min-height: var(--control-height);
  }

  .primary:disabled {
    cursor: default;
  }
</style>
