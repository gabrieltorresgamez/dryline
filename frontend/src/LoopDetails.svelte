<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Loop, Suggestions } from "./api";
  import ClosedRoads from "./ClosedRoads.svelte";
  import { isLink, longDate } from "./format";
  import ForecastScore from "./ForecastScore.svelte";
  import Disruptions from "./Disruptions.svelte";
  import Stops from "./Stops.svelte";
  import Take from "./Take.svelte";
  import Warning from "./Warning.svelte";
  import { warnings } from "./warnings";

  let {
    found,
    loop,
    children,
    isSimple,
  }: {
    /** What the ride comes from. It says how old the list of closed roads is. */
    found: Suggestions;
    loop: Loop;
    children?: Snippet;
    isSimple: boolean;
  } = $props();

  const dangers = $derived(warnings(loop));
  const banned = $derived(loop.passes.filter((pass) => pass.ban));
  const known = $derived(loop.passes.filter((pass) => pass.status !== "unknown" && pass.source));
</script>

<div class="warnings">
  {#each dangers as warning (warning.title)}
    <Warning title={warning.title}>{warning.text}</Warning>
  {/each}
  <ClosedRoads {found} />
</div>
{@render children?.()}
<Take {loop} />
{#if loop.description}
  <p>{loop.description}</p>
{/if}
{#if !isSimple && loop.forecast.fetched}<ForecastScore />{/if}
{#each known as pass (pass.name)}
  <p class="meta-small">
    {pass.name}: {pass.status}, as of {longDate(pass.date!)}, {#if isLink(pass.source)}<a
        href={pass.source}
      >
        source
      </a>{:else}reported by the Federal Roads Office{/if}.
  </p>
{/each}
{#each [...banned, ...(loop.avoided ?? [])] as { name, ban } (name)}
  <p class="meta-small">
    {ban!.arrival ? name : `This ride goes around the ${name}`}: closed to motorcycles
    {ban!.when}, as of {longDate(ban!.date)}, <a href={ban!.source}>source</a>.
  </p>
{/each}
<Disruptions {loop} {isSimple} />
<Stops {loop} {isSimple} />

<style>
  .warnings {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-3);
  }

  .warnings:not(:has(*)) {
    display: none;
  }

  p {
    font: var(--text-meta);
  }
</style>
