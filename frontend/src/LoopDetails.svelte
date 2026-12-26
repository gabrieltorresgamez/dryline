<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Loop } from "./api";
  import { isLink, longDate } from "./format";
  import Disruptions from "./Disruptions.svelte";
  import Stops from "./Stops.svelte";
  import Warning from "./Warning.svelte";
  import { warnings } from "./warnings";

  let {
    loop,
    isSelected = true,
    children,
  }: { loop: Loop; isSelected?: boolean; children: Snippet } = $props();

  const known = $derived(loop.passes.filter((pass) => pass.status !== "unknown" && pass.source));
</script>

{#if isSelected && loop.description}
  <p>{loop.description}</p>
{/if}
{#each warnings(loop) as warning (warning.title)}
  <Warning title={warning.title}>{warning.text}</Warning>
{/each}
{#if isSelected}
  {#each known as pass (pass.name)}
    <p class="meta-small">
      {pass.name}: {pass.status}, as of {longDate(pass.date!)}, {#if isLink(pass.source)}<a
          href={pass.source}
        >
          source
        </a>{:else}reported by the Federal Roads Office{/if}.
    </p>
  {/each}
  <Disruptions {loop} />
  <Stops {loop} />
  {@render children()}
{/if}

<style>
  p {
    font: var(--text-meta);
  }
</style>
