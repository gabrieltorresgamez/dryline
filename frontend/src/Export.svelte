<script lang="ts">
  import { tick } from "svelte";
  import type { Loop, Ride } from "./api";
  import { fileName, gpx, save } from "./gpx";
  import Warning from "./Warning.svelte";
  import { warnings } from "./warnings";

  let { loop, ride }: { loop: Loop; ride: Ride } = $props();

  let dialog = $state<HTMLDialogElement>();
  let asking = $state(false);
  const toConfirm = $derived(warnings(loop));

  async function start() {
    if (!toConfirm.length) return download();
    asking = true;
    await tick(); // The browser moves the focus to a button inside.
    dialog?.showModal();
  }

  function download() {
    dialog?.close();
    save(fileName(loop, ride.date), gpx(loop, ride.start.name));
  }
</script>

<button type="button" class="primary" onclick={start}>Save as GPX</button>

<dialog
  bind:this={dialog}
  aria-labelledby="confirm-title"
  aria-describedby="confirm-warnings"
  onclose={() => (asking = dialog?.open ?? false)}
>
  {#if asking}
    <div class="content">
      <h2 id="confirm-title">Before you save this ride</h2>
      <div id="confirm-warnings" class="warnings">
        {#each toConfirm as warning (warning.title)}
          <Warning title={warning.title}>{warning.text}</Warning>
        {/each}
      </div>
      <div class="actions">
        <button type="button" class="control" onclick={() => dialog?.close()}>Cancel</button>
        <button type="button" class="primary" onclick={download}>I understand, save it</button>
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
    background: var(--canvas);
    color: var(--ink);
  }

  dialog::backdrop {
    background: rgb(32 21 21 / 60%);
  }

  .warnings {
    display: grid;
    gap: var(--space-4);
  }

  .content {
    display: grid;
    gap: var(--space-4);
    padding: var(--space-6) var(--space-5);
  }

  h2 {
    font: var(--text-title);
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: var(--space-3);
  }
</style>
