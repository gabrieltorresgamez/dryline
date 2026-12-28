<script lang="ts">
  import type { Loop } from "./api";
  import Confirm from "./Confirm.svelte";
  import { fileName, gpx, save } from "./gpx";

  let {
    loop,
    date,
    way,
    isFromLoop,
    isMain = false,
  }: {
    loop: Loop;
    date: string;
    /** From where to where, for the description in the file. */
    way: string;
    isFromLoop: boolean;
    /** Whether nothing on the screen is more important. */
    isMain?: boolean;
  } = $props();
</script>

<Confirm {loop} verb="save">
  {#snippet children(ask)}
    <button
      type="button"
      aria-label={isMain ? null : "Save GPX file"}
      class={isMain ? "primary" : "control"}
      onclick={() => ask(() => save(fileName(loop, date), gpx(loop, way, isFromLoop)))}
    >
      {isMain ? "Save as GPX" : "GPX file"}
    </button>
  {/snippet}
</Confirm>
