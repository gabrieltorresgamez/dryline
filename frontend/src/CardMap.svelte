<script module lang="ts">
  /** Pictures that were shown before. They don't fade in again. */
  const known = new Set<string>();
</script>

<script lang="ts">
  import type { Position } from "./api";
  import { cardMap, OUTLINE, ROUTE } from "./cardmap";

  let {
    line,
    others = [],
    here = null,
    height = 140,
    numbers = [],
    marked = -1,
  }: {
    line: Position[];
    /** Behind it, in grey. */
    others?: Position[][];
    /** Where the rider is. Then the end is marked instead of the start. */
    here?: Position | null;
    height?: number;
    /** Places with their number. */
    numbers?: Position[];
    /** Which of them stands out. */
    marked?: number;
  } = $props();

  const OTHER = "#605d52"; // As on the large map
  const NEAR = "300px"; // About one card before it comes into sight
  let width = $state(0);
  let isNear = $state(false);
  let missing = $state(""); // The address that failed
  let there = $state(""); // The one that has loaded
  const map = $derived(width ? cardMap(line, width, height, others, here, numbers) : null);

  /** The marked one is drawn last, so that no other one covers it. */
  const order = $derived(
    [...(map?.numbers.entries() ?? [])].sort(([a], [b]) => +(a === marked) - +(b === marked)),
  );

  /** Only the areas that the rider gets to see are asked for. */
  function watch(node: HTMLElement) {
    const observer = new IntersectionObserver(
      (seen) => {
        if (!seen.some((one) => one.isIntersecting)) return;
        isNear = true;
        observer.disconnect();
      },
      { rootMargin: `${NEAR} 0px` },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }
</script>

<!-- Spans, because this is inside a button. -->
<span
  class="map"
  role="img"
  aria-label={here ? "Small map of the way on" : "Small map of the whole ride"}
  style:height="{height}px"
  bind:clientWidth={width}
  {@attach watch}
>
  {#if map}
    {#if isNear && missing !== map.url}
      <!-- Otherwise the old picture stays under the new ride until the next one is there. -->
      {#key map.url}
        <!-- The old picture can still fail when the new one is there already. -->
        <img
          src={map.url}
          alt=""
          class={{ there: there === map.url || known.has(map.url) }}
          onload={(event) => known.add((there = (event.currentTarget as HTMLImageElement).src))}
          onerror={(event) => (missing = (event.currentTarget as HTMLImageElement).src)}
        />
      {/key}
    {/if}
    <svg viewBox="0 0 {width} {height}" aria-hidden="true">
      {#each map.others as points, i (i)}
        <polyline {points} class="other" stroke={OTHER} stroke-width="3" />
      {/each}
      <polyline points={map.points} class="edge" stroke={OUTLINE} stroke-width="6" />
      <polyline points={map.points} stroke={ROUTE} stroke-width="3" />
      {#if map.here}
        <circle cx={map.end[0]} cy={map.end[1]} r="5" fill="#fff" stroke={OUTLINE} />
        <circle cx={map.here[0]} cy={map.here[1]} r="10" fill="#fff" stroke={OUTLINE} />
        <circle cx={map.here[0]} cy={map.here[1]} r="4" fill={OUTLINE} stroke={OUTLINE} />
      {:else}
        <circle cx={map.start[0]} cy={map.start[1]} r="6" fill={OUTLINE} stroke="#fff" />
      {/if}
      {#each order as [i, [x, y]] (i)}
        <circle
          cx={x}
          cy={y}
          r={i === marked ? 12 : 9}
          fill={i === marked ? OUTLINE : "#fff"}
          stroke={i === marked ? "#fff" : OUTLINE}
        />
        <text {x} y={y + 4} fill={i === marked ? "#fff" : OUTLINE}>{i + 1}</text>
      {/each}
    </svg>
  {/if}
</span>

<style>
  .map {
    position: relative;
    display: block;
    overflow: hidden;
    background: #f3f1ec; /* As the map */
  }

  img,
  svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }

  img {
    opacity: 0;
    transition: opacity 200ms ease;
  }

  .there {
    opacity: 0.6; /* So that the ride and the warnings below stand out */
  }

  :global([data-theme$="dark"]) .map {
    background: #2e2723;
  }

  :global([data-theme$="dark"]) img {
    filter: invert(1);
  }

  :global([data-theme$="dark"]) .there {
    opacity: 0.45;
  }

  :global([data-theme$="dark"]) .other {
    stroke: #b5ae9f;
  }

  :global([data-theme$="dark"]) .edge {
    stroke: #fffefb; /* Both as on the large map */
  }

  text {
    font: 700 11px var(--font-sans);
    text-anchor: middle;
  }

  polyline {
    fill: none;
    stroke-linejoin: round;
    stroke-linecap: round;
  }

  circle {
    stroke-width: 2;
  }
</style>
