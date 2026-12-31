<script module lang="ts">
  export interface Making {
    isBusy: boolean;
    count: number;
    /** How many the last search added to a list that was already there. */
    added?: number;
    problem: string;
  }
</script>

<script lang="ts">
  import { isClosed, type Loop, type PassStatus, type Position, type Suggestions } from "./api";
  import ClosedNear, { nearest } from "./ClosedNear.svelte";
  import ClosedOnDay from "./ClosedOnDay.svelte";
  import ClosedRoads, { roadsTold } from "./ClosedRoads.svelte";
  import CardMap from "./CardMap.svelte";
  import ChosenLeftOut from "./ChosenLeftOut.svelte";
  import Dangers from "./Dangers.svelte";
  import { dayName, duration, isLink, kilometres, longDate, reasons, shortName } from "./format";
  import Measured from "./Measured.svelte";
  import OverPasses from "./OverPasses.svelte";
  import Sources from "./Sources.svelte";
  import Tag from "./Tag.svelte";
  import Warning from "./Warning.svelte";
  import { type Snippet, tick } from "svelte";
  import { flip } from "svelte/animate";
  import { prefersReducedMotion } from "svelte/motion";
  import { clock, outlook } from "./weather";

  let {
    found,
    busy,
    making,
    isOneWay,
    chosen,
    day,
    start,
    hasMaps,
    includesUnknown,
    onunknown,
    includesClosed,
    onclosed,
    isFull,
    onfurther,
    closed,
    onday,
    selected,
    onopen,
    pointed = $bindable(),
    days,
  }: {
    found: Suggestions;
    busy: boolean;
    /** Loops that Dryline makes for this ride, besides the ones picked by hand. */
    making: Making;
    /** All of them are ways to another place, made by Dryline. */
    isOneWay: boolean;
    /** How many passes the rider chose for these rides (FR62). 0: any passes. */
    chosen: number;
    /** Of these rides. */
    day: string;
    start: Position;
    /** On each card, where no map is beside the list. */
    hasMaps: boolean;
    includesUnknown: boolean;
    /** Also rides over passes with an unknown status, or without them again (FR22). */
    onunknown: (isIn: boolean) => void;
    includesClosed: boolean;
    /** Also rides over closed passes, or without them again (FR21). */
    onclosed: (isIn: boolean) => void;
    /** No more can be added. */
    isFull: boolean;
    onfurther: () => Promise<void>;
    /** Those that are closed at the time of these loops. */
    closed: PassStatus[];
    /** The same search on another day (FR61). */
    onday: (day: string, pressed?: string) => void;
    /** The one on the map. */
    selected: Loop | null;
    onopen: (loop: Loop) => void;
    /** With the mouse or the keyboard, before opening it. */
    pointed: Loop | null;
    /** The weather of the next days (FR56). */
    days: Snippet;
  } = $props();

  // A card that goes away doesn't always say that the mouse left.
  $effect(() => () => (pointed = null));

  /** The mouse can leave one card while the keyboard is on another, and the other way round. */
  function leave(loop: Loop) {
    if (pointed?.id === loop.id) pointed = null;
  }

  /** In ms, after the cards changed places. A finger on its way would hit another ride. */
  const SETTLE = 500;
  let places: string[] = [];
  /** When they were first seen in their new places, on the clock of the events. */
  let moved = -SETTLE;
  $effect(() => {
    const before = places;
    places = found.loops.map(({ id }) => id);
    // New ones at the end move nothing.
    if (!places.some((id, i) => before[i] && before[i] !== id)) return;
    moved = Infinity;
    // The second frame comes after the first one was drawn, however long that took.
    requestAnimationFrame(() => requestAnimationFrame(() => (moved = performance.now())));
  });

  /** The keyboard stays on its ride, so what it opens is never another one. */
  function open(loop: Loop, { detail, timeStamp }: MouseEvent) {
    if (!detail || timeStamp - moved >= SETTLE) onopen(loop);
  }

  const said = $derived.by(() => {
    const { isBusy, count, added, problem } = making;
    if (added !== undefined) return ""; // Said at the end of the list, where the button is
    if (isBusy && count) return `${count} so far. Looking for more rides…`;
    if (isBusy) return found.loops.length ? "Looking for more rides…" : "This takes a few seconds.";
    if (isOneWay && !found.loops.length) return "";
    if (count) {
      const here = found.loops.filter((loop) => loop.isGenerated).length;
      if (!here) return ""; // They don't fit this day.
      const which = found.loops.length > here ? `${here} of them` : here > 1 ? "them" : "it";
      const last = found.loops.filter((loop) => loop.isNew).length;
      const end = last ? ` The last ${last > 1 ? last : "one"} came later, marked “New”.` : "";
      return `Dryline made ${which} for your start and times.${end}`;
    }
    if (problem) return "";
    if (found.loops.length) return "Dryline found no more rides.";
    if (found.needed || found.unreachable?.length) return ""; // The warning says why.
    if (unusable.length) return ""; // The box below says why.
    if (found.avoids_unknown)
      return "Dryline found no good round trip on roads that are known to be open.";
    return `Dryline found no good round trip for your start and times. Try other times, or ${chosen ? "other passes" : "another start"}.`;
  });

  const added = $derived.by(() => {
    const { isBusy, added, problem } = making;
    if (added === undefined || problem) return "";
    if (isBusy) return "This takes a few seconds.";
    if (!added) return "Dryline found no more rides for your start and times.";
    return added > 1
      ? `${added} more rides are at the end of the list, marked “New”. The best of them comes first.`
      : "One more ride is at the end of the list, marked “New”.";
  });
  /** Which chosen passes fit can be different on another day, so only a new search can add rides. */
  const isElsewhen = $derived(chosen > 0 && !!found.searched);
  const canAdd = $derived(
    !isOneWay &&
      making.count > 0 &&
      (!chosen || making.isBusy || !!making.problem || !!found.has_others) &&
      (making.added === undefined
        ? !making.isBusy
        : making.isBusy || making.added > 0 || !!making.problem) &&
      !isFull &&
      !isElsewhen,
  );
  let end = $state<HTMLElement>();

  async function addMore() {
    if (making.isBusy || busy) return; // They would be for another day than the one that comes.
    await onfurther();
    if (making.added === undefined) return; // Another search has replaced this one.
    await tick();
    if (!canAdd) end?.focus({ preventScroll: true }); // The button is gone.
  }

  const unusable = $derived(found.not_usable ?? []);
  /** Their own warning already has the button. On another day, it has another one. */
  const asksUnknown = $derived(
    !found.searched && unusable.some(({ status, ban }) => status === "unknown" && !ban),
  );
  const asksClosed = $derived(
    !found.searched && unusable.some(({ status }) => status === "closed"),
  );
  /** Those of the rider have their own warning. */
  const otherClosed = $derived(
    closed.filter(({ name }) => found.searched || !unusable.some((one) => one.name === name)),
  );

  const closedNear = $derived(
    !includesClosed && !asksClosed
      ? nearest(
          closed.filter(({ status }) => status === "closed"),
          start,
        )
      : [],
  );
  const showsUnknown = $derived(
    !includesUnknown && !asksUnknown && (found.unknown.length > 0 || !!found.avoids_unknown),
  );
  /** Said together with the unknown passes. */
  const roads = $derived(roadsTold(found));

  const outlooks = $derived(found.loops.map((loop) => loop.forecast.outlook));

  /** One line, in the place of the one that is there during a search. */
  const order = $derived.by(() => {
    if (!outlooks.length || (making.isBusy && making.added === undefined)) return "";
    const isOver =
      !outlooks.includes("dry") && !outlooks.includes("within") && outlooks.includes("over");
    const limits = outlooks.includes("unknown")
      ? "None is sure to meet your weather limits."
      : "None meets your weather limits.";
    // The new ones are only ranked among themselves (FR14).
    const first = found.loops.some((loop) => loop.isNew) ? "Newest last." : "Best first.";
    return [isOver && limits, outlooks.length > 1 && first].filter(Boolean).join(" ");
  });

  /** In parts, the first loops are there while it looks for the others. */
  const isPart = $derived(making.added === undefined && making.count > 0);
  const holders = $derived.by(() => {
    if (!making.isBusy) return 0;
    if (isOneWay || chosen) return 3;
    return isPart ? Math.max(1, 5 - making.count) : 5;
  });
  /** Each card appears a little after the one above it, but not those that were there before. */
  function appear(_: Element, place: number) {
    const wait = prefersReducedMotion.current ? 0 : place * 45;
    const duration = wait + 220;
    // Not Svelte's own delay, which waits for a busy page while the map is drawn.
    return { duration, css: (t: number) => `opacity: ${Math.max(0, (t * duration - wait) / 220)}` };
  }
  const firstNew = $derived(
    Math.max(
      0,
      found.loops.findIndex((loop) => loop.isNew),
    ),
  );
