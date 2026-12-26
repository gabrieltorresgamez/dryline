<script lang="ts">
  import type { Loop } from "./api";

  let { loop }: { loop: Loop } = $props();

  /** The rest of a ride that has begun is neither. */
  const origin = $derived(
    loop.isGenerated ? "Generated" : loop.id.startsWith("rest") ? "" : "Curated",
  );
</script>

<!-- Spans, because this can be inside a button. -->
{#if origin || loop.draft}
  <span class="tags label">
    {#if origin}<span>{origin}</span>{/if}
    {#if loop.draft}<span>Draft</span>{/if}
  </span>
{/if}

<style>
  .tags {
    display: flex;
    gap: var(--space-2);
  }

  .tags span {
    padding: 0.125rem var(--space-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }
</style>
