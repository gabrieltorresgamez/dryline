<script lang="ts">
  import type { Loop, Suggestions } from "./api";
  import { swissDate } from "./format";
  import Warning from "./Warning.svelte";
  import { clock, dayAndClock } from "./weather";

  let {
    found,
    loops,
  }: {
    found: Suggestions;
    /** Those on the screen. The oldest forecast counts. */
    loops: Loop[];
  } = $props();

  const fetched = $derived(loops.flatMap((loop) => loop.forecast.fetched ?? []).sort()[0]);
  const checked = $derived(loops.flatMap((loop) => loop.forecast.checked ?? []).sort()[0]);

  const isMissing = $derived(!found.closures_checked && found.available);

  const when = (iso: string) =>
    swissDate(Date.parse(iso)) === swissDate() ? clock(iso) : dayAndClock(iso);
</script>

{#if found.closures_checked && found.closures_old}
  <Warning title="Old list of closed roads">
    It is from {dayAndClock(found.closures_checked)}. A road on your way can have been closed since
    then.
  </Warning>
{:else if isMissing}
  <Warning title="No list of closed roads">
    It isn't available right now, so a road on your way can be closed.
  </Warning>
{/if}
{#if loops.length}
  <p class="meta-small">
    {#if fetched}
      Forecast {when(fetched)}{checked && when(checked) !== when(fetched)
        ? `, still the newest at ${when(checked)}`
        : ""} (<a href="https://open-meteo.com/">Open-Meteo</a>)
    {:else}No forecast{/if}
    {#if found.closures_checked}· Closures {when(found.closures_checked)}
    {:else if !isMissing}· Closures unknown{/if}
  </p>
{/if}

<style>
  p {
    color: var(--ink-muted);
    font-variant-numeric: tabular-nums;
  }
</style>
