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
    flex-wrap: wrap; /* With large text, the icon is above the text. */
    gap: var(--space-3);
    padding: var(--space-3) var(--space-4);
    padding-left: calc(var(--space-4) + 4px);
    border-radius: var(--radius);
    /* A border would bend around the corners. */
    background: linear-gradient(var(--caution-line) 0 0) no-repeat 0 / 4px 100% var(--caution);
  }

  .danger {
    background-color: var(--danger);
    background-image: linear-gradient(var(--danger-line) 0 0);
  }

  /* The colours of the system remove the backgrounds. */
  @media (forced-colors: active) {
    .warning {
      padding-left: var(--space-4);
      border-left: 4px solid;
    }
  }

  /* High contrast outlines every surface, also beyond the left stripe. */
  :global([data-theme^="hc"]) .warning {
    outline: 1px solid var(--caution-line);
    outline-offset: -1px;
  }

  :global([data-theme^="hc"]) .danger {
    outline-color: var(--danger-line);
  }

  /* Links stay in ink, because only the level of the warning has a colour. */
  .warning :global(a) {
    color: inherit;
  }

  /* A blue ring would be one more colour in the box. */
  .warning :global(:focus-visible) {
    outline-color: var(--ink);
  }

  .text {
    display: grid;
    flex: 1 1 8rem;
    gap: var(--space-3);
    justify-items: start;
    min-width: 0;
    overflow-wrap: anywhere;
  }
</style>
