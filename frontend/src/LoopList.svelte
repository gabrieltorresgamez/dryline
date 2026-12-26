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
  import Warning from "./Warning.svelte";

  let {
    found,
    busy,
    making,
    onunknown,
    actions,
    selected = $bindable(),
  }: {
    found: Suggestions;
    busy: boolean;
    /** Loops that Dryline makes for this ride, besides the ones picked by hand. */
    making: Making;
    onunknown: () => void;
    /** What the rider can do with the selected loop. */
    actions: Snippet<[Loop]>;
    selected: Loop | null;
  } = $props();

  const said = $derived.by(() => {
    const { isBusy, count, problem } = making;
    if (isBusy) return found.loops.length ? "Looking for more loops…" : "This takes a few seconds.";
    const made = "made by Dryline for your start and times, not picked by hand.";
    if (count && count === found.loops.length) return `M${made.slice(1)}`;
    if (count) return `${count === 1 ? "One of them is" : `${count} of them are`} ${made}`;
    if (problem || found.loops.length) return "";
    if (found.avoids_unknown)
      return "Dryline found no good round trip on roads that are known to be open.";
    return "Dryline found no good round trip for your start and times. Try other times, or another start.";
  });

  const outlooks = $derived(found.loops.map((loop) => loop.forecast.outlook));
</script>

<section aria-labelledby="loops-title">
  <h2 id="loops-title" tabindex="-1">
    {#if found.loops.length === 1}One loop fits your day
    {:else if found.loops.length}{found.loops.length} loops fit your day
    {:else if making.isBusy}Looking for loops…
    {:else if making.problem || found.is_partial}No loops to show
    {:else if found.unknown.length || found.avoids_unknown}No loop is known to be open
    {:else}No loop fits your day{/if}
  </h2>

  <p role="status" class={{ hidden: !said }}>{said}</p>
  {#if making.problem}
    <p class="problem" role="alert">
      Dryline couldn't make loops for your start and times. {making.problem}
    </p>
  {/if}
  {#if found.is_partial}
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
          ? "Looking for loops…"
          : found.unknown.length
            ? "Show them anyway"
            : "Use them anyway"}
      </button>
    </div>
  {/if}

  {#if outlooks.length && !outlooks.includes("dry") && outlooks.includes("wet")}
    <p>
      {outlooks.includes("unknown") ? "No loop is sure to stay dry." : "No loop stays dry."}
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
          <LoopFacts {loop} />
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
