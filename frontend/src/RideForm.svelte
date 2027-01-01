<script module lang="ts">
  import { duration, swissDate } from "./format";
  import Fuel, { entered } from "./Fuel.svelte";
  import Preferences, { changes } from "./Preferences.svelte";
  import { DEFAULT_PREFERENCES, fuelOf, type Entries } from "./saved";

  /** Back to the start, to another place, or over the passes that the rider chose (FR62). */
  export type Kind = "round" | "oneWay" | "passes";

  /** What the simple view has no fields for, if it isn't as usual (FR52). */
  export function unusual({
    breaks,
    roads,
    limits,
    bike,
  }: Pick<Entries, "breaks" | "roads" | "limits" | "bike">): string[] {
    const { full, left, reserve } = bike;
    return [
      ...changes(breaks, roads, limits),
      ...(full
        ? [`range of ${entered(bike)}`]
        : [
            ...(left === null ? [] : [`${left} km left at the start`]),
            ...(reserve === DEFAULT_PREFERENCES.bike.reserve ? [] : [`${reserve}% reserve`]),
          ]),
    ];
  }
</script>

<script lang="ts">
  import { tick, untrack } from "svelte";
  import type { Ride, Start } from "./api";
  import { byName, MOST_CHOSEN, namesOf, suggest } from "./passport";
  import PlaceField from "./PlaceField.svelte";

  let {
    start = $bindable(),
    end = $bindable(),
    kind = $bindable(),
    chosen = $bindable(),
    aim = $bindable(),
    date = $bindable(),
    entries = $bindable(),
    problem = $bindable(),
    covered = $bindable(),
    busy,
    own,
    isSimple,
    onview,
    onsubmit,
    onfile,
    onloops,
  }: {
    start: Start | null;
    /** null: back to the start, or not chosen yet. */
    end: Start | null;
    kind: Kind;
    /** The ids of the passes, in any order. They stay while the rider looks at another kind. */
    chosen: string[];
    /** Which of them gets a place that is tapped on the map: the one used last. */
    aim: "start" | "end" | "passes";
    date: string;
    entries: Entries;
    problem: string;
    /** The height of the part that stays in sight, in px. Nothing with the focus may be behind it. */
    covered: number;
    busy: boolean;
    /** The name of the rider's own ride, if they have one. */
    own: string | null;
    /** Fewer fields. What the others hold still counts. */
    isSimple: boolean;
    onview: (isSimple: boolean) => void;
    /** With a surprise, for one random ride instead of the list (FR57). */
    onsubmit: (ride: Ride, isSurprise: boolean) => void;
    onfile: (file: File, ride: Omit<Ride, "start" | "end">) => void;
    /** Leaves the own ride. */
    onloops: () => void;
  } = $props();

  const KINDS = [
    ["round", "Round trip"],
    ["oneWay", "A to B"],
    ["passes", "Passes"],
  ] as const;

  /** Of the slider, in minutes. */
  const SHORTEST = 120;
  const LONGEST = 720;

  const today = new Date();
  // A new place can solve the problem.
  $effect(() => {
    if (!start) return;
    problem = "";
    // From now on, a tap beside a pass must not move it.
    if (untrack(() => shown) === "passes") aim = "passes";
  });
  $effect(() => {
    if (end || chosen.length) problem = "";
  });

  /** Everything except the places, or nothing if something is wrong. */
  function times(): Omit<Ride, "start" | "end"> | undefined {
    const { leave, back, riding, breaks, roads, limits, bike } = entries;
    if (!date || !leave || !back) {
      problem = "Fill in the date and both times.";
      void focus(!date ? "date" : !leave ? "leave" : "back");
    } else if (date < swissDate()) {
      problem = "Choose today or a later date.";
      void focus("date");
    } else if (back <= leave) {
      problem = `The time to be ${goesThere ? "there" : "back"} must be after the time you leave.`;
      void focus("back");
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

  let bar: HTMLElement;

  /** After the message has its place, which can cover the field. */
  async function focus(id: string) {
    await tick();
    covered = bar.offsetHeight;
    await tick();
    document.getElementById(id)?.focus();
  }

  // Without a destination, nothing was entered that the simple view could forget.
  const goesThere = $derived(kind === "oneWay" && (!isSimple || end !== null));
  /** The rider's own ride already has its way, and the simple view has no field for passes. */
  const shown = $derived(kind === "passes" && (own || isSimple) ? "round" : kind);
  const goesOver = $derived(kind === "passes" && !own && (!isSimple || chosen.length > 0));
  const others = $derived([
    ...(end ? [`to ${end.name}`] : []),
    ...(goesOver ? [`over ${namesOf(chosen).join(", ")}`] : []),
    ...unusual(entries),
  ]);

  let said = $state("");
  /** Which passes it was about. A tap on the map can change them too. */
  let saidOf = $state.raw<string[]>([]);

  async function findPasses(text: string): Promise<Start[]> {
    if (chosen.length >= MOST_CHOSEN) return [];
    const left = byName.filter(({ id }) => !chosen.includes(id));
    return suggest(left, text).map(({ name, lon, lat }) => ({ name, position: [lon, lat] }));
  }

  function add({ name }: Start) {
    chosen = [...chosen, byName.find((one) => one.name === name)!.id];
    said = `${name} added.`;
    saidOf = chosen;
  }

  function remove(id: string) {
    const place = chosen.indexOf(id);
    said = `${namesOf([id])[0]} removed.`;
    chosen = saidOf = chosen.filter((one) => one !== id);
    const next = chosen[Math.min(place, chosen.length - 1)];
    void focus(next ? `chosen-${next}` : "passes"); // The button is gone.
  }

  function reset() {
    const { leave, back, riding } = entries;
    entries = { ...structuredClone(DEFAULT_PREFERENCES), leave, back, riding };
    chosen = [];
    change("round");
    void focus("options");
  }

  async function complain(id: string, text: string) {
    problem = text;
    if (isSimple) onview(false); // It has no such field.
    await tick();
    document.querySelector<HTMLDetailsElement>("#fuel")!.open = true;
    void focus(id);
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    problem = "";
    if (!start) {
      problem = "Choose a start from the list, or on the map.";
      void focus("start");
      return;
    }
    if (goesThere && !end) {
      problem = "Choose a destination from the list, or on the map.";
      void focus("destination");
      return;
    }
    if (goesOver && !chosen.length) {
      problem = "Choose at least one pass from the list, or on the map.";
      void focus("passes");
      return;
    }
    const ride = times();
    if (!ride) return;
    const over = goesOver ? { passes: chosen } : {};
    onsubmit({ start, end, ...ride, ...over }, event.submitter?.id === "surprise");
  }

  function change(next: Kind) {
    kind = next;
    if (next !== "oneWay") end = null;
    aim = !start || next === "round" ? "start" : next === "oneWay" ? "end" : "passes";
    problem = "";
    said = "";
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
    {#if !isSimple}
      <div class="segments" role="radiogroup" aria-label="Kind of ride">
        {#each KINDS as [value, name] (value)}
          {#if value !== "passes" || !own}
            <label>
              <input
                type="radio"
                name="kind"
                {value}
                checked={shown === value}
                onchange={() => change(value)}
              />
              <span>{name}</span>
            </label>
          {/if}
        {/each}
      </div>
    {/if}
    <div onfocusin={() => (aim = "start")}>
      <PlaceField id="start" label="Start" bind:place={start} canLocate canTap={aim === "start"} />
    </div>
    {#if shown === "passes"}
      <div onfocusin={() => start && (aim = "passes")}>
        <PlaceField
          id="passes"
          label="Passes, in any order"
          what="passes"
          placeholder="Find a pass"
          none={chosen.length >= MOST_CHOSEN
            ? `${MOST_CHOSEN} passes are the most. Remove one first.`
            : "Dryline knows no other pass with this name."}
          find={findPasses}
          onchoose={add}
        />
        <p class="hidden" role="status">
          {chosen === saidOf ? said : ""}
          {chosen.length} of up to {MOST_CHOSEN} chosen.
        </p>
        {#if chosen.length}
          <ul class="chosen" aria-label="Chosen passes">
            {#each chosen.map((id) => ({ id, name: namesOf([id])[0] })) as { id, name } (id)}
              <li>
                <button
                  id="chosen-{id}"
                  type="button"
                  class="control"
                  aria-label="Remove {name}"
                  onclick={() => remove(id)}
                >
                  <span lang="de">{name}</span>
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="m7 7 10 10M17 7 7 17" />
                  </svg>
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    {/if}
    {#if kind === "oneWay"}
      <!-- Hidden instead of removed, so what was typed stays. -->
      <div hidden={isSimple} onfocusin={() => (aim = "end")}>
        <PlaceField id="destination" label="Destination" bind:place={end} canTap={aim === "end"} />
      </div>
    {/if}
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
        <label for="back">{goesThere ? "There by" : "Back by"}</label>
        <input id="back" class="control" type="time" required bind:value={entries.back} />
      </div>
    </div>
    <div class="riding">
      <label for="riding">Ride at most</label>
      <!-- Screen readers get it from the slider. -->
      <span class="data" aria-hidden="true">{duration(entries.riding * 60)}</span>
      <input
        id="riding"
        type="range"
        min={SHORTEST}
        max={LONGEST}
        step="30"
        aria-valuetext={duration(entries.riding * 60)}
        style:--share={(entries.riding - SHORTEST) / (LONGEST - SHORTEST)}
        bind:value={entries.riding}
      />
    </div>
    <div class="extras">
      {#if isSimple && others.length}
        <p class="meta-small">Also set: {others.join(", ")}.</p>
        <button type="button" class="control" onclick={reset}>Reset</button>
      {/if}
      {#if isSimple && entries.breaks === "auto"}
        <p class="meta-small">Breaks: 15 min every 1.5 h</p>
      {/if}
      <button id="options" type="button" class="quiet" onclick={() => onview(!isSimple)}>
        {isSimple ? "More options" : "Fewer options"}
      </button>
    </div>
    {#if !isSimple}
      <Preferences
        bind:breaks={entries.breaks}
        bind:roads={entries.roads}
        bind:limits={entries.limits}
      />
      <Fuel bind:bike={entries.bike} />
    {/if}
    {#if !own && !isSimple}
      <div class="file">
        <input
          id="file"
          class="hidden"
          type="file"
          accept=".gpx,application/gpx+xml"
          aria-describedby="file-help"
          onchange={open}
        />
        <label for="file" class="control">Or open a GPX file</label>
        <p id="file-help" class="meta-small help">Dryline adds the way there and back.</p>
      </div>
    {/if}
    <!-- Always in sight, also while the fields above are scrolled. -->
    <div class="go" bind:this={bar} bind:offsetHeight={covered}>
      {#if problem}
        <p class="problem" role="alert">{problem}</p>
      {/if}
      {#if own}
        <button id="find" class="primary">{busy ? "Calculating…" : "Update your ride"}</button>
        <button type="button" class="control" onclick={onloops}>Find rides instead</button>
      {:else}
        <button id="find" class="primary">
          {busy ? "Working…" : "Find rides"}
        </button>
        {#if !goesThere && !goesOver}
          <button id="surprise" class="control">Surprise me</button>
        {/if}
      {/if}
    </div>
  </fieldset>
</form>

<style>
  fieldset {
    display: grid;
    gap: var(--form-gap, var(--space-4));
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }

  .meta-small {
    margin-top: calc(0.25rem - var(--form-gap, var(--space-4)));
    color: var(--ink-muted);
  }

  /* The links beside the texts need the height of a finger, but not the space. */
  .extras {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--space-3);
    align-items: center;
    justify-content: space-between;
    margin-block: calc(0.25rem - var(--form-gap, var(--space-4))) -0.5rem;
  }

  .extras p {
    flex: 1 1 11rem;
    min-width: 0;
    margin: 0;
    overflow-wrap: anywhere;
  }

  .chosen {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    margin: var(--space-2) 0 0;
    padding: 0;
    list-style: none;
  }

  .chosen button {
    display: flex;
    gap: var(--space-2);
    align-items: center;
    border: 2px solid var(--ink);
    font-weight: 600;
  }

  .chosen svg {
    width: 1rem;
    stroke: currentColor;
    stroke-width: 2.5;
  }

  .riding {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
  }

  .riding label {
    margin: 0;
  }

  .riding span {
    font: var(--text-meta-small);
    font-weight: 600;
  }

  .riding input {
    --thumb: 1.5rem;
    width: 100%;
    height: var(--control-height);
    margin: 0;
    background: none;
    appearance: none;
    cursor: pointer;
  }

  /* Each browser drops a rule with a name that it doesn't know, so they can't be joined. */
  .riding input::-webkit-slider-runnable-track {
    height: 0.5rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: linear-gradient(var(--ink) 0 0) no-repeat 0 / calc(var(--share) * 100%)
      var(--canvas-soft);
  }

  .riding input::-moz-range-track {
    box-sizing: border-box;
    height: 0.5rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: linear-gradient(var(--ink) 0 0) no-repeat 0 / calc(var(--share) * 100%)
      var(--canvas-soft);
  }

  .riding input::-webkit-slider-thumb {
    width: var(--thumb);
    height: var(--thumb);
    margin-top: calc(0.25rem - 1px - var(--thumb) / 2);
    border: 2px solid var(--ink);
    border-radius: 50%;
    background: var(--canvas);
    appearance: none;
  }

  .riding input::-moz-range-thumb {
    box-sizing: border-box;
    width: var(--thumb);
    height: var(--thumb);
    border: 2px solid var(--ink);
    border-radius: 50%;
    background: var(--canvas);
  }

  .own {
    font: var(--text-meta);
  }

  .help {
    margin-top: 0;
  }

  .go {
    position: var(--go-position);
    z-index: 1;
    bottom: 0;
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
    margin-inline: calc(-1 * var(--gutter));
    padding: var(--space-2) var(--gutter);
    border-top: 1px solid var(--hairline);
    background: var(--canvas);
  }

  .go .problem {
    flex-basis: 100%;
  }

  .go .primary {
    flex: 1;
    white-space: nowrap;
  }

  .file {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--space-3);
    align-items: center;
  }

  .file label {
    display: grid;
    place-items: center;
    width: auto;
    margin: 0;
    cursor: pointer;
  }

  .file input:focus-visible + label {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }
</style>
