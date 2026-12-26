<script lang="ts">
  import type { Snippet } from "svelte";

  let { title, children, action }: { title: string; children: Snippet; action?: Snippet } =
    $props();
</script>

<div class="meta-small">
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M12 4 2.5 20h19L12 4Zm0 6v5m0 2v1" />
  </svg>
  <p><strong>{title}.</strong> {@render children()}</p>
  {@render action?.()}
</div>

<style>
  /* Unlike anything that can be tapped. */
  div {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
    padding: var(--space-3) var(--space-4);
    border-left: 4px solid var(--border);
    background: var(--canvas-soft);
  }

  p {
    flex: 1;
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
