<script lang="ts">
  import { untrack } from "svelte";
  import { type RadarImage, radarNow } from "./api";
  import { clock } from "./weather";

  let { image = $bindable() }: { image: RadarImage | null } = $props();

  const REFRESH = 5 * 60_000;
  const OLD_AFTER = 20 * 60_000; // QR18
  const GONE_AFTER = 60 * 60_000; // After that, it says nothing about now.

  let isOn = $state(false);
  let isMissing = $state(false);
  let now = $state(Date.now());
  // The clock of the phone can be wrong.
  const isOld = $derived(
    image !== null && (image.is_old || now - Date.parse(image.measured) > OLD_AFTER),
  );

  let asked = 0;

  async function load() {
    if (document.hidden) return;
    if (image) dropOld(); // The page may have slept for hours, and the network can be slow.
    asked = Date.now();
    let next: RadarImage | null = null;
    try {
      next = await radarNow();
    } catch {
      next = image; // The one before is still right for a while, with its time.
    }
    if (!isOn) return;
    image = next;
    dropOld();
  }

  function dropOld() {
    now = Date.now();
    if (image && now - Date.parse(image.measured) > GONE_AFTER) image = null;
    isMissing = !image;
  }

  $effect(() => {
    if (!isOn) return;
    untrack(() => void load()); // Otherwise each new image would start this again.
    const timer = setInterval(() => {
      dropOld(); // Also while nothing new arrives.
      if (Date.now() - asked >= REFRESH) void load();
    }, 60_000);
    return () => clearInterval(timer);
  });

  function toggle() {
    isOn = !isOn;
    isMissing = false;
    image = null;
  }
</script>

<svelte:document onvisibilitychange={() => isOn && load()} />

<div class="radar">
  <button type="button" class="control" aria-pressed={isOn} onclick={toggle}>
    {isOn ? "Hide rain radar" : "Show rain radar"}
  </button>
  <div class="meta-small" role="status">
    {#if isMissing}
      The rain radar isn't available right now.
    {:else if image}
      <strong>{isOld ? "Old radar image, measured" : "Measured"} {clock(image.measured)}.</strong>
      Rain in mm/h, by <a href="https://www.meteoswiss.admin.ch">MeteoSwiss</a>:
    {:else if isOn}
      Loading the rain radar…
    {/if}
  </div>
  {#if image}
    <ul class="label">
      {#each image.steps as { from, colour } (from)}
        <li><i style:background={colour}></i>{from}</li>
      {/each}
      <li><i class="missing"></i>No data</li>
    </ul>
  {/if}
</div>

<style>
  .radar {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-3);
    align-items: center;
    padding: var(--space-3) var(--gutter);
    border-top: 1px solid var(--hairline);
  }

  [role="status"] {
    flex: 1 1 12rem;
  }

  [role="status"]:empty {
    display: none;
  }

  ul {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-3);
    margin: 0;
    padding: 0;
    list-style: none;
    font-variant-numeric: tabular-nums;
  }

  li {
    display: flex;
    gap: 0.25rem;
    align-items: center;
  }

  i {
    width: 1.25rem;
    height: 1rem;
    border: 1px solid var(--border);
  }

  .missing {
    background: repeating-linear-gradient(135deg, var(--border) 0 2px, transparent 2px 5px);
  }
</style>
