<script lang="ts">
  import type { Loop, Suggestions } from "./api";
  import { swissDate } from "./format";
  import Warning from "./Warning.svelte";
  import { clock, dayAndClock } from "./weather";

  let {
    found,
    loop = null,
  }: {
    found: Suggestions;
    /** The ride on the screen, to say how new everything is. A list only gets the warnings. */
    loop?: Loop | null;
  } = $props();

  const when = (iso: string) =>
    swissDate(Date.parse(iso)) === swissDate() ? clock(iso) : dayAndClock(iso);
</script>

{#if found.closures_checked && found.closures_old}
  <Warning title="Old list of closed roads">
    It is from {dayAndClock(found.closures_checked)}. A road on your way can have been closed since
    then.
  </Warning>
{:else if !found.closures_checked && found.available}
  <Warning title="No list of closed roads">
    It isn't available right now, so a road on your way can be closed.
  </Warning>
{/if}
{#if loop}
  <p class="meta-small">
    {#if loop.forecast.fetched}
      Forecast {when(loop.forecast.fetched)} (<a href="https://open-meteo.com/">Open-Meteo</a>)
    {:else}No forecast{/if}
    · {found.closures_checked ? `Closures ${when(found.closures_checked)}` : "Closures unknown"}
  </p>
{/if}

<style>
  p {
    color: var(--ink-muted);
    font-variant-numeric: tabular-nums;
  }
</style>
