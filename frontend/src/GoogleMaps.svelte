<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Loop, Roads } from "./api";
  import Confirm from "./Confirm.svelte";
  import { toGoogleMaps } from "./google";
  import type { Warning } from "./warnings";

  let {
    loop,
    roads,
    meeting = null,
    canShare = true,
    about = [],
    children,
  }: {
    /** null while it isn't ready. */
    loop: Loop | null;
    roads: Roads;
    /** Where the ride starts, if that isn't the rider's own start. */
    meeting?: string | null;
    /** Whether the rider can choose a meeting point on this screen. */
    canShare?: boolean;
    /** What else to confirm, because the screen doesn't show it. */
    about?: Warning[];
    /** In place of the button. */
    children?: Snippet<[() => void]>;
  } = $props();

  const notice = $derived<Warning[]>([
    ...about,
    {
      title: "Google gets this route",
      text: meeting
        ? `It starts at the meeting point, ${meeting}. Your own start isn't included. Google also gets your IP address.`
        : `Your start location and the place where the ride ends are included, so Google can guess where you live, or where you are now.${canShare ? " To leave your start out, choose a meeting point under “Share” first." : ""} Google also gets your IP address.`,
    },
    {
      title: "Google may choose other roads",
      text: "It gets the start, the end, up to nine places between them, and whether you avoid motorways or tolls. The warnings and the weather here don't cover other roads.",
    },
  ]);

  const openMaps = () => window.open(toGoogleMaps(loop!, roads), "_blank", "noopener,noreferrer");
</script>

<Confirm {loop} verb="open" where="in Google Maps" {notice}>
  {#snippet children(ask)}
    {#if children}{@render children(() => ask(openMaps))}{:else}
      <button type="button" class="control" disabled={!loop} onclick={() => ask(openMaps)}>
        Google Maps
      </button>
    {/if}
  {/snippet}
</Confirm>
