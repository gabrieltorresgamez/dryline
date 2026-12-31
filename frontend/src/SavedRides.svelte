<script lang="ts">
  import { kilometres, shortName } from "./format";
  import type { Saved } from "./saved";
  import { isUnderway } from "./trip";
  import { clock } from "./weather";

  let {
    rides,
    now,
    onopen,
    ondelete,
  }: {
    rides: Saved[];
    /** When the rider last came back to this screen, so that nothing appears while they use it. */
    now: number;
    onopen: (ride: Saved) => void;
    ondelete: (ride: Saved) => void;
  } = $props();

  const isOn = (ride: Saved) => isUnderway(ride.found.loops[0]!, now);
  const backOf = (ride: Saved) => clock(ride.found.loops[0]!.forecast.back);
  const underway = $derived(rides.find((ride) => ride.isFavourite && isOn(ride)));
</script>

<section aria-label="Your rides">
  {#if underway}
    <div class="now-on">
      <p>
        <strong>On your ride?</strong><br />
        {shortName(underway.name)}, planned until {backOf(underway)}
      </p>
      <button type="button" class="control" onclick={() => onopen(underway)}>
        Check the rest of the ride
      </button>
    </div>
  {/if}
  <details class="fold" open={!navigator.onLine}>
    <summary id="saved-title">
      <span>Your rides ({rides.length})</span>
      <span class="meta-small">On this device</span>
    </summary>
    <div class="fields">
      <ul>
        {#each rides as ride (ride.id)}
          <li>
            <button type="button" class="control ride" onclick={() => onopen(ride)}>
              <span>
                {ride.name}
                <span class="meta-small length">
                  <span class="data">
                    {kilometres(ride.found.loops[0]!.metres)}
                  </span>{ride.isFavourite ? "" : ", opened lately"}
                </span>
              </span>
              {#if isOn(ride)}<span class="meta-small">Planned until {backOf(ride)}</span>{/if}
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
  section,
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

  /* Beside the end of the name, or below it if there is no room. */
  .length {
    display: inline-block;
  }

  .now-on {
    display: grid;
    gap: var(--space-3);
    padding: var(--space-3);
    border: 2px solid var(--ink);
    border-radius: var(--radius);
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
