<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Loop } from "./api";
  import Confirm from "./Confirm.svelte";
  import { fileName, gpx, save } from "./gpx";

  let {
    loop,
    date,
    way,
    isFromLoop,
    isMain = false,
    children,
  }: {
    loop: Loop;
    date: string;
    /** From where to where, for the description in the file. */
    way: string;
    isFromLoop: boolean;
    /** Whether nothing on the screen is more important. */
    isMain?: boolean;
    /** In place of the button. */
    children?: Snippet<[() => void]>;
  } = $props();

  const saveFile = () => save(fileName(loop, date), gpx(loop, way, isFromLoop));
</script>

<Confirm {loop} verb="save">
  {#snippet children(ask)}
    {#if children}{@render children(() => ask(saveFile))}{:else}
      <button
        type="button"
        aria-label={isMain ? null : "Save GPX file"}
        class={isMain ? "primary" : "control"}
        onclick={() => ask(saveFile)}
      >
        {isMain ? "Save as GPX" : "GPX file"}
      </button>
    {/if}
  {/snippet}
</Confirm>
