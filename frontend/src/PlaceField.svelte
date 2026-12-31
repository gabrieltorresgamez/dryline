<script module lang="ts">
  /** Phones have no room for the map beside the fields, so it opens on its own. */
  export interface MapAccess {
    readonly isApart: boolean;
    open: () => void;
    /** For what went wrong in a field, which could be in the hidden panel. */
    showPanel: () => void;
  }
</script>

<script lang="ts">
  import { getContext, tick, untrack } from "svelte";
  import { HERE, type Start } from "./api";
  import { searchPlaces } from "./swisstopo";
  import { whereAmI } from "./trip";

  let {
    id,
    label,
    place = $bindable(null),
    onchoose,
    canLocate = false,
    canTap = true,
    find = searchPlaces,
    placeholder = "Place or address",
    none = "No place found. Check the spelling, or choose it on the map.",
    what = "place",
  }: {
    id: string;
    label: string;
    place?: Start | null;
    /** To collect several places. The field is empty again after each one. */
    onchoose?: (place: Start) => void;
    canLocate?: boolean;
    /** Whether a tap on the map fills this field now. */
    canTap?: boolean;
    find?: (text: string, signal: AbortSignal) => Promise<Start[]>;
    placeholder?: string;
    /** If nothing was found. */
    none?: string;
    /** What the rider chooses here. */
    what?: string;
  } = $props();

  const map = getContext<MapAccess>("map");
  let field: HTMLElement;
  let list: HTMLElement;
  let text = $state("");
  let places = $state<Start[]>([]);
  let active = $state(-1);
  let problem = $state("");
  let searching: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;

  $effect(() => {
    if (problem) map.showPanel();
  });

  // Shows the place in the field, also when it was set on the map.
  let shown = "";
  $effect(() => {
    if (place) text = shown = place.name;
    // Typing takes the place away too, but then the text is another one already.
    else if (untrack(() => text) !== shown) return;
    else text = shown = "";
    close();
  });

  function type() {
    place = null;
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
      const found = await find(text, current.signal);
      if (current.signal.aborted) return;
      places = found;
      if (!found.length) problem = none;
      await tick();
      // With a keyboard on the screen, the places would be behind it.
      const height = visualViewport?.height ?? innerHeight;
      if (list.getBoundingClientRect().bottom > height - 80) field.scrollIntoView();
    } catch {
      if (current.signal.aborted) return;
      problem = `The address search isn't available. Choose the place on the map${canLocate ? ", or use your location" : ""}.`;
    }
  }

  function choose(chosen: Start) {
    close();
    if (onchoose) {
      text = "";
      onchoose(chosen);
    } else place = chosen;
  }

  function key(event: KeyboardEvent) {
    if (event.key === "Escape") close();
    if (!places.length) {
      if (event.key === "ArrowDown" && !place) type();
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
    const before = { place, text };
    const outdated = () => place !== before.place || text !== before.text;
    const failed = () => {
      if (outdated()) return;
      problem = "Your location isn't available. Type a place, or choose it on the map.";
    };
    whereAmI().then((position) => {
      if (!outdated()) choose({ name: HERE, position });
    }, failed);
  }
</script>

<!-- Firefox on a phone moves the focus to the tapped place, and the list must still be there. -->
<div
  class="field"
  bind:this={field}
  onfocusout={({ relatedTarget }) => {
    if (!list.contains(relatedTarget as Node | null)) stop();
  }}
>
  <label for={id}>{label}</label>
  <div class="row">
    <input
      {id}
      class="control"
      type="text"
      role="combobox"
      autocomplete="off"
      {placeholder}
      aria-expanded={places.length > 0}
      aria-controls="{id}-places"
      aria-autocomplete="list"
      aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
      aria-describedby="{id}-help"
      bind:value={text}
      oninput={type}
      onkeydown={key}
      onfocus={() => !place && type()}
    />
    {#if canLocate}
      <button type="button" class="control icon" aria-label="Use your location" onclick={locate}>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3v4m0 10v4M3 12h4m10 0h4" />
          <circle cx="12" cy="12" r="5" />
        </svg>
      </button>
    {/if}
    {#if map.isApart}
      <button
        type="button"
        class="control"
        aria-label="Map: choose the {what} there"
        onclick={({ currentTarget }) => {
          currentTarget.focus(); // Safari doesn't, and the fields around it have to know.
          map.open();
        }}
      >
        Map
      </button>
    {/if}
  </div>
  <ul
    id="{id}-places"
    role="listbox"
    aria-label="{what[0]!.toUpperCase()}{what.slice(1)}{what.endsWith('s') ? '' : 's'}"
    hidden={!places.length}
    bind:this={list}
  >
    {#each places as found, i (i)}
      <!-- The keyboard works in the input, which owns this list. -->
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <li
        id="{id}-{i}"
        role="option"
        tabindex="-1"
        aria-selected={i === active}
        onmousedown={(event) => event.preventDefault()}
        onclick={() => choose(found)}
      >
        {found.name}
      </li>
    {/each}
  </ul>
  <p id="{id}-help" class={["meta-small", { hint: !problem }]} role="status">
    {problem || (canTap && !map.isApart ? "Or tap the map." : "")}
  </p>
</div>

<style>
  .field {
    position: relative;
    scroll-margin-top: var(--space-2);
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
    border-radius: var(--radius);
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

  /* Beside the name of the field. */
  .hint {
    position: absolute;
    top: 0;
    right: 0;
    margin: 0;
  }
</style>
