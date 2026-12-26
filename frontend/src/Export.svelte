<script lang="ts">
  import type { Loop } from "./api";
  import Confirm from "./Confirm.svelte";
  import { fileName, gpx, save } from "./gpx";

  let {
    loop,
    date,
    way,
    isFromLoop,
  }: {
    loop: Loop;
    date: string;
    /** From where to where, for the description in the file. */
    way: string;
    isFromLoop: boolean;
  } = $props();
</script>

<Confirm {loop} verb="save">
  {#snippet children(ask)}
    <button
      type="button"
      class="primary"
      onclick={() => ask(() => save(fileName(loop, date), gpx(loop, way, isFromLoop)))}
    >
      Save as GPX
    </button>
  {/snippet}
</Confirm>
