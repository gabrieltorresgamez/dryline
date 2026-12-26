<script lang="ts">
  import { onMount } from "svelte";
  import { ApiError, type DayOutlook, daysOf, type Limits, type Position } from "./api";
  import { isoDate, kilometres } from "./format";
  import { save } from "./gpx";
  import { allStops } from "./own";
  import { everything, type Saved } from "./saved";
  import { clock } from "./weather";

  let {
    rides,
    limits,
    onopen,
    ondelete,
    ondeleteall,
  }: {
    rides: Saved[];
    limits: Limits;
    /** Without a day, the ride opens as it was. */
    onopen: (ride: Saved, day?: string) => void;
    ondelete: (ride: Saved) => void;
    ondeleteall: () => void;
  } = $props();

  const DAYS = 5;
  const MOST_DAYS = 3; // Otherwise the form is far down on a phone.
  const MOST_CHECKED = 10;
  const NAMES = {
    ice: "ice possible",
    storm: "thunderstorm possible",
    gusts: "strong gusts",
    wet: "wet roads possible",
    dark: "partly in the dark",
    unknown: "pass status unknown",
    closure: "possible closure on the way",
  };

  let good = $state.raw<{ ride: Saved; day: DayOutlook }[]>([]);
  let isSure = $state(false);

  /** Favourites that meet the rider's limits on one of the next days (FR30). */
  onMount(async () => {
    const now = new Date();
    const days = Array.from({ length: DAYS }, (_, i) =>
      isoDate(new Date(now.getFullYear(), now.getMonth(), now.getDate() + i)),
    );
    for (const ride of rides.filter((one) => one.isFavourite && one.plan).slice(0, MOST_CHECKED)) {
      const { own, ride: asked } = ride.plan!;
      const stops = allStops(own, asked.start).map((stop): Position => stop.position);
      try {
        const found = (await daysOf(stops, { ...asked, limits }, days)).filter(
          (day) => !day.is_closed && (day.outlook === "dry" || day.outlook === "within"),
        );
        good = [...good, ...found.map((day) => ({ ride, day }))];
      } catch (error) {
        // Without a network, the rides can still be opened.
        if (!(error instanceof ApiError) || !error.status) return;
      }
    }
  });

  const dayOf = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric" });
  /** Each ride once, with all its good days. */
  const suggestions = $derived(
    rides
      .map((ride) => ({
        ride,
        days: good.filter((one) => one.ride.id === ride.id).map(({ day }) => day),
      }))
      .filter(({ days }) => days.length),
  );
</script>

<section aria-labelledby="saved-title">
  <h2 id="saved-title" class="heading-sm" tabindex="-1">Your rides</h2>
  {#each suggestions as { ride, days } (ride.id)}
    <div class="good">
      <p><strong>{ride.name}</strong> meets your weather limits soon:</p>
      {#each days.slice(0, MOST_DAYS) as day (day.date)}
        <button type="button" class="control ride" onclick={() => onopen(ride, day.date)}>
          <span>{dayOf(day.date)}, leave {clock(day.departure)}</span>
          {#if day.warnings.length}
            <span class="meta-small">
              Check first: {day.warnings.map((name) => NAMES[name]).join(", ")}
            </span>
          {/if}
        </button>
      {/each}
    </div>
  {/each}
  <details open={!navigator.onLine}>
    <summary>
      {rides.length ? `On this device (${rides.length})` : "Your settings on this device"}
    </summary>
    <ul>
      {#each rides as ride (ride.id)}
        <li>
          <button type="button" class="control ride" onclick={() => onopen(ride)}>
            <span>{ride.name}</span>
            <span class="meta-small">
              {kilometres(ride.found.loops[0]!.metres)}{ride.isFavourite ? "" : ", opened lately"}
            </span>
          </button>
          <button
            type="button"
            class="control"
            aria-label="Delete {ride.name}"
            onclick={() => ondelete(ride)}
          >
            Delete
          </button>
        </li>
      {/each}
    </ul>
    <p class="meta-small">
      Your rides and settings are only kept in this browser. Nobody else has a copy.
    </p>
    <div class="actions">
      <button
        type="button"
        class="control"
        onclick={() => save("dryline-my-data.json", everything(), "application/json")}
      >
        Save a copy
      </button>
      <button
        type="button"
        class="control"
        onclick={() => (isSure ? ondeleteall() : (isSure = true))}
        onblur={() => (isSure = false)}
      >
        {isSure ? "Yes, delete it all" : "Delete everything"}
      </button>
    </div>
  </details>
</section>

<style>
  section,
  .good,
  ul {
    display: grid;
    gap: var(--space-3);
  }

  section {
    margin-bottom: var(--space-6);
    padding-bottom: var(--space-5);
    border-bottom: 1px solid var(--hairline);
  }

  p {
    font: var(--text-meta);
  }

  .good {
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }

  .meta-small {
    color: var(--ink-muted);
  }

  summary {
    display: list-item;
    min-height: var(--control-height);
    padding: var(--space-3) 0;
    font: var(--text-meta);
    cursor: pointer;
  }

  ul {
    margin: 0 0 var(--space-4);
    padding: 0;
    list-style: none;
  }

  li {
    display: flex;
    gap: var(--space-2);
  }

  .ride {
    display: grid;
    flex: 1;
    align-content: center;
    min-width: 0;
    height: auto;
    min-height: var(--control-height);
    padding-block: var(--space-2);
    text-align: left;
  }

  li > .control:last-child {
    align-self: stretch;
    height: auto;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
    margin-top: var(--space-4);
  }
</style>
