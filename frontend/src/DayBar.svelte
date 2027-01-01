<script lang="ts">
  import type { DayOutlook } from "./api";
  import { forecastFrom, type Look, lookOf } from "./days";
  import WarningIcon from "./WarningIcon.svelte";

  let {
    label = "The best of these rides on each day",
    days,
    found,
    chosen,
    isUnderway = false,
    isWaiting,
    isBusy,
    loading,
    onday,
    onnext,
  }: {
    label?: string;
    days: string[];
    /** The best ride of each day. null: not known yet. */
    found: DayOutlook[] | null;
    chosen: string;
    /** More loops are on their way, so the best one can still change. */
    isWaiting: boolean;
    isBusy: boolean;
    /** The chosen ride can no longer begin on its day, because the rider is on it. */
    isUnderway?: boolean;
    /** The day whose rides are on their way, or empty. */
    loading: string;
    onday: (day: string) => void;
    /** Leaves a day that is beyond the forecast. */
    onnext: () => void;
  } = $props();

  const dateOf = (date: string, format: Intl.DateTimeFormatOptions) =>
    new Date(`${date}T12:00`).toLocaleDateString("en-GB", format).replace(",", "");
  const cells = $derived(
    days.map((date) => {
      const day = found?.find((one) => one.date === date);
      const none = isUnderway && date === chosen ? "Underway" : "No ride";
      const look = day ? lookOf(day) : { look: null, word: found ? none : "" };
      return { date, ...look, isOff: !day || isWaiting };
    }),
  );

  const PATHS: Record<Exclude<Look, "danger">, string> = {
    sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5",
    cloud: "M7 18h10a4 4 0 0 0 .6-7.9A6 6 0 0 0 6.2 11 3.6 3.6 0 0 0 7 18Z",
    rain: "M7 15h10a4 4 0 0 0 .6-7.9A6 6 0 0 0 6.2 8 3.6 3.6 0 0 0 7 15Zm1.5 3-1 3m5-3-1 3m5-3-1 3",
    cold: "M12 2.5v19M3.8 7.2l16.4 9.6M3.8 16.8l16.4-9.6M9.5 4 12 6.5 14.5 4m-5 16 2.5-2.5L14.5 20",
    wind: "M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7a2 2 0 1 1-2 2",
    unknown: "M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4M12 17.5v.5",
  };
</script>

<p class="hidden" role="status">
  {loading && `Looking at ${dateOf(loading, { weekday: "short", day: "numeric" })}…`}
</p>
{#if days.includes(chosen)}
  <div class="days" role="group" aria-label={label}>
    {#each cells as { date, look, word, isOff } (date)}
      <button
        id="day-{date}"
        type="button"
        aria-pressed={date === chosen}
        disabled={isOff}
        onclick={() => onday(date)}
      >
        <span class="date">{dateOf(date, { weekday: "short", day: "numeric" })}</span>
        <span class="icon">
          {#if look === "danger"}
            <WarningIcon level="danger" />
          {:else if look}
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[look]} /></svg>
          {/if}
        </span>
        <span class="word">
          {word}{#if date === loading}<span class="loading placeholder pulse"></span>{/if}
        </span>
      </button>
    {/each}
  </div>
{:else}
  <div class="far">
    <p>
      <strong>{dateOf(chosen, { weekday: "short", day: "numeric", month: "long" })}:</strong>
      no forecast before {dateOf(forecastFrom(chosen), { day: "numeric", month: "long" })}.
    </p>
    <button type="button" class="control" aria-disabled={isBusy || isWaiting} onclick={onnext}>
      {isBusy ? "Checking the next 5 days…" : "Show the next 5 days"}
    </button>
  </div>
{/if}

<style>
  .days,
  .far {
    min-height: 7rem;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--canvas-soft);
  }

  /* Large text gets fewer days in a row. */
  .days {
    display: grid;
    isolation: isolate; /* Keeps the order of its days inside. */
    grid-template-columns: repeat(auto-fit, minmax(min(3.5rem, 100%), 1fr));
  }

  .days button {
    position: relative;
    isolation: isolate;
    display: grid;
    grid-template-rows: auto auto 1fr;
    gap: 0.25rem;
    justify-items: center;
    min-width: 0;
    min-height: 7rem;
    margin: -1px;
    padding: var(--space-2) var(--space-1);
    border: 2px solid transparent;
    border-radius: var(--radius);
    background: none;
    color: var(--ink);
    font: var(--text-meta-small);
    line-height: 1.25;
    cursor: pointer;
  }

  /* Shows that the tap was noticed, as on the other buttons (QR21). */
  @media (prefers-reduced-motion: no-preference) {
    .days button {
      transition: scale 140ms var(--ease-out);
    }

    .days button:active:enabled {
      scale: 0.97;
    }
  }

  .days button[aria-pressed="true"] {
    z-index: 1; /* Its neighbours overlap it, and have a background under the pointer. */
    border-color: var(--accent);
    background: var(--accent);
    color: var(--on-accent);

    /* Its red has too little contrast there. The shape and the word stay. */
    --danger-line: var(--on-accent);
    --danger: var(--accent);
  }

  /* Behind the text, which stays easy to read. The old day keeps its outline until then. */
  .loading {
    position: absolute;
    z-index: -1;
    inset: -2px;
    border-radius: var(--radius);
  }

  /* There, the grey is so strong that the text would be too hard to read on it. */
  :global([data-theme^="hc"]) .loading {
    background: color-mix(in srgb, var(--hairline) 50%, transparent);
  }

  .days [aria-pressed="true"] .loading {
    background: color-mix(in srgb, var(--on-accent) 20%, transparent);
  }

  .days button:focus-visible {
    z-index: 2;
  }

  [aria-pressed="true"] .date {
    font-weight: 600;
  }

  .days button:disabled {
    cursor: default;
  }

  /* The chosen day keeps its own colour, or it would be too hard to read on the accent. */
  .days button:disabled:not([aria-pressed="true"]) {
    color: var(--ink-muted);
  }

  .icon {
    height: 1.5rem;
  }

  .word {
    max-width: 100%;
    font-size: 0.8125rem;
    overflow-wrap: anywhere;
    text-align: center;
  }

  svg {
    width: 1.5rem;
    height: 1.5rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
    stroke-linecap: round;
    stroke-linejoin: round;
  }

  .far {
    display: grid;
    align-content: space-evenly;
    justify-items: start;
    padding: 0 var(--space-3);
  }

  p {
    font: var(--text-meta-small);
  }

  @media (hover: hover) and (pointer: fine) {
    .days button:hover:enabled:not([aria-pressed="true"]) {
      background: var(--canvas) padding-box; /* Leaves the outline of the bar whole. */
    }
  }
</style>
