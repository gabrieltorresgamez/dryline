<script lang="ts">
  import type { Loop } from "./api";
  import { duration, kilometres } from "./format";
  import { outlook } from "./weather";

  let { loop }: { loop: Loop } = $props();
</script>

<p>{outlook(loop)}</p>
<p>
  {loop.break_seconds ? `With ${duration(loop.break_seconds)} of breaks.` : "Without breaks."}
  {#if loop.dead_end_metres}
    {kilometres(loop.dead_end_metres)} there and back on the same road.
  {/if}
</p>

<style>
  p {
    font: var(--text-meta-small);
  }
</style>
