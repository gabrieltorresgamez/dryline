<script module lang="ts">
  import { DEFAULT_LIMITS, DEFAULT_ROADS, type Limits, type Roads } from "./api";

  const CURVES = { most: "As many as possible", some: "Some", direct: "The quickest way" };

  /** What differs from the usual, so that it isn't forgotten while the fields are closed. */
  function changes(roads: Roads, limits: Limits): string {
    const found = [
      roads.curviness !== DEFAULT_ROADS.curviness &&
        (roads.curviness === "some" ? "some curves" : "quickest way"),
      roads.motorways && "motorways",
      !roads.tolls && "no toll roads",
      roads.unpaved && "unpaved roads",
      limits.rain && `rain up to ${limits.rain} mm/h`,
      limits.coldest !== null && `at least ${limits.coldest} °C`,
      limits.gusts !== null && `gusts up to ${limits.gusts} km/h`,
      limits.is_riding_first && "best roads first",
    ].filter(Boolean);
    return found.length ? found.join(", ") : "curvy roads, no rain";
  }
</script>

<script lang="ts">
  import Select from "./Select.svelte";

  let {
    roads = $bindable(),
    limits = $bindable(),
  }: {
    roads: Roads;
    limits: Limits;
  } = $props();
</script>

<details>
  <summary>
    <span>Roads and weather limits</span>
    <span class="meta-small now">{changes(roads, limits)}</span>
  </summary>
  <div class="fields">
    <div>
      <label for="curves">Curves</label>
      <Select id="curves" bind:value={roads.curviness}>
        {#each Object.entries(CURVES) as [value, name] (value)}
          <option {value}>{name}</option>
        {/each}
      </Select>
    </div>
    <fieldset>
      <legend>Roads you also want to use</legend>
      <label class="choice">
        <input type="checkbox" bind:checked={roads.motorways} /> <span>Motorways</span>
      </label>
      <label class="choice">
        <input type="checkbox" bind:checked={roads.tolls} aria-describedby="tolls-help" />
        <span>Toll roads</span>
      </label>
      <p id="tolls-help" class="meta-small">
        Most Swiss motorways and some main roads need a motorway sticker, and count as toll roads.
      </p>
      <label class="choice">
        <input type="checkbox" bind:checked={roads.unpaved} /> <span>Unpaved roads</span>
      </label>
    </fieldset>
    <div class="pair">
      <div>
        <label for="rain">Most rain</label>
        <Select id="rain" bind:value={limits.rain}>
          <option value={DEFAULT_LIMITS.rain}>None</option>
          {#each [0.2, 0.5, 1, 2, 5] as most (most)}
            <option value={most}>{most} mm/h</option>
          {/each}
        </Select>
      </div>
      <div>
        <label for="coldest">Coldest</label>
        <Select id="coldest" bind:value={limits.coldest}>
          <option value={null}>No limit</option>
          {#each [5, 10, 15, 20] as least (least)}
            <option value={least}>{least} °C</option>
          {/each}
        </Select>
      </div>
      <div>
        <label for="gusts">Strongest gusts</label>
        <Select id="gusts" bind:value={limits.gusts}>
          <option value={null}>No limit</option>
          {#each [30, 40, 50, 60] as most (most)}
            <option value={most}>{most} km/h</option>
          {/each}
        </Select>
      </div>
      <div>
        <label for="first">Show first</label>
        <Select id="first" bind:value={limits.is_riding_first}>
          <option value={false}>Best weather</option>
          <option value={true}>Best roads</option>
        </Select>
      </div>
    </div>
    <p class="meta-small">
      Rides over a limit are still shown, but last. Warnings for ice, storms, and strong gusts
      always stay on.
    </p>
  </div>
</details>

<style>
  details {
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }

  summary {
    display: grid;
    align-content: center;
    min-height: var(--control-height);
    padding: var(--space-2) var(--space-3);
    font: var(--text-meta-small);
    font-weight: 500;
    cursor: pointer;
  }

  .now {
    color: var(--ink-muted);
    font-weight: 400;
  }

  .fields {
    display: grid;
    gap: var(--space-5);
    padding: var(--space-3);
    border-top: 1px solid var(--hairline);
  }

  fieldset {
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }

  legend {
    padding: 0;
    font: var(--text-meta-small);
    font-weight: 500;
  }

  .choice {
    display: flex;
    gap: var(--space-3);
    align-items: center;
    min-height: var(--control-height);
    margin: 0;
    font: var(--text-meta);
    cursor: pointer;
  }

  input {
    flex: none;
    width: 1.25rem;
    height: 1.25rem;
    margin: 0;
    accent-color: var(--ink);
  }

  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--space-3);
  }

  .pair > div {
    min-width: 0;
  }

  p {
    color: var(--ink-muted);
  }
</style>
