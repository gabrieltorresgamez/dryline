<script module lang="ts">
  export interface Making {
    isBusy: boolean;
    count: number;
    problem: string;
  }
</script>

<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Loop, Suggestions } from "./api";
  import { duration, isLink, longDate } from "./format";
  import LoopDetails from "./LoopDetails.svelte";
  import LoopFacts from "./LoopFacts.svelte";
  import Sources from "./Sources.svelte";
  import { isBetter, isTrouble } from "./trip";
  import Warning from "./Warning.svelte";

  let {
    found,
    busy,
    making,
    isOneWay,
    isRest = false,
    onunknown,
    actions,
    selected = $bindable(),
  }: {
    found: Suggestions;
    busy: boolean;
    /** Loops that Dryline makes for this ride, besides the ones picked by hand. */
    making: Making;
    /** All of them are ways to another place, made by Dryline. */
    isOneWay: boolean;
    /** The first one that Dryline didn't make is the rest of a ride that has begun. */
    isRest?: boolean;
    onunknown: () => void;
    /** What the rider can do with the selected loop. */
    actions: Snippet<[Loop]>;
    selected: Loop | null;
  } = $props();

  const said = $derived.by(() => {
    const { isBusy, count, problem } = making;
    if (isRest) {
      const plan = found.loops.find((loop) => loop.id === "rest")!;
      if (!isTrouble(plan)) return "Nothing on it needs your attention. Stay on your ride.";
      if (isBusy) return "Looking for ways with better weather…";
      if (problem) return "";
      return isBetter(found.loops[0]!, plan)
        ? "There is something better than riding on as planned now. The best comes first."
        : "Dryline found nothing better than riding on as planned now.";
    }
    if (isOneWay && !isBusy) return "";
    if (isBusy)
      return found.loops.length ? `Looking for more ${what}s…` : "This takes a few seconds.";
    const made = "made by Dryline for your start and times, not picked by hand.";
    if (count && count === found.loops.length) return `M${made.slice(1)}`;
    if (count) return `${count === 1 ? "One of them is" : `${count} of them are`} ${made}`;
    if (problem || found.loops.length) return "";
    if (found.avoids_unknown)
      return "Dryline found no good round trip on roads that are known to be open.";
    return "Dryline found no good round trip for your start and times. Try other times, or another start.";
  });

  const what = $derived(isOneWay ? "ride" : "loop");
  const outlooks = $derived(found.loops.map((loop) => loop.forecast.outlook));
</script>

<section aria-labelledby="loops-title">
  <h2 id="loops-title" tabindex="-1">
    {#if isRest}The rest of your ride
    {:else if found.loops.length === 1}One {what} fits your day
    {:else if found.loops.length}{found.loops.length} {what}s fit your day
    {:else if making.isBusy}Looking for {what}s…
    {:else if making.problem || found.is_partial}No {what}s to show
    {:else if found.unknown.length || found.avoids_unknown}No {what} is known to be open
    {:else}No {what} fits your day{/if}
  </h2>

  <p role="status" class={{ hidden: !said }}>{said}</p>
  {#if making.problem}
    <p class="problem" role="alert">
      Dryline couldn't make {what}s for your start and times. {making.problem}
    </p>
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
    <p class="problem" role="alert">The loops picked by hand can't be shown right now.</p>
  {:else if !found.available && !making.isBusy}
    <p>Loops picked by hand can appear here too, but none has been published so far.</p>
  {:else if !found.loops.length && !making.isBusy && !found.unknown.length && found.shortest}
    <p>
      The shortest one picked by hand is {found.shortest.name}. It takes
      {duration(found.shortest.riding_seconds)} of riding{found.shortest.break_seconds
        ? ` and ${duration(found.shortest.break_seconds)} of breaks`
        : ""}. Leave earlier, ride longer, or start closer to it.
    </p>
  {/if}
  {#each found.closed as loop (loop.name)}
    <p>
      Left out: {loop.name}.
      {#each loop.passes as pass (pass.name)}
        {pass.name} is closed, as of {longDate(pass.date!)}, {#if isLink(pass.source)}<a
            href={pass.source}
          >
            source
          </a>{:else}reported by the Federal Roads Office{/if}.
      {/each}
      {#if loop.road_updated && !loop.passes.length}
        A road on the way is closed, as of {longDate(loop.road_updated)}, reported by the Federal
        Roads Office.
      {/if}
    </p>
  {/each}
  {#if found.unknown.length || found.avoids_unknown}
    <div class="unknown">
      <Warning title="Pass status unknown">
        {#if found.unknown.length}
          {found.unknown.length === 1 ? "One loop is" : `${found.unknown.length} loops are`} left out,
          because nobody has checked lately whether these passes are open:
          {[...new Set(found.unknown.flatMap((loop) => loop.passes))].join(", ")}.
        {:else}
          Dryline avoids some passes and high roads near you, because nobody has checked lately
          whether they are open.
        {/if}
        The roads can be closed, or have snow and ice.
      </Warning>
      <button id="show-unknown" type="button" class="control" disabled={busy} onclick={onunknown}>
        {busy
          ? `Looking for ${what}s…`
          : found.unknown.length
            ? "Show them anyway"
            : "Use them anyway"}
      </button>
    </div>
  {/if}

  {#if !isRest && outlooks.length && !outlooks.includes("dry") && !outlooks.includes("within") && outlooks.includes("over")}
    <p>
      {outlooks.includes("unknown")
        ? `No ${what} is sure to meet your weather limits.`
        : `No ${what} meets your weather limits.`}
      The ones with the fewest gaps and warnings come first, then the driest.
    </p>
  {/if}

  <ul>
    {#each found.loops as loop (loop.id)}
      <li>
        <button
          type="button"
          class="choice"
          aria-pressed={selected?.id === loop.id}
          onclick={() => (selected = loop)}
        >
          <span class="heading-sm">
            {loop.name}{#if loop.draft}<span class="draft label">Draft</span>{/if}
          </span>
          <LoopFacts {loop} {isOneWay} isFixed={loop.id === "rest"} />
        </button>
        <LoopDetails {loop} isSelected={selected?.id === loop.id}>
          {@render actions(loop)}
        </LoopDetails>
      </li>
    {/each}
  </ul>
  <Sources {found} />
</section>

<style>
  section {
    display: grid;
    gap: var(--space-5);
  }

  h2 {
    font: var(--text-title);
  }

  p {
    font: var(--text-meta);
  }

  .unknown {
    display: grid;
    gap: var(--space-3);
  }

  ul {
    display: grid;
    gap: var(--space-6);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: grid;
    gap: var(--space-3);
  }

  .choice {
    display: grid;
    gap: var(--space-2);
    width: 100%;
    min-height: var(--control-height);
    padding: var(--space-3) var(--space-4);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--canvas);
    color: var(--ink);
    text-align: left;
    cursor: pointer;
  }

  .choice[aria-pressed="true"] {
    border-color: var(--ink);
    background: var(--canvas-soft);
    box-shadow: inset 0 0 0 1px var(--ink);
  }

  @media (hover: hover) and (pointer: fine) {
    .choice:hover {
      background: var(--canvas-soft);
    }
  }

  .draft {
    margin-left: var(--space-2);
    padding: 0.125rem var(--space-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }
</style>
