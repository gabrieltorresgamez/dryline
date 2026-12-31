<script module lang="ts">
  import type { Place } from "./api";

  export const KINDS: Record<Place["kind"], string> = {
    fuel: "Fuel station",
    rest_area: "Rest area",
    services: "Services",
    picnic_site: "Picnic site",
  };

  /** Never guesses: only 3 in 10 stations have hours, and not all of those can be read. */
  export function hours(place: Place): string {
    const { opening_hours: text, is_open } = place;
    if (!text) return place.kind === "fuel" ? "Opening hours unknown" : "";
    if (is_open === null) return `Hours: ${text}`;
    return `${is_open ? "Open" : "Closed"} when you get there (${text})`;
  }
</script>

<script lang="ts">
  import type { Loop } from "./api";
  import { kilometres } from "./format";

  let { loop }: { loop: Loop } = $props();

  const fill = $derived(loop.fuel?.stops.map((i) => loop.places[i]!) ?? []);
</script>

{#if loop.fuel}
  <div class="fill">
    {#if fill.length}
      <h3>Fill up here</h3>
      <ol>
        {#each fill as place (place.metres)}
          <li>
            {place.name}, after <span class="data">{kilometres(place.metres)}</span>
            <span class="meta-small">{hours(place)}</span>
          </li>
        {/each}
      </ol>
    {:else if !loop.fuel.gaps.length}
      <p>Your fuel is enough for this ride, with the reserve.</p>
    {/if}
  </div>
{/if}

<style>
  h3 {
    font: var(--text-meta);
    font-weight: 500;
  }

  .fill {
    display: grid;
    gap: var(--space-2);
  }

  ol {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding-left: var(--space-5);
  }

  li,
  p {
    font: var(--text-meta);
    overflow-wrap: anywhere;
  }

  li span {
    display: block;
  }

  .meta-small {
    color: var(--ink-muted);
    font: var(--text-meta-small);
  }
</style>
