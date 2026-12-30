<script module lang="ts">
  import type { PassStatus, Position } from "./api";

  const REACH_KM = 40;
  /** The nearest first. */
  export const nearest = (passes: PassStatus[], start: Position) =>
    passes
      .map((pass) => ({
        ...pass,
        away: Math.hypot((pass.lon! - start[0]) * 76, (pass.lat! - start[1]) * 111),
      }))
      .filter(({ away }) => away <= REACH_KM)
      .sort((a, b) => a.away - b.away);
</script>

<script lang="ts">
  import { isLink, longDate } from "./format";
  import Warning from "./Warning.svelte";

  let {
    passes,
    start,
    busy,
    onplan,
  }: {
    passes: PassStatus[];
    start: Position;
    busy: boolean;
    onplan: () => void;
  } = $props();

  const near = $derived(
    nearest(
      passes.filter((pass) => pass.status === "closed"),
      start,
    ),
  );
</script>

{#if near.length}
  <Warning title="Closed near you">
    Rides over these passes are left out. The names lead to the sources.
    {#snippet action()}
      <ul>
        {#each near as { name, date, source } (name)}
          <li>
            {#if isLink(source)}<a href={source} aria-label="{name}, source">{name}</a>{:else}<b>
                {name}
              </b>{/if}, as of {longDate(date!)}
          </li>
        {/each}
      </ul>
      <button id="plan-closed" type="button" class="control" disabled={busy} onclick={onplan}>
        Plan with closed passes
      </button>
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
