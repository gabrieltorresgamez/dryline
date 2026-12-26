<script lang="ts">
  import type { Snippet } from "svelte";

  let { title, children }: { title: string; children: Snippet } = $props();
</script>

<div class="meta-small">
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 4 2.5 20h19L12 4Zm0 6v5m0 2v1" />
  </svg>
  <p><strong>{title}.</strong> {@render children()}</p>
</div>

<style>
  div {
    display: flex;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }

  svg {
    flex: none;
    width: 1.5rem;
    height: 1.5rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
    stroke-linejoin: round;
  }
</style>
