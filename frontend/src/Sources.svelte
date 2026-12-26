<script lang="ts">
  import type { Suggestions } from "./api";
  import Warning from "./Warning.svelte";
  import { dayAndClock } from "./weather";

  let { found }: { found: Suggestions } = $props();

  const fetched = $derived(found.loops.flatMap((loop) => loop.forecast.fetched ?? []).sort());
</script>

{#if found.loops.length}
  {#if fetched.length}
    <p>
      <a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a>, from
      <a href="https://www.meteoswiss.admin.ch">MeteoSwiss</a> models (<a
        href="https://creativecommons.org/licenses/by/4.0/"
      >
        CC BY 4.0
      </a>), fetched on {dayAndClock(fetched[0]!)}. A forecast can be wrong, and more so for later
      days.
    </p>
  {/if}
  <p>Dryline only knows the passes named here. Check any others on your way yourself.</p>
{/if}
{#if found.closures_checked}
  {#if found.closures_old}
    <Warning title="Old list of closed roads">
      A road on your way can have been closed since then.
    </Warning>
  {/if}
  <p>
    Closed roads checked on {dayAndClock(found.closures_checked)}. The list is incomplete. Data
    source: Federal Roads Office (FEDRO) Traffic Data Platform (TDP).
  </p>
{:else if found.available}
  <p>The list of closed roads isn't available right now, so a road on your way can be closed.</p>
{/if}

<style>
  p {
    font: var(--text-meta);
  }
</style>
