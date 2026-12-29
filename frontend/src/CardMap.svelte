<script module lang="ts">
  /** Pictures that were shown before. They don't fade in again. */
  const known = new Set<string>();
</script>

<script lang="ts">
  import type { Position } from "./api";
  import { cardMap, OUTLINE, ROUTE } from "./cardmap";

  let { line }: { line: Position[] } = $props();

  const HEIGHT = 140;
  const NEAR = "300px"; // About one card before it comes into sight
  let width = $state(0);
  let isNear = $state(false);
  let missing = $state(""); // The address that failed
  let there = $state(""); // The one that has loaded
  const map = $derived(width ? cardMap(line, width, HEIGHT) : null);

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
  aria-label="Small map of the whole ride"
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
    <svg viewBox="0 0 {width} {HEIGHT}" aria-hidden="true">
      <polyline points={map.points} stroke={OUTLINE} stroke-width="6" />
      <polyline points={map.points} stroke={ROUTE} stroke-width="3" />
      <circle cx={map.start[0]} cy={map.start[1]} r="6" fill={OUTLINE} stroke="#fff" />
    </svg>
  {/if}
</span>

<style>
  .map {
    position: relative;
    display: block;
    height: 140px;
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

  polyline {
    fill: none;
    stroke-linejoin: round;
    stroke-linecap: round;
  }

  circle {
    stroke-width: 2;
  }
</style>
