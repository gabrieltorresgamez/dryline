<script lang="ts">
  import type { Loop } from "./api";
  import { clock, degrees, isKnown, mostRain, rain } from "./weather";

  let { loop }: { loop: Loop } = $props();

  const parts = $derived(loop.forecast.parts);
  // Light rain stays visible, and 2 mm/h or more fills the height.
  const SCALE = 2;
  const height = (value: number) => Math.max(8, Math.min(value / SCALE, 1) * 100);
  const most = $derived(Math.max(...parts.map((part) => part.rain ?? 0)));
  const hasGaps = $derived(parts.some((part) => !part.is_complete));
  // An empty strip would say nothing that the title doesn't.
  const hasStrip = $derived(most > 0 || (isKnown(parts) && hasGaps));
</script>

<section aria-labelledby="weather-title">
  <h2 id="weather-title" class="label">
    {#if most}Rain along the way, {mostRain(parts)}
    {:else if isKnown(parts) && !loop.forecast.has_gaps && !loop.forecast.is_old}No rain along the
      way
    {:else if isKnown(parts) && loop.forecast.is_old}No rain along the way in the old forecast
    {:else}Rain along the way, {isKnown(parts) ? "not fully known" : "unknown"}{/if}
  </h2>
  {#if hasStrip}
    <div class="bars" aria-hidden="true">
      {#each parts as part (part.from_metres)}
        <span
          style:flex-grow={part.to_metres - part.from_metres || 1}
          class={{ missing: !part.is_complete }}
        >
          {#if part.rain}<i style:height="{height(part.rain)}%"></i>{/if}
        </span>
      {/each}
    </div>
    <div class="times label">
      <span>{clock(parts[0]!.earliest)}</span><span>{clock(parts.at(-1)!.latest)}</span>
    </div>
  {/if}
  {#if isKnown(parts)}
    <details>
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
              <th scope="col">Gusts</th>
            </tr>
          </thead>
          <tbody>
            {#each parts as part (part.from_metres)}
              <tr>
                <th scope="row">
                  {clock(part.earliest)}–{clock(part.latest)}{#if !part.is_complete}, gaps{/if}
                </th>
                <td>{Math.round(part.from_metres / 1000)}–{Math.round(part.to_metres / 1000)}</td>
                <td>{part.rain === null ? "unknown" : rain(part.rain)}</td>
                <td>{part.rain_probability === null ? "unknown" : `${part.rain_probability}%`}</td>
                <td>{part.temperature === null ? "unknown" : degrees(part.temperature)}</td>
                <td>{part.gusts === null ? "unknown" : `${Math.round(part.gusts)} km/h`}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </details>
  {/if}
</section>

<style>
  section {
    padding: var(--space-3) var(--gutter);
    border-top: 1px solid var(--hairline);
  }

  h2,
  .times {
    color: var(--ink-muted);
  }

  .bars,
  .times {
    margin-left: calc(var(--chart-axis) + var(--space-2));
  }

  .bars {
    display: flex;
    gap: 1px;
    height: 2.5rem;
    margin-top: var(--space-2);
    border-bottom: 1px solid var(--border);
  }

  .bars span {
    display: flex;
    flex-basis: 0;
    align-items: end;
  }

  .bars i {
    width: 100%;
    background: var(--chart-blue);
  }

  /* Never looks like a dry stretch. */
  .missing {
    background: repeating-linear-gradient(135deg, var(--border) 0 1px, transparent 1px 5px);
  }

  .times {
    display: flex;
    justify-content: space-between;
    margin-top: 0.25rem;
    font-variant-numeric: tabular-nums;
  }

  summary {
    display: flex;
    align-items: center;
    min-height: var(--control-height);
    cursor: pointer;
  }

  summary::-webkit-details-marker {
    display: none;
  }

  summary::before {
    width: 1.25rem;
    content: "+";
  }

  details[open] summary::before {
    content: "−";
  }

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
