<script lang="ts">
  import { MEASURE } from "./format";

  let { text }: { text: string } = $props();
</script>

<!-- Only the numbers with their units are monospaced. The words between them aren't. -->
{#each text.split(MEASURE) as part, i (i)}{#if i % 2}<span class="data">
      {part}
    </span>{:else}{part}{/if}{/each}
