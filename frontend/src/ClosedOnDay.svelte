<script lang="ts">
  import type { PassStatus, Position } from "./api";
  import { nearest } from "./ClosedNear.svelte";
  import { isLink, longDate } from "./format";
  import Warning from "./Warning.svelte";

  let {
    passes,
    start,
    busy,
    onday,
  }: {
    passes: PassStatus[];
    start: Position;
    busy: boolean;
    onday: (day: string) => void;
  } = $props();

  const near = $derived(
    nearest(
      passes.filter((pass) => pass.ban),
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
  const dayOf = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString("en-GB", {
      weekday: "long",
      day: "numeric",
      month: "long",
    });
</script>

{#if near.length}
  <Warning title="Closed on this day">
    Motorcycles aren't allowed here at certain times, so the rides avoid it. The names lead to the
    sources.
    {#snippet action()}
      <ul>
        {#each near as { name, date, source, ban } (name)}
          <li>
            {#if isLink(source)}<a href={source} aria-label="{name}, source">{name}</a>{:else}<b>
                {name}
              </b>{/if}: {ban!.when}, as of {longDate(date!)}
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
          Show {dayOf(next)} instead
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
