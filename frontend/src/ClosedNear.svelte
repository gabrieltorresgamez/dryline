<script lang="ts">
  import type { PassStatus, Position } from "./api";
  import { isLink, longDate } from "./format";
  import Warning from "./Warning.svelte";

  let { passes, start }: { passes: PassStatus[]; start: Position } = $props();

  const REACH_KM = 40;
  /** The nearest first. */
  const near = $derived(
    passes
      .map((pass) => ({
        ...pass,
        away: Math.hypot((pass.lon! - start[0]) * 76, (pass.lat! - start[1]) * 111),
      }))
      .filter(({ away }) => away <= REACH_KM)
      .sort((a, b) => a.away - b.away),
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
