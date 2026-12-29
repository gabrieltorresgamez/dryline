<script lang="ts">
  import type { Loop } from "./api";

  let { loop }: { loop: Loop } = $props();
</script>

<!-- For a ride over chosen passes (FR62). Inside a button, so without paragraphs. -->
{#if loop.missing?.length}
  <span class="meta-small"><b>Without {loop.missing.join(", ")}.</b></span>
{/if}
{#if loop.also?.length}
  <span class="meta-small">Also on the way: {loop.also.join(", ")}.</span>
{/if}
