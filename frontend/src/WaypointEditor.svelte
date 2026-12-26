<script lang="ts">
  import { tick } from "svelte";
  import type { Start, Waypoint } from "./api";
  import { insert, MAX_STOPS, type Own } from "./own";
  import PlaceField from "./PlaceField.svelte";

  let {
    own,
    start,
    problem,
    onchange,
    listen,
  }: {
    own: Own;
    start: Start;
    /** Why the last change was taken back. */
    problem: string;
    onchange: (waypoints: Waypoint[]) => void;
    /** Who gets the next place that the rider taps on the map. */
    listen: (listener: ((place: Start) => string | void) | null) => void;
  } = $props();

  let said = $state("");
  let section = $state<HTMLElement>();

  const nameOf = (i: number) => own.waypoints[i]!.name || `Waypoint ${i + 1}`;

  /** Several can have the same name. */
  const labelOf = (i: number) =>
    `waypoint ${i + 1}${own.waypoints[i]!.name && `, ${own.waypoints[i]!.name}`}`;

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
    listen(add);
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
    await focus(Math.min(i, own.waypoints.length - 1), ["remove"]);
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
  <ol>
    <li class="end">Start: {start.name}</li>
    {#each own.waypoints as waypoint, i (waypoint)}
      <li data-row={i}>
        <span class="name"><b>{i + 1}</b> {nameOf(i)}</span>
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
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  b {
    display: inline-block;
    min-width: 1.5rem;
    font-variant-numeric: tabular-nums;
  }

  li button {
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
