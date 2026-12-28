<script lang="ts">
  import type { Level } from "./warnings";

  let { level }: { level: Level } = $props();
</script>

<!-- Two shapes, so that nobody has to rely on the colour (QR6). -->
<svg viewBox="0 0 24 24" aria-hidden="true" class={level}>
  {#if level === "danger"}
    <path d="M8 2.5h8L21.5 8v8L16 21.5H8L2.5 16V8Z" />
    <path class="mark" d="M12 7v6.5m0 2.5v1.5" />
  {:else}
    <path d="M12 4 2.5 20h19L12 4Zm0 6v5m0 2v1" />
  {/if}
</svg>
{#if level === "danger"}<span class="hidden">Danger: </span>{/if}

<style>
  svg {
    flex: none;
    width: var(--icon, 1.5rem);
    height: var(--icon, 1.5rem);
    fill: none;
    stroke: var(--caution-line);
    stroke-width: 1.5;
    stroke-linejoin: round;
  }

  .danger {
    fill: var(--danger-line);
    stroke: none;
  }

  .mark {
    stroke: var(--danger);
    stroke-width: 2.25;
  }
</style>
