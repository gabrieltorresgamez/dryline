<script lang="ts" module>
  import { SvelteMap } from "svelte/reactivity";
  import { type Position, type Start, townsNear, type Waypoint } from "./api";

  /** The nearest town to each place that was asked for. */
  const towns = new SvelteMap<string, string>();
  const keyOf = ([lon, lat]: Position) => `${lon.toFixed(5)},${lat.toFixed(5)}`;
</script>

<script lang="ts">
  import { getContext, tick } from "svelte";
  import CardMap from "./CardMap.svelte";
  import { insert, MAX_STOPS, type Own } from "./own";
  import type { MapAccess } from "./PlaceField.svelte";
  import PlaceField from "./PlaceField.svelte";

  let {
    marked = $bindable(),
    line,
    own,
    start,
    problem,
    onchange,
    listen,
  }: {
    /** The one whose buttons are shown, and that stands out on the maps. */
    marked: Waypoint | null;
    line: Position[];
    own: Own;
    start: Start;
    /** Why the last change was taken back. */
    problem: string;
    onchange: (waypoints: Waypoint[]) => void;
    /** Who gets the next place that the rider taps on the map. */
    listen: (listener: ((place: Start) => string | void) | null) => void;
  } = $props();

  const map = getContext<MapAccess>("map");
  let said = $state("");
  let section = $state<HTMLElement>();

  /** Only shown here: the ride doesn't start or stop at the town, so nothing else gets its name. */
  function townOf({ name, position }: Waypoint): string {
    const town = !name && towns.get(keyOf(position));
    return town ? `Near ${town}` : name;
  }

  const nameOf = (i: number) => townOf(own.waypoints[i]!) || `Waypoint ${i + 1}`;

  $effect(() => {
    const places = own.waypoints
      .filter(({ name, position }) => !name && !towns.has(keyOf(position)))
      .map(({ position }) => position);
    if (!places.length) return;
    // Without an answer, they keep their number as the name.
    townsNear(places).then(
      (names) => places.forEach((place, i) => towns.set(keyOf(place), names[i] ?? "")),
      () => {},
    );
  });

  /** Several can have the same name. */
  function labelOf(i: number): string {
    const name = townOf(own.waypoints[i]!).replace(/^Near /, "near ");
    return `waypoint ${i + 1}${name && `, ${name}`}`;
  }

  function add(place: Start): string {
    if (own.waypoints.length >= MAX_STOPS) {
      said = `A ride can have ${MAX_STOPS} waypoints. Remove one first.`;
      return said;
    }
    const added = { ...place, isPublic: false };
    const waypoints = insert(own, start, added);
    said = `Added as waypoint ${waypoints.indexOf(added) + 1}.`;
    onchange(waypoints);
    return said;
  }

  $effect(() => {
    listen((place) => add({ ...place, name: "" }));
    return () => listen(null);
  });

  async function move(from: number, to: number) {
    const waypoints = [...own.waypoints];
    const [moved] = waypoints.splice(from, 1);
    waypoints.splice(to, 0, moved!);
    said = `${nameOf(from)} is now waypoint ${to + 1}.`;
    onchange(waypoints);
    // The row moved, and at the ends one of its buttons can't be used.
    await focus(to, to < from ? ["up", "down"] : ["down", "up"]);
  }

  async function remove(i: number) {
    said = `${nameOf(i)} removed.`;
    onchange(own.waypoints.toSpliced(i, 1));
    await focus(Math.min(i, own.waypoints.length - 1), ["name"]);
  }

  async function focus(row: number, buttons: string[]) {
    await tick();
    const found = buttons.map((name) =>
      section?.querySelector<HTMLButtonElement>(`[data-row="${row}"] .${name}:enabled`),
    );
    (found.find(Boolean) ?? section?.querySelector("h3"))?.focus();
  }
</script>

