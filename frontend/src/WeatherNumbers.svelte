<script lang="ts">
  import type { Loop } from "./api";
  import Measured from "./Measured.svelte";
  import { clock, degrees, partAt, rainRange, sunOf, windOf } from "./weather";

  let { loop, share = $bindable() }: { loop: Loop; share: number | null } = $props();

  const parts = $derived(loop.forecast.parts);
  const hasGaps = $derived(parts.some((part) => !part.is_complete));
  const active = $derived(share === null ? -1 : parts.indexOf(partAt(loop, share)!));

  let scroller: HTMLElement;
  let rows = $state<HTMLElement[]>([]);

  // Only the table scrolls. scrollIntoView would also move the page around it.
  $effect(() => {
    const row = rows[active];
    if (!row) return;
    const top = row.offsetTop - scroller.querySelector("thead")!.offsetHeight;
    const bottom = row.offsetTop + row.offsetHeight - scroller.clientHeight;
    scroller.scrollTop = Math.max(Math.min(scroller.scrollTop, top), bottom);
  });

  function choose(i: number) {
    const { from_metres: from, to_metres: to } = parts[i]!;
    share = Math.min((from + to) / 2 / loop.metres, 1);
  }

  function key(event: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    choose(Math.max(0, Math.min(active + step, parts.length - 1)));
  }
</script>

{#if hasGaps}
  <p class="meta-small">
    Gaps: a part of the forecast is missing there, so the weather can be worse.
  </p>
{/if}
<!-- Focusable, because a keyboard has to be able to scroll it. The arrows go from row to row. -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  class="scroll"
  role="region"
  aria-label="Weather in numbers"
  tabindex="0"
  bind:this={scroller}
  onkeydown={key}
  onblur={() => (share = null)}
>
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
      {#each parts as part, i (part.from_metres)}
        <tr
          bind:this={rows[i]}
          class={{ active: i === active }}
          onclick={() => choose(i)}
          onpointerenter={({ pointerType }) => pointerType === "mouse" && choose(i)}
          onpointerleave={({ pointerType }) => pointerType === "mouse" && (share = null)}
        >
          <th scope="row">
            <Measured text="{clock(part.earliest)}–{clock(part.latest)}" />{#if !part.is_complete},
              gaps{/if}
          </th>
          <td>
            <Measured
              text="{Math.round(part.from_metres / 1000)}–{Math.round(part.to_metres / 1000)}"
            />
          </td>
          <td><Measured text={rainRange(part)} /></td>
          <td>
            <Measured
              text={part.rain_probability === null ? "unknown" : `${part.rain_probability}%`}
            />
          </td>
          <td>
            <Measured text={part.temperature === null ? "unknown" : degrees(part.temperature)} />
          </td>
          <td><Measured text={windOf(part)} /></td>
          <td>
            <Measured text={part.gusts === null ? "unknown" : `${Math.round(part.gusts)} km/h`} />
          </td>
          <td>{part.sun ? sunOf(part) : "unknown"}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .scroll {
    position: relative; /* The rows are measured from here. */
    max-height: var(--numbers-height, 14rem);
    overflow: auto;
  }

  .scroll:focus-visible {
    outline-offset: -2px;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    white-space: nowrap;
  }

  thead th {
    position: sticky;
    top: 0;
    background: var(--canvas);
  }

  th,
  td {
    padding: 0.25rem var(--space-3) 0.25rem 0;
    border-bottom: 1px solid var(--hairline);
    font-weight: 400;
    text-align: left;
  }

  th:first-child {
    padding-left: var(--space-2);
  }

  .active {
    background: var(--selection);
  }

  .active th {
    box-shadow: inset 3px 0 0 var(--accent);
  }
</style>
