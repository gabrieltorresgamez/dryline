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

  let {
    loop,
    isSimple,
  }: {
    loop: Loop;
    /** Only where to fill up, if the rider has entered a range. */
    isSimple: boolean;
  } = $props();

  const fill = $derived(loop.fuel?.stops.map((i) => loop.places[i]!) ?? []);
  const hasFuel = $derived(loop.places.some(({ kind }) => kind === "fuel"));
</script>

{#if loop.fuel}
  <div class="fill">
    {#if fill.length}
      <h3>Fill up here</h3>
      <ol>
        {#each fill as place (place.metres)}
          <li>
            {place.name}, after {kilometres(place.metres)}
            <span class="meta-small">{hours(place)}</span>
          </li>
        {/each}
      </ol>
    {:else if !loop.fuel.gaps.length}
      <p>Your fuel is enough for this ride, with the reserve.</p>
    {/if}
  </div>
{/if}
{#if loop.places.length && !isSimple}
  <details class="fold">
    <summary id="stops">
      <span>Fuel stations and rest stops</span>
      <span class="meta-small now">
        {loop.places.length} along the way{hasFuel ? "" : ", but no fuel station is known"}
      </span>
    </summary>
    <div class="fields">
      <!-- Focusable, because a keyboard has to be able to scroll it. -->
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <div class="scroll" role="region" aria-label="Fuel stations and rest stops" tabindex="0">
        <ul>
          {#each loop.places as place, i (i)}
            <li>
              {kilometres(place.metres)}: {place.name}
              <span class="meta-small">
                {[place.name !== KINDS[place.kind] && KINDS[place.kind], hours(place)]
                  .filter(Boolean)
                  .join(". ")}
              </span>
            </li>
          {/each}
        </ul>
      </div>
      <p class="meta-small">From OpenStreetMap, close to the road. Some can be missing or gone.</p>
    </div>
  </details>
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

  ol,
  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding-left: var(--space-5);
  }

  ul {
    padding: 0;
    list-style: none;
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

  .scroll {
    max-height: 16rem;
    overflow: auto;
  }
</style>
