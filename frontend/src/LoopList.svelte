<script module lang="ts">
  export interface Making {
    isBusy: boolean;
    count: number;
    problem: string;
  }
</script>

<script lang="ts">
  import type { Loop, Suggestions } from "./api";
  import { duration, isLink, kilometres, longDate } from "./format";
  import Sources from "./Sources.svelte";
  import { isBetter, isTrouble } from "./trip";
  import Tag from "./Tag.svelte";
  import Warning from "./Warning.svelte";
  import { onCard } from "./warnings";
  import { clock, outlook } from "./weather";

  let {
    found,
    busy,
    making,
    isOneWay,
    isRest = false,
    onunknown,
    selected,
    onopen,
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
    /** The one on the map. */
    selected: Loop | null;
    onopen: (loop: Loop) => void;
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
    if (count) {
      const which = found.loops.length > count ? `${count} of them` : count > 1 ? "them" : "it";
      return `Dryline made ${which} for your start and times.`;
    }
    if (problem || found.loops.length) return "";
    if (found.avoids_unknown)
      return "Dryline found no good round trip on roads that are known to be open.";
    return "Dryline found no good round trip for your start and times. Try other times, or another start.";
  });

  /** The label on each card says it too. */
  const isObvious = $derived(!isRest && !making.isBusy && making.count > 0);
  const MOST = 3; // Warnings on a card. The ride itself names all of them.
  const cards = $derived(found.loops.map((loop) => ({ loop, ...onCard(loop, MOST) })));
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

  <p role="status" class={{ hidden: !said || isObvious }}>{said}</p>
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
    <Warning title="Pass status unknown">
      {#if found.unknown.length}
        {found.unknown.length === 1 ? "One loop is" : `${found.unknown.length} loops are`} left out, because
        nobody has checked lately whether these passes are open:
        {[...new Set(found.unknown.flatMap((loop) => loop.passes))].join(", ")}.
      {:else}
        Dryline avoids some passes and high roads near you, because nobody has checked lately
        whether they are open.
      {/if}
      The roads can be closed, or have snow and ice.
      {#snippet action()}
        <button id="show-unknown" type="button" class="control" disabled={busy} onclick={onunknown}>
          {busy
            ? `Looking for ${what}s…`
            : found.unknown.length
              ? "Show them anyway"
              : "Use them anyway"}
        </button>
      {/snippet}
    </Warning>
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
    {#each cards as { loop, shown, more } (loop.id)}
      <li>
        <button
          id="open-{loop.id}"
          type="button"
          class="choice"
          aria-current={selected?.id === loop.id}
          onclick={() => onopen(loop)}
        >
          <span class="title">
            <span class="heading-sm">{loop.name}</span>
            <svg viewBox="0 0 24 24" role="img" aria-label="Details">
              <path d="M5 12h14m-6-6 6 6-6 6" />
            </svg>
          </span>
          <span class="row meta-small">
            {kilometres(loop.metres)}, {duration(loop.riding_seconds)} riding
            <Tag {loop} />
          </span>
          <span class="meta-small">
            {clock(loop.forecast.departure)} to around {clock(loop.forecast.back)}. {outlook(loop)}
          </span>
          {#if shown.length}
            <span class="dangers label">
              {#each shown as danger (danger)}
                <span>
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M12 4 2.5 20h19L12 4Zm0 6v5m0 2v1" />
                  </svg>
                  {danger}
                </span>
              {/each}
              {#if more}
                <span class="rest">+{more} more</span>
              {/if}
            </span>
          {/if}
        </button>
      </li>
    {/each}
  </ul>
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

  .choice {
    display: grid;
    gap: 0.375rem;
    width: 100%;
    min-height: var(--control-height);
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--canvas);
    color: var(--ink);
    text-align: left;
    cursor: pointer;
  }

  .choice[aria-current="true"] {
    border-color: var(--ink);
    background: var(--canvas-soft);
    box-shadow: inset 4px 0 0 var(--accent);
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.25rem var(--space-2);
    font-variant-numeric: tabular-nums;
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

  .dangers {
    display: flex;
    flex-wrap: wrap;
    gap: 0.375rem;
  }

  .dangers .rest {
    padding-left: var(--space-2);
    border-color: var(--border);
  }

  .dangers span {
    display: flex;
    gap: 0.25rem;
    align-items: center;
    min-width: 0;
    padding: 0.125rem var(--space-2) 0.125rem 0.25rem;
    border: 1px solid var(--ink);
    border-radius: var(--radius-sm);
    background: var(--canvas);
    font-weight: 600;
  }

  @media (hover: hover) and (pointer: fine) {
    .choice:hover {
      background: var(--canvas-soft);
    }
  }
</style>
