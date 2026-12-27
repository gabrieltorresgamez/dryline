<script lang="ts">
  import type { Snippet } from "svelte";
  import WarningIcon from "./WarningIcon.svelte";
  import { levelOf, type Title } from "./warnings";

  let { title, children, action }: { title: Title; children: Snippet; action?: Snippet } = $props();
</script>

<div class={["warning", "meta-small", levelOf(title)]}>
  <WarningIcon level={levelOf(title)} />
  <div class="text">
    <p><strong>{title}.</strong> {@render children()}</p>
    {@render action?.()}
  </div>
</div>

<style>
  /* Unlike anything that can be tapped. */
  .warning {
    position: relative;
    display: flex;
    gap: var(--space-3);
    padding: var(--space-3) var(--space-4);
    border-left: 4px solid var(--caution-line);
    background: var(--caution);
  }

  .danger {
    border-color: var(--danger-line);
    background: var(--danger);
  }

  /* The orange of the ring is too weak on yellow. */
  .warning :global(:focus-visible) {
    outline-color: var(--ink);
  }

  .text {
    display: grid;
    flex: 1;
    gap: var(--space-3);
    justify-items: start;
    min-width: 0;
  }
</style>