<section aria-labelledby="waypoints-title" bind:this={section}>
  <h3 id="waypoints-title" class="heading-sm" tabindex="-1">Waypoints</h3>
  {#if map.isApart}
    <div class="picture">
      <CardMap
        {line}
        height={200}
        numbers={own.waypoints.map(({ position }) => position)}
        marked={marked ? own.waypoints.indexOf(marked) : -1}
      />
      <button type="button" aria-label="Open the map" onclick={map.open}></button>
    </div>
    <p class="meta-small">
      Map <a href="https://www.swisstopo.admin.ch">© swisstopo</a>, route
      <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>
    </p>
  {/if}
  <ol>
    <li class="end">Start: {start.name}</li>
    {#each own.waypoints as waypoint, i (waypoint)}
      <li data-row={i}>
        <button
          type="button"
          class="name"
          aria-expanded={waypoint === marked}
          onclick={() => (marked = waypoint === marked ? null : waypoint)}
        >
          <b>{i + 1}</b>
          <span>{nameOf(i)}</span>
        </button>
        {#if waypoint === marked}
          <button
            type="button"
            class="control up"
            aria-label={`Move ${labelOf(i)} up`}
            disabled={i === 0}
            onclick={() => move(i, i - 1)}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
          </button>
          <button
            type="button"
            class="control down"
            aria-label={`Move ${labelOf(i)} down`}
            disabled={i === own.waypoints.length - 1}
            onclick={() => move(i, i + 1)}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14m-6-6 6 6 6-6" /></svg>
          </button>
          <button
            type="button"
            class="control remove"
            aria-label={`Remove ${labelOf(i)}`}
            onclick={() => remove(i)}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
          </button>
        {/if}
      </li>
    {/each}
    <li class="end">{own.end ? `End: ${own.end.name}` : `Back to ${start.name}`}</li>
  </ol>
  <PlaceField id="waypoint" label="Add a waypoint" onchoose={add} />
  <p class="meta-small">You can also drag the numbers on the map.</p>
  <p class="meta-small" role="status">{problem ? "" : said}</p>
</section>

<style>
  section {
    display: grid;
    gap: var(--space-3);
  }

  h3 {
    outline: none;
  }

  ol {
    display: grid;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-2) 0;
    border-bottom: 1px solid var(--hairline);
    font: var(--text-meta);
  }

  .end {
    min-height: var(--control-height);
    color: var(--ink-muted);
    overflow-wrap: anywhere;
  }

  .name {
    display: flex;
    flex: 1;
    gap: var(--space-2);
    align-items: center;
    min-width: 0;
    min-height: var(--control-height);
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-align: left;
    overflow-wrap: anywhere;
    cursor: pointer;
  }

  .name span {
    min-width: 0;
    line-height: 1.4;
  }

  /* As high as the buttons, so that no name moves the rows below when it arrives. */
  [aria-expanded="true"] span {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
  }

  /* As on the maps. */
  b {
    display: grid;
    flex: none;
    place-items: center;
    width: 1.75rem;
    height: 1.75rem;
    border: 1.5px solid var(--ink);
    border-radius: 50%;
    font: var(--text-label);
    font-weight: 600;
  }

  [aria-expanded="true"] b {
    background: var(--ink);
    color: var(--canvas);
  }

  /* There, the browser replaces the background. */
  @media (forced-colors: active) {
    [aria-expanded="true"] b {
      border-width: 4px;
    }
  }

  .picture {
    position: relative;
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  /* Over the map and not around it, as its numbers are no name for a button. */
  .picture button {
    position: absolute;
    inset: 0;
    border: 0;
    border-radius: var(--radius);
    background: none;
    cursor: pointer;
  }

  li .control {
    display: grid;
    place-items: center;
    width: var(--control-height);
    padding: 0;
  }

  button:disabled {
    border-color: var(--hairline);
    color: var(--ink-muted);
    cursor: default;
  }

  svg {
    width: 1.25rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  button:disabled svg {
    opacity: 0.4;
  }

  p {
    color: var(--ink-muted);
  }
</style>
