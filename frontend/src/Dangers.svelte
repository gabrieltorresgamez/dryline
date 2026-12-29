<script lang="ts">
  import type { Loop } from "./api";
  import WarningIcon from "./WarningIcon.svelte";
  import { levelOf, onCard } from "./warnings";

  let { loop }: { loop: Loop } = $props();

  const MOST = 3; // The ride itself, and the question before it is saved, name all of them.
  const { shown, more } = $derived(onCard(loop, MOST));
</script>

<!-- Spans, because this is inside a button or a label. -->
{#if shown.length}
  <span class="dangers label">
    {#each shown as { title, name } (title)}
      <span class={levelOf(title)}>
        <WarningIcon level={levelOf(title)} />
        {name}
      </span>
    {/each}
    {#if more}
      <span class="rest">+{more} more</span>
    {/if}
  </span>
{/if}

<style>
  .dangers {
    --icon: 1.25rem;
    display: flex;
    flex-wrap: wrap;
    gap: 0.375rem;
  }

  .dangers > span {
    position: relative;
    display: flex;
    gap: 0.25rem;
    align-items: center;
    min-width: 0;
    padding: 0.125rem var(--space-2) 0.125rem 0.25rem;
    border: 1px solid var(--caution-line);
    border-radius: var(--radius-sm);
    background: var(--caution);
    font-weight: 600;
  }

  .dangers > .danger {
    border-color: var(--danger-line);
    background: var(--danger);
  }

  .dangers > .rest {
    padding-left: var(--space-2);
    border-color: var(--border);
    background: var(--canvas);
  }
</style>
