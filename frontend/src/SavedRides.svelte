<script lang="ts">
  import { onMount } from "svelte";
  import { ApiError, type DayOutlook, daysOf, type Limits, type Position } from "./api";
  import { isoDate, kilometres, shortName } from "./format";
  import { allStops } from "./own";
  import type { Saved } from "./saved";
  import { clock } from "./weather";

  let {
    rides,
    limits,
    onopen,
    ondelete,
  }: {
    rides: Saved[];
    limits: Limits;
    /** Without a day, the ride opens as it was. */
    onopen: (ride: Saved, day?: string) => void;
    ondelete: (ride: Saved) => void;
  } = $props();

  const DAYS = 5;
  const MOST_DAYS = 3;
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

  // svelte-ignore state_referenced_locally
  const checkedLimits = JSON.stringify(limits);
  const checkable = $derived(rides.filter((one) => one.isFavourite && one.plan));
  /** The ids of those whose days are all known. */
  let checked = $state.raw<string[]>([]);
  let isChecking = $state(true);
  let hasFailed = $state(false);
  let good = $state.raw<{ ride: Saved; day: DayOutlook }[]>([]);

  /** Favourites that meet the rider's limits on one of the next days (FR30). */
  onMount(async () => {
    const now = new Date();
    const days = Array.from({ length: DAYS }, (_, i) =>
      isoDate(new Date(now.getFullYear(), now.getMonth(), now.getDate() + i)),
    );
    for (const ride of checkable.slice(0, MOST_CHECKED)) {
      const { own, ride: asked } = ride.plan!;
      const stops = allStops(own, asked.start).map((stop): Position => stop.position);
      try {
        const all = await daysOf([stops], { ...asked, limits }, days);
        const found = all.filter(
          (day) => !day.is_closed && (day.outlook === "dry" || day.outlook === "within"),
        );
        good = [...good, ...found.map((day) => ({ ride, day }))];
        if (all.length && all.every((day) => day.is_closed || day.outlook !== "unknown"))
          checked = [...checked, ride.id];
        else hasFailed = true;
      } catch (error) {
        hasFailed = true;
        // Without a network, the rides can still be opened.
        if (!(error instanceof ApiError) || !error.status) break;
      }
    }
    isChecking = false;
  });

  const dayOf = (date: string) =>
    new Date(`${date}T12:00`).toLocaleDateString("en-GB", { weekday: "long", day: "numeric" });
  const toCheck = ({ warnings }: DayOutlook) =>
    warnings.length ? `Check first: ${warnings.map((name) => NAMES[name]).join(", ")}` : "";
  /** Each ride once, with all its good days. */
  const suggestions = $derived(
    rides
      .map((ride) => ({
        ride,
        days: good.filter((one) => one.ride.id === ride.id).map(({ day }) => day),
      }))
      .filter(({ days }) => days.length),
  );

  const next = $derived.by(() => {
    const [first] = suggestions
      .map(({ ride, days }) => ({ ride, day: days[0]! }))
      .sort((a, b) => a.day.date.localeCompare(b.day.date));
    if (!first) return null;
    const { ride, day } = first;
    return { line: `${dayOf(day.date)}: ${shortName(ride.name)}`, check: toCheck(day) };
  });
  /** One line in every case, so that the form below never moves. */
  const line = $derived.by(() => {
    if (next) return next.line;
    if (isChecking) return `Checking the next ${DAYS} days…`;
    // Only if that is known of each one (QR18).
    const isSame = JSON.stringify(limits) === checkedLimits;
    if (isSame && rides.every(({ id }) => checked.includes(id)))
      return `None meets your limits in the next ${DAYS} days`;
    return hasFailed ? "Their next days can't be checked right now" : "On this device";
  });
</script>

<section aria-label="Your rides">
  <p role="status" class="hidden">
    {next && `Meets your weather limits: ${next.line}. ${next.check}`}
  </p>
  <details class="fold" open={!navigator.onLine}>
    <summary id="saved-title">
      <span>Your rides ({rides.length})</span>
      <span class="meta-small now">{line}</span>
    </summary>
    <div class="fields">
      {#each suggestions as { ride, days } (ride.id)}
        <div class="good">
          <p><strong>{ride.name}</strong> meets your weather limits soon:</p>
          {#each days.slice(0, MOST_DAYS) as day (day.date)}
            <button type="button" class="control ride" onclick={() => onopen(ride, day.date)}>
              <span>{dayOf(day.date)}, leave {clock(day.departure)}</span>
              {#if day.warnings.length}
                <span class="meta-small">
                  {toCheck(day)}
                </span>
              {/if}
            </button>
          {/each}
        </div>
      {/each}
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
    </div>
  </details>
</section>

<style>
  .good,
  ul {
    display: grid;
    gap: var(--space-3);
  }

  p {
    font: var(--text-meta);
  }

  .meta-small {
    color: var(--ink-muted);
  }

  .now {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  ul {
    margin: 0;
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
</style>
