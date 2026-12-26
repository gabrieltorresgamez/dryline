<script lang="ts">
  import type { Ride, Start } from "./api";
  import { duration, swissDate } from "./format";
  import Select from "./Select.svelte";
  import PlaceField from "./PlaceField.svelte";
  import Preferences from "./Preferences.svelte";
  import Fuel from "./Fuel.svelte";
  import { fuelOf, type Preferences as Kept } from "./saved";

  let {
    start = $bindable(),
    end = $bindable(),
    aim = $bindable(),
    date = $bindable(),
    entries = $bindable(),
    problem = $bindable(),
    busy,
    own,
    onsubmit,
    onfile,
    onloops,
  }: {
    start: Start | null;
    /** null: back to the start. */
    end: Start | null;
    /** Which of them gets a place that is tapped on the map: the one used last. */
    aim: "start" | "end";
    date: string;
    entries: Kept;
    problem: string;
    busy: boolean;
    /** The name of the rider's own ride, if they have one. */
    own: string | null;
    onsubmit: (ride: Ride) => void;
    onfile: (file: File, ride: Omit<Ride, "start" | "end">) => void;
    /** Leaves the own ride. */
    onloops: () => void;
  } = $props();

  const today = new Date();
  // A new start can solve the problem.
  $effect(() => {
    if (start) problem = "";
  });

  /** Everything except the places, or nothing if something is wrong. */
  function times(): Omit<Ride, "start" | "end"> | undefined {
    const { leave, back, riding, breaks, roads, limits, bike } = entries;
    if (!date || !leave || !back) {
      problem = "Fill in the date and both times.";
      document.getElementById(!date ? "date" : !leave ? "leave" : "back")?.focus();
    } else if (date < swissDate()) {
      problem = "Choose today or a later date.";
      document.getElementById("date")?.focus();
    } else if (back <= leave) {
      problem = `The time to be ${end ? "there" : "back"} must be after the time you leave.`;
      document.getElementById("back")?.focus();
    } else if (bike.full !== null && (bike.full < 50 || bike.full > 1000)) {
      complain("full", "Enter a range from 50 to 1,000 km, or leave it empty.");
    } else if (bike.full === null && bike.left !== null) {
      complain("full", "Enter the range with a full tank too, or leave both empty.");
    } else if (bike.full && bike.left !== null && (bike.left < 0 || bike.left > bike.full)) {
      complain("left", "Enter a range at the start from 0 km up to that of a full tank.");
    } else {
      return {
        date,
        leave,
        back,
        maxRidingMinutes: riding,
        breakMinutes: breaks === "auto" ? null : Number(breaks),
        roads: { ...roads },
        limits: { ...limits },
        fuel: fuelOf(bike),
      };
    }
  }

  function complain(id: string, text: string) {
    problem = text;
    document.querySelector<HTMLDetailsElement>("#fuel")!.open = true;
    document.getElementById(id)?.focus();
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    problem = "";
    if (!start) {
      problem = "Choose a start from the list, or tap the map.";
      document.getElementById("start")?.focus();
      return;
    }
    const ride = times();
    if (ride) onsubmit({ start, end, ...ride });
  }

  function open({ currentTarget: field }: { currentTarget: HTMLInputElement }) {
    problem = "";
    const file = field.files?.[0];
    const ride = file && times();
    if (ride) onfile(file, ride);
    field.value = ""; // So that the same file can be chosen again.
  }
</script>

<form id="ride" tabindex="-1" aria-label="Your ride" onsubmit={submit} novalidate>
  <fieldset disabled={busy}>
    {#if own}<p class="own">For your ride “{own}”.</p>{/if}
    <div onfocusin={() => (aim = "start")}>
      <PlaceField id="start" label="Start" bind:place={start} canLocate />
    </div>
    <div onfocusin={() => (aim = "end")}>
      <PlaceField id="destination" label="Destination, if you don't come back" bind:place={end} />
    </div>
    <div>
      <label for="date">Date</label>
      <input id="date" class="control" type="date" required min={swissDate()} bind:value={date} />
    </div>
    <div class="pair">
      <div>
        <label for="leave">Leave at</label>
        <input id="leave" class="control" type="time" required bind:value={entries.leave} />
      </div>
      <div>
        <label for="back">{end ? "There by" : "Back by"}</label>
        <input id="back" class="control" type="time" required bind:value={entries.back} />
      </div>
    </div>
    <div class="pair">
      <div>
        <label for="riding">Ride at most</label>
        <Select id="riding" bind:value={entries.riding}>
          {#each Array.from({ length: 21 }, (_, i) => 120 + i * 30) as minutes (minutes)}
            <option value={minutes}>{duration(minutes * 60)}</option>
          {/each}
        </Select>
      </div>
      <div>
        <label for="breaks">Breaks</label>
        <Select id="breaks" bind:value={entries.breaks}>
          <option value="auto">Automatic</option>
          <option value="0">None</option>
          {#each [15, 30, 45, 60, 90, 120, 180] as minutes (minutes)}
            <option value={String(minutes)}>{duration(minutes * 60)}</option>
          {/each}
        </Select>
      </div>
    </div>
    {#if entries.breaks === "auto"}
      <p class="meta-small">Automatic adds 15 min for every 1 h 30 min of riding.</p>
    {/if}
    <Preferences bind:roads={entries.roads} bind:limits={entries.limits} />
    <Fuel bind:bike={entries.bike} />
    {#if problem}
      <p class="problem" role="alert">{problem}</p>
    {/if}
    {#if own}
      <button id="find" class="primary">{busy ? "Calculating…" : "Update your ride"}</button>
      <button type="button" class="control" onclick={onloops}>Find loops instead</button>
    {:else}
      <button id="find" class="primary">
        {busy ? "Working…" : end ? "Find rides" : "Find loops"}
      </button>
      <div class="file">
        <input
          id="file"
          class="hidden"
          type="file"
          accept=".gpx,application/gpx+xml"
          aria-describedby="file-help"
          onchange={open}
        />
        <label for="file" class="control">Open a GPX file</label>
        <p id="file-help" class="meta-small">
          To ride a route you already have. With a start above, Dryline adds the way there and back.
        </p>
      </div>
    {/if}
  </fieldset>
</form>

<style>
  fieldset {
    display: grid;
    gap: var(--space-5);
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }

  .meta-small {
    margin-top: calc(-1 * var(--space-3));
    color: var(--ink-muted);
  }

  .own {
    font: var(--text-meta);
  }

  .file {
    position: relative;
    display: grid;
    gap: var(--space-2);
    padding-top: var(--space-5);
    border-top: 1px solid var(--hairline);
  }

  .file label {
    display: grid;
    place-items: center;
    margin: 0;
    cursor: pointer;
  }

  .file p {
    margin: 0;
  }

  .file input:focus-visible + label {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }
</style>
