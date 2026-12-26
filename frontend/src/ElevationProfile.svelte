<script lang="ts">
  import type { Loop } from "./api";
  import { heightProfile, type Height } from "./swisstopo";

  let { loop, onheights }: { loop: Loop; onheights: (loop: Loop, heights: Height[]) => void } =
    $props();

  let heights = $state.raw<Height[]>([]);
  let missing = $state(false);

  $effect(() => {
    const current = new AbortController();
    heights = loop.heights ?? [];
    missing = false;
    if (loop.heights) return; // From this device
    heightProfile(loop.line, AbortSignal.any([current.signal, AbortSignal.timeout(15000)]))
      .then((found) => {
        if (current.signal.aborted) return;
        heights = found;
        onheights(loop, found);
      })
      .catch(() => {
        if (!current.signal.aborted) missing = true;
      });
    return () => current.abort();
  });

  const WIDTH = 1000;
  const HEIGHT = 100;
  const top = $derived(Math.max(...heights.map((point) => point.height)));
  const bottom = $derived(Math.min(...heights.map((point) => point.height)));
  const length = $derived(heights.at(-1)?.distance ?? 1);
  const line = $derived(
    heights
      .map(({ distance, height }) => {
        const x = (distance / length) * WIDTH;
        const y = HEIGHT - ((height - bottom) / Math.max(top - bottom, 1)) * HEIGHT;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" "),
  );
</script>

<section aria-labelledby="profile-title">
  <h2 id="profile-title" class="label">Elevation</h2>
  {#if missing}
    <p class="meta-small" role="status">
      The elevation profile isn't available right now. The loop itself isn't affected.
    </p>
  {:else if heights.length}
    <div class="chart">
      <div class="axis label">
        <span>{Math.round(top)} m</span><span>{Math.round(bottom)} m</span>
      </div>
      <svg
        viewBox="0 0 {WIDTH} {HEIGHT}"
        preserveAspectRatio="none"
        role="img"
        aria-label="From {Math.round(bottom)} to {Math.round(top)} metres above sea level"
      >
        <polygon points="0,{HEIGHT} {line} {WIDTH},{HEIGHT}" />
        <polyline points={line} />
      </svg>
      <div class="distance label">
        <span>0 km</span><span>{Math.round(loop.metres / 1000)} km</span>
      </div>
    </div>
  {:else}
    <p class="meta-small" role="status">Loading the elevation…</p>
  {/if}
</section>

<style>
  section {
    height: 9.5rem;
    padding: var(--space-3) var(--gutter);
  }

  h2 {
    margin-bottom: var(--space-2);
  }

  p,
  .label {
    color: var(--ink-muted);
  }

  .chart {
    display: grid;
    grid-template-columns: var(--chart-axis) 1fr;
    gap: var(--space-2);
  }

  .axis,
  .distance {
    display: flex;
    justify-content: space-between;
    font-variant-numeric: tabular-nums;
  }

  .axis {
    flex-direction: column;
    text-align: right;
  }

  .distance {
    grid-column: 2;
  }

  svg {
    width: 100%;
    height: 5rem;
    border-bottom: 1px solid var(--border);
    overflow: visible;
  }

  polygon {
    fill: var(--canvas-soft);
  }

  polyline {
    fill: none;
    stroke: var(--ink);
    stroke-width: 1.5;
    stroke-linejoin: round;
    vector-effect: non-scaling-stroke;
  }
</style>