</script>

{#snippet trouble()}
  <p class="problem" role="alert">
    Dryline couldn't make {making.added === undefined && !isPart ? "" : "more "}rides for your start
    and times. {making.problem}
  </p>
{/snippet}

<section aria-labelledby="loops-title">
  <h2 id="loops-title" tabindex="-1">
    {#if includesClosed && found.loops.some(isClosed)}
      {found.loops.length} ride{found.loops.length > 1 ? "s" : ""}, also over closed passes
    {:else if found.loops.length === 1}One ride fits your day
    {:else if found.loops.length}{found.loops.length} rides fit your day
    {:else if making.isBusy}Looking for rides…
    {:else if making.problem || found.is_partial}No rides to show
    {:else if found.unknown.length || found.avoids_unknown}No ride is known to be open
    {:else}No ride fits your day{/if}
  </h2>
  {#if found.loops.length || making.isBusy}{@render days()}{/if}

  <p role="status" class={{ hidden: !said && !order }}>
    <span class={{ hidden: order }}>{said}</span>
    {order}
  </p>
  <ChosenLeftOut
    passes={unusable}
    unreachable={found.unreachable ?? []}
    isTooLong={!!found.needed}
    {busy}
    searched={found.searched}
    {day}
    {includesClosed}
    onclosed={() => onclosed(true)}
    onunknown={() => onunknown(true)}
    {onday}
  />
  {#if !isElsewhen && found.unreachable?.length}
    <Warning title="No way to your passes">
      Dryline found no open road from your start to {found.unreachable.join(", ")}.
    </Warning>
  {/if}
  {#if !isElsewhen && found.needed}
    <Warning title="Your passes don't all fit">
      {unusable.length || found.unreachable?.length ? "The others together" : "Together, they"} need {duration(
        found.needed.riding_seconds,
      )} of riding{found.needed.break_seconds
        ? ` and ${duration(found.needed.break_seconds)} of breaks`
        : ""}.
      {found.loops.length
        ? "Each ride here says which ones it leaves out."
        : "Leave earlier, or ride longer."}
    </Warning>
  {/if}
  <ClosedOnDay passes={otherClosed} {start} {busy} {includesClosed} {onday} />
  {#if making.problem && making.added === undefined && !isPart}
    {@render trouble()}
  {/if}
  {#if isOneWay}
    {#if found.shortest}
      <p>
        The direct way takes {duration(found.shortest.riding_seconds)} of riding{found.shortest
          .break_seconds
          ? ` and ${duration(found.shortest.break_seconds)} of breaks`
          : ""}. Leave earlier, or ride longer.
      </p>
    {/if}
  {:else if found.is_partial}
    <p class="problem" role="alert">The rides picked by hand can't be shown right now.</p>
  {:else if !chosen && !found.available && !making.isBusy}
    <p>Rides picked by hand can appear here too, but none has been published so far.</p>
  {:else if !found.loops.length && !making.isBusy && !found.unknown.length && found.shortest}
    <p>
      The shortest one picked by hand is {found.shortest.name}. It takes
      {duration(found.shortest.riding_seconds)} of riding{found.shortest.break_seconds
        ? ` and ${duration(found.shortest.break_seconds)} of breaks`
        : ""}. Leave earlier, ride longer, or start closer to it.
    </p>
  {/if}
  {#if !found.loops.length && !making.isBusy}
    {#each found.closed as loop (loop.name)}
      <p>
        Left out: {loop.name}.
        {#each loop.passes as pass (pass.name)}
          {#each reasons(pass) as { text, source } (text)}
            {pass.name} is {text}, {#if isLink(source)}<a href={source}>
                source
              </a>{:else}{"reported by the Federal Roads Office"}{/if}.{" "}
          {/each}
        {/each}
        {#if loop.road_updated && !loop.passes.length}
          A road on the way is closed, as of {longDate(loop.road_updated)}, reported by the Federal
          Roads Office.
        {/if}
      </p>
    {/each}
  {/if}

  <ul class={["cards", { busy }]} inert={busy}>
    {#each found.loops as loop, i (loop.id)}
      <li animate:flip={{ duration: prefersReducedMotion.current ? 0 : 280 }}>
        <!-- Not when the mouse enters, because Tab can scroll another card under a resting mouse. -->
        <button
          id="open-{loop.id}"
          type="button"
          class={["choice", { mapped: hasMaps }]}
          aria-current={selected?.id === loop.id}
          onclick={(event) => open(loop, event)}
          onmousemove={() => (pointed = loop)}
          onmouseleave={() => leave(loop)}
          onfocus={() => (pointed = loop)}
          onblur={() => leave(loop)}
        >
          <span class="content" in:appear={i - firstNew}>
            <span class="title">
              <!-- Screen readers get the full name, and the full times below. -->
              <span class="heading-sm">
                {#if shortName(loop.name) !== loop.name}
                  <span class="hidden">{loop.name.replace(shortName(loop.name), "").trim()}</span>
                {/if}
                {shortName(loop.name)}
              </span>
              <svg viewBox="0 0 24 24" role="img" aria-label="Details">
                <path d="M5 12h14m-6-6 6 6-6 6" />
              </svg>
            </span>
            <span class="row meta-small">
              <b class="data">
                {clock(loop.forecast.departure)}
                <span aria-hidden="true">–</span> <span class="hidden">to around</span>
                {clock(loop.forecast.back)}
              </b>
              <span>
                <Measured
                  text="{duration(loop.riding_seconds)} riding, {kilometres(loop.metres)}"
                />
              </span>
            </span>
            <span class="meta-small">{outlook(loop, true)}</span>
            {#if loop.isGenerated}<span class="hidden">Made by Dryline.</span>{/if}
            {#if !loop.isGenerated || loop.isNew || loop.draft}
              <span class="row">
                {#if loop.isNew}<span class="new label">New</span>{/if}
                <Tag {loop} />
              </span>
            {/if}
            <OverPasses {loop} />
            {#if loop.dead_end_metres}
              <span class="meta-small">
                {kilometres(loop.dead_end_metres)} there and back on the same road.
              </span>
            {/if}
            {#if hasMaps}<span class="picture"><CardMap line={loop.line} /></span>{/if}
            <Dangers {loop} />
          </span>
        </button>
      </li>
    {/each}
    <!-- By their place from the end, so that a new card takes the place of the first one. -->
    {#each Array.from({ length: holders }, (_, i) => holders - i) as left (left)}
      <li class={["holder pulse", { mapped: hasMaps }]} aria-hidden="true">
        <i class="placeholder"></i><i class="placeholder"></i><i class="placeholder"></i>
      </li>
    {/each}
  </ul>
  {#if hasMaps && found.loops.length}
    <p class="credit">
      Maps <a href="https://www.swisstopo.admin.ch">© swisstopo</a>, routes
      <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>
    </p>
  {/if}
  <!-- Below the loops, so that they keep their place. -->
  {#if making.problem && (making.added !== undefined || isPart)}
    {@render trouble()}
  {/if}
  <p role="status" tabindex="-1" class={{ hidden: !added }} bind:this={end}>{added}</p>
  {#if canAdd}
    <button type="button" class="control" aria-disabled={making.isBusy || busy} onclick={addMore}>
      {making.isBusy ? "Looking for more rides…" : chosen ? "Show more" : "Show 5 more"}
    </button>
  {:else if isElsewhen && !unusable.length && !found.unreachable?.length && !found.needed}
    <button
      id="chosen-day"
      type="button"
      class="control"
      disabled={busy}
      onclick={() => onday(day, "chosen-day")}
    >
      Search again for {dayName(day)}
    </button>
  {/if}
  <!-- Where the rider asked for them, so that the list stays where it is. -->
  {#if includesClosed}
    <Warning title="Closed passes included">
      You can't ride those with a red “Closed” label now.
      {#snippet action()}
        <button
          id="leave-closed"
          type="button"
          class="control"
          disabled={busy}
          onclick={() => onclosed(false)}
        >
          Leave closed passes out
        </button>
      {/snippet}
    </Warning>
  {/if}
  {#if includesUnknown}
    <Warning title="Unknown passes included">
      They can be closed, or have snow and ice.
      {#if includesClosed}To leave them out, leave closed passes out first.{/if}
      {#snippet action()}
        <!-- A search with closed passes always has the unknown ones too. -->
        {#if !includesClosed}
          <button
            id="leave-unknown"
            type="button"
            class="control"
            disabled={busy}
            onclick={() => onunknown(false)}
          >
            Leave unknown passes out
          </button>
        {/if}
      {/snippet}
    </Warning>
  {/if}
  <!-- With rides in the list, the map marks the closed passes, with their date and source. -->
  {#if !found.loops.length && !making.isBusy}
    <ClosedNear near={closedNear} {busy} onplan={() => onclosed(true)} />
  {/if}
  {#if showsUnknown}
    <Warning title={roads ? "Not all roads are known" : "Pass status unknown"}>
      {roads ? `${roads} ` : ""}Some rides are left out{roads ? ", because their" : ". Their"} passes
      can be closed, or have snow and ice.
      {#snippet action()}
        <button
          id="show-unknown"
          type="button"
          class="control"
          disabled={busy}
          onclick={() => onunknown(true)}
        >
          {busy ? "Looking for rides…" : "Include unknown passes"}
        </button>
      {/snippet}
    </Warning>
  {/if}
  {#if found.loops.length && closedNear.length}
    <button
      id="plan-closed"
      type="button"
      class="quiet"
      disabled={busy}
      onclick={() => onclosed(true)}
    >
      Plan with closed passes
    </button>
  {/if}
  {#if !showsUnknown}<ClosedRoads {found} />{/if}
  <Sources {found} loops={found.loops} />
</section>

<style>
  section {
    display: grid;
    gap: var(--space-3);
  }

  h2 {
    font: var(--text-title);
  }

  p {
    font: var(--text-meta-small);
  }

  ul {
    display: grid;
    gap: var(--space-3);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .cards {
    transition: opacity 160ms ease;
  }

  .busy {
    opacity: 0.5;
  }

  .content {
    display: grid;
    gap: 0.375rem;
  }

  /* As high as most cards */
  .holder {
    display: grid;
    align-content: start;
    gap: var(--space-3);
    height: 10.75rem;
    padding: var(--space-4) var(--space-3);
    border: 1px solid var(--hairline);
    border-radius: var(--radius);
  }

  .holder i {
    width: 60%;
    height: 1rem;
  }

  .holder i:first-child {
    width: 80%;
    height: 1.5rem;
  }

  .holder.mapped {
    height: 19.5rem;
    padding-top: calc(140px + var(--space-4));
    background: linear-gradient(var(--hairline) 140px, transparent 0);
  }

  .choice {
    display: block;
    width: 100%;
    min-height: var(--control-height);
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    background: var(--canvas);
    color: var(--ink);
    text-align: left;
    cursor: pointer;
  }

  .choice[aria-current="true"] {
    border-color: var(--ink);
    background: linear-gradient(var(--accent) 0 0) no-repeat 0 / 4px 100% var(--canvas-soft);
  }

  /* First for the eye. Screen readers get the name of the ride first. */
  .picture {
    order: -1;
    margin: calc(-1 * var(--space-3)) calc(-1 * var(--space-3)) 0.25rem;
  }

  .mapped {
    overflow: hidden;
  }

  /* The map would cover half of the line. The border and the background are enough. */
  .choice.mapped[aria-current="true"] {
    background-image: none;
  }

  .credit {
    color: var(--ink-muted);
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.25rem var(--space-2);
  }

  .heading-sm {
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .title {
    display: flex;
    gap: var(--space-2);
    justify-content: space-between;
  }

  svg {
    flex: none;
    width: 1.25rem;
    height: 1.25rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
    stroke-linejoin: round;
  }

  .new {
    padding: 0.125rem var(--space-2);
    border: 1px solid var(--ink);
    border-radius: var(--radius-sm);
    font-weight: 600;
  }

  @media (hover: hover) and (pointer: fine) {
    /* Only the colour, so that the chosen one keeps its line. */
    .choice:hover {
      background-color: var(--canvas-soft);
    }
  }
</style>
