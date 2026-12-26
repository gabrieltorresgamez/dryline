<script lang="ts">
  import type { Loop } from "./api";
  import { clock, degrees, isKnown, rainRange, sunOf, windOf } from "./weather";

  let { loop }: { loop: Loop } = $props();

  const parts = $derived(loop.forecast.parts);
  const hasGaps = $derived(parts.some((part) => !part.is_complete));
</script>

{#if isKnown(parts)}
  <details class="plus">
    <summary class="meta-small">Weather in numbers</summary>
    {#if hasGaps}
      <p class="meta-small">
        Gaps: a part of the forecast is missing there, so the weather can be worse.
      </p>
    {/if}
    <!-- Focusable, because a keyboard has to be able to scroll it. -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="scroll" role="region" aria-label="Weather in numbers" tabindex="0">
      <table class="meta-small">
        <thead>
          <tr>
            <th scope="col">Arrival</th>
            <th scope="col">km</th>
            <th scope="col">Rain</th>
            <th scope="col">Chance</th>
            <th scope="col">Coldest</th>
            <th scope="col">Wind</th>
            <th scope="col">Gusts</th>
            <th scope="col">Sun</th>
          </tr>
        </thead>
        <tbody>
          {#each parts as part (part.from_metres)}
            <tr>
              <th scope="row">
                {clock(part.earliest)}–{clock(part.latest)}{#if !part.is_complete}, gaps{/if}
              </th>
              <td>{Math.round(part.from_metres / 1000)}–{Math.round(part.to_metres / 1000)}</td>
              <td>{rainRange(part)}</td>
              <td>{part.rain_probability === null ? "unknown" : `${part.rain_probability}%`}</td>
              <td>{part.temperature === null ? "unknown" : degrees(part.temperature)}</td>
              <td>{windOf(part)}</td>
              <td>{part.gusts === null ? "unknown" : `${Math.round(part.gusts)} km/h`}</td>
              <td>{part.sun ? sunOf(part) : "unknown"}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  </details>
{/if}

<style>
  .scroll {
    max-height: 14rem;
    overflow: auto;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }

  th,
  td {
    padding: 0.25rem var(--space-3) 0.25rem 0;
    border-bottom: 1px solid var(--hairline);
    font-weight: 400;
    text-align: left;
  }
</style>
