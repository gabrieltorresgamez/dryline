<script module lang="ts">
  import type { Suggestions } from "./api";

  /** Whether the warning below says it. */
  export const isListMissing = (found: Suggestions) => !found.closures_checked && !!found.available;
</script>

<script lang="ts">
  import Warning from "./Warning.svelte";
  import { dayAndClock } from "./weather";

  let { found }: { found: Suggestions } = $props();
</script>

{#if found.closures_checked && found.closures_old}
  <Warning title="Old list of closed roads">
    It is from {dayAndClock(found.closures_checked)}. A road on your way can have been closed since
    then.
  </Warning>
{:else if isListMissing(found)}
  <Warning title="No list of closed roads">
    It isn't available right now, so a road on your way can be closed.
  </Warning>
{/if}
