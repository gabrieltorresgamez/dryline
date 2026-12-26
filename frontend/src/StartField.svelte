<script lang="ts">
  import type { Start } from "./api";
  import { searchPlaces } from "./swisstopo";

  let { start = $bindable() }: { start: Start | null } = $props();

  let text = $state("");
  let places = $state<Start[]>([]);
  let active = $state(-1);
  let problem = $state("");
  let searching: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;

  // Shows the start in the field, also when it was set on the map.
  $effect(() => {
    if (!start) return;
    text = start.name;
    close();
  });

  function type() {
    start = null;
    close();
    if (text.trim().length > 1) timer = setTimeout(search, 250);
  }

  function stop() {
    clearTimeout(timer);
    searching?.abort();
    places = [];
    active = -1;
  }

  function close() {
    stop();
    problem = "";
  }

  async function search() {
    const current = (searching = new AbortController());
    try {
      const found = await searchPlaces(text, current.signal);
      if (current.signal.aborted) return;
      places = found;
      if (!found.length) problem = "No place found. Check the spelling, or tap the map.";
    } catch {
      if (current.signal.aborted) return;
      problem = "The address search isn't available. Tap the map, or use your location.";
    }
  }

  function choose(place: Start) {
    close();
    start = place;
  }

  function key(event: KeyboardEvent) {
    if (event.key === "Escape") close();
    if (!places.length) {
      if (event.key === "ArrowDown" && !start) type();
      return;
    }
    if (event.key === "ArrowDown") active = (active + 1) % places.length;
    else if (event.key === "ArrowUp") active = (active <= 0 ? places.length : active) - 1;
    else if (event.key === "Enter") choose(places[Math.max(active, 0)]!);
    else return;
    event.preventDefault();
  }

  function locate() {
    close();
    const before = { start, text };
    const outdated = () => start !== before.start || text !== before.text;
    const failed = () => {
      if (outdated()) return;
      problem = "Your location isn't available. Type a place, or tap the map.";
    };
    if (!navigator.geolocation) return failed();
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        if (outdated()) return;
        choose({ name: "Your location", position: [coords.longitude, coords.latitude] });
      },
      failed,
      { timeout: 10000, maximumAge: 60000 },
    );
  }
</script>

<div class="field">
  <label for="start">Start</label>
  <div class="row">
    <input
      id="start"
      class="control"
      type="text"
      role="combobox"
      autocomplete="off"
      placeholder="Place or address"
      aria-expanded={places.length > 0}
      aria-controls="places"
      aria-autocomplete="list"
      aria-activedescendant={active >= 0 ? `place-${active}` : undefined}
      aria-describedby="start-help"
      bind:value={text}
      oninput={type}
      onkeydown={key}
      onfocus={() => !start && type()}
      onblur={stop}
    />
    <button type="button" class="control icon" aria-label="Use your location" onclick={locate}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 3v4m0 10v4M3 12h4m10 0h4" />
        <circle cx="12" cy="12" r="5" />
      </svg>
    </button>
  </div>
  <ul id="places" role="listbox" aria-label="Places" hidden={!places.length}>
    {#each places as place, i (i)}
      <!-- The keyboard works in the input, which owns this list. -->
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <li
        id="place-{i}"
        role="option"
        aria-selected={i === active}
        onpointerdown={(event) => event.preventDefault()}
        onclick={() => choose(place)}
      >
        {place.name}
      </li>
    {/each}
  </ul>
  <p id="start-help" class="meta-small" role="status">{problem || "Or tap the map."}</p>
</div>

<style>
  .field {
    position: relative;
  }

  .row {
    display: flex;
    gap: var(--space-2);
  }

  input {
    flex: 1;
    min-width: 0;
  }

  .icon {
    display: grid;
    flex: none;
    place-items: center;
    width: var(--control-height);
    padding: 0;
  }

  svg {
    width: 1.5rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  ul {
    position: absolute;
    z-index: 2;
    right: 0;
    left: 0;
    margin: var(--space-2) 0 0;
    padding: 0;
    overflow: hidden;
    border: 1px solid var(--hairline);
    border-radius: var(--radius-sm);
    background: var(--surface-raised);
    box-shadow: var(--elevation-2);
    list-style: none;
  }

  li {
    display: flex;
    align-items: center;
    min-height: var(--control-height);
    padding: var(--space-2) var(--space-3);
    font: var(--text-meta);
    line-height: 1.3;
    cursor: pointer;
  }

  li[aria-selected="true"] {
    background: var(--selection);
  }

  @media (hover: hover) and (pointer: fine) {
    li:hover {
      background: var(--selection);
    }
  }

  p {
    margin-top: var(--space-2);
    color: var(--ink-muted);
  }
</style>
