<script lang="ts">
  import type { PassStatus, Position } from "./api";
  import { nearest } from "./ClosedNear.svelte";
  import { dayName, longDate } from "./format";
  import Warning from "./Warning.svelte";

  let {
    passes,
    start,
    busy,
    includesClosed,
    onday,
  }: {
    passes: PassStatus[];
    start: Position;
    busy: boolean;
    includesClosed: boolean;
    onday: (day: string) => void;
  } = $props();

  const near = $derived(
    nearest(
      // On another day, those that are closed for everyone would still be avoided.
      passes.filter((pass) => pass.ban && (includesClosed || pass.status !== "closed")),
      start,
    ),
  );
  /** The first one on which at least one of them has no ban. */
  const next = $derived(
    near
      .flatMap(({ ban }) => ban!.next_day ?? [])
      .sort()
      .at(0),
  );
</script>

{#if near.length}
  <Warning title="Closed on this day">
    Motorcycles aren't allowed here at certain times, and the rides avoid it if they can. The names
    lead to the sources.
    {#snippet action()}
      <ul>
        {#each near as { name, ban } (name)}
          <li>
            <a href={ban!.source} aria-label="{name}, source">{name}</a>: {ban!.when}, as of
            {longDate(ban!.date)}
          </li>
        {/each}
      </ul>
      {#if next}
        <button
          id="other-day"
          type="button"
          class="control"
          disabled={busy}
          onclick={() => onday(next)}
        >
          Show {dayName(next)} instead
        </button>
      {/if}
    {/snippet}
  </Warning>
{/if}

<style>
  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }
</style>
