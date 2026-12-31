<script lang="ts">
  import { tick, type Snippet } from "svelte";
  import type { Loop } from "./api";
  import Warning from "./Warning.svelte";
  import { byUrgency, type Warning as Notice, warnings } from "./warnings";

  let {
    loop,
    verb,
    where = "",
    notice = [],
    children,
  }: {
    loop: Loop | null;
    /** What happens to the ride, such as "save". */
    verb: string;
    where?: string;
    /** What to confirm in any case. */
    notice?: Notice[];
    children: Snippet<[(action: () => void) => void]>;
  } = $props();

  let dialog = $state<HTMLDialogElement>();
  let asking = $state(false);
  let toConfirm = $state<Notice[]>([]);
  let title = $state<HTMLElement>();
  let action: () => void;

  /** Runs the action at once if there is nothing to warn about, otherwise after a yes (QR19). */
  async function ask(wanted: () => void) {
    if (!loop) return;
    action = wanted;
    toConfirm = byUrgency([...notice, ...warnings(loop)]);
    if (!toConfirm.length) return action();
    asking = true;
    await tick();
    dialog?.showModal();
    title?.focus(); // Not a button at the end, which would scroll past the warnings.
  }

  function confirm() {
    const now = byUrgency([...notice, ...(loop ? warnings(loop) : [])]);
    const isNew = now.some(({ title }) => !toConfirm.some((one) => one.title === title));
    toConfirm = now; // The forecast can get old while the question is open.
    if (isNew) return title?.focus();
    dialog?.close();
    action();
  }
</script>

{@render children(ask)}

<dialog
  bind:this={dialog}
  aria-labelledby="{verb}-title"
  aria-describedby="{verb}-warnings"
  onclose={() => (asking = dialog?.open ?? false)}
>
  {#if asking}
    <div class="content">
      <h2 id="{verb}-title" tabindex="-1" bind:this={title}>Before you {verb} this ride {where}</h2>
      <div id="{verb}-warnings" class="warnings">
        {#each toConfirm as warning (warning.title)}
          <Warning title={warning.title}>{warning.text}</Warning>
        {/each}
      </div>
      <div class="actions">
        <button type="button" class="control" onclick={() => dialog?.close()}>Cancel</button>
        <button type="button" class="primary" onclick={confirm}>I understand, {verb} it</button>
      </div>
    </div>
  {/if}
</dialog>

<style>
  dialog {
    width: min(30rem, calc(100vw - 2 * var(--gutter)));
    max-height: calc(100dvh - 2 * var(--gutter));
    padding: 0;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--surface-raised);
    box-shadow: var(--elevation-3);
    color: var(--ink);
  }

  dialog::backdrop {
    background: var(--backdrop);
  }

  /* Only when it opens. It closes at once. */
  dialog[open],
  dialog[open]::backdrop {
    transition:
      opacity 200ms var(--ease-out),
      scale 200ms var(--ease-out);

    @starting-style {
      opacity: 0;
    }
  }

  dialog[open] {
    @starting-style {
      scale: 0.98;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    dialog[open] {
      transition-property: opacity;
    }
  }

  .warnings {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-3);
  }

  .content {
    display: grid;
    grid-template-columns: minmax(0, 1fr); /* Otherwise a large button would widen it. */
    gap: var(--space-4);
    padding: var(--space-6) min(var(--space-5), 6.25vw);
  }

  h2 {
    overflow-wrap: anywhere;
    font: var(--text-title);
    outline: none;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
  }

  /* As wide as the row, and never wider with large text. */
  .actions > button {
    flex: 1 0 auto;
    max-width: 100%;
    padding-inline: min(var(--space-5), 2.5vw);
    overflow-wrap: anywhere;
  }
</style>
