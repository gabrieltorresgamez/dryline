<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Loop } from "./api";
  import { isLink, longDate } from "./format";
  import ForecastScore from "./ForecastScore.svelte";
  import Disruptions from "./Disruptions.svelte";
  import Stops from "./Stops.svelte";
  import Take from "./Take.svelte";
  import Warning from "./Warning.svelte";
  import { warnings } from "./warnings";

  let {
    loop,
    children,
    showsStops = $bindable(false),
    isSimple,
  }: { loop: Loop; children?: Snippet; showsStops?: boolean; isSimple: boolean } = $props();

  const dangers = $derived(warnings(loop));
  const known = $derived(loop.passes.filter((pass) => pass.status !== "unknown" && pass.source));
</script>

{#if loop.description}
  <p>{loop.description}</p>
{/if}
{#if dangers.length}
  <div>
    {#each dangers as warning (warning.title)}
      <Warning title={warning.title}>{warning.text}</Warning>
    {/each}
  </div>
{/if}
<Take {loop} />
{@render children?.()}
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
<Disruptions {loop} {isSimple} />
<Stops {loop} {isSimple} bind:isOpen={showsStops} />

<style>
  p {
    font: var(--text-meta);
  }
</style>
