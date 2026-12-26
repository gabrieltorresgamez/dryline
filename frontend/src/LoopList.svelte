<script lang="ts">
  import type { Loop, Ride, Suggestions } from "./api";
  import { duration, kilometres, longDate } from "./format";
  import Export from "./Export.svelte";
  import Warning from "./Warning.svelte";
  import { warnings } from "./warnings";
  import { clock, dayAndClock, outlook } from "./weather";

  let {
    ride,
    found,
    busy,
    onunknown,
    selected = $bindable(),
  }: {
    ride: Ride;
    found: Suggestions;
    busy: boolean;
    onunknown: () => void;
    selected: Loop | null;
  } = $props();

  const isLink = (source: string | null) => /^https?:/.test(source ?? "");
  const open = (loop: Loop) => loop.passes.filter((pass) => pass.status === "open" && pass.source);

  const outlooks = $derived(found.loops.map((loop) => loop.forecast.outlook));
  const fetched = $derived(found.loops.flatMap((loop) => loop.forecast.fetched ?? []).sort());
</script>

<section aria-labelledby="loops-title">
  <h2 id="loops-title" tabindex="-1">
    {#if found.loops.length === 1}One loop fits your day
    {:else if found.loops.length}{found.loops.length} loops fit your day
    {:else if found.unknown.length}No loop is known to be open
    {:else if !found.available}There are no loops yet
    {:else}No loop fits your day{/if}
  </h2>

  {#if !found.available}
    <p>Loops are picked by hand, and none has been published so far.</p>
  {:else if !found.loops.length && !found.unknown.length && found.shortest}
    <p>
      The shortest from here is {found.shortest.name}. It takes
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
  {#if found.unknown.length}
    <div class="unknown">
      <Warning title="Pass status unknown">
        {found.unknown.length === 1 ? "One loop is" : `${found.unknown.length} loops are`} left out, because
        nobody has checked lately whether these passes are open:
        {[...new Set(found.unknown.flatMap((loop) => loop.passes))].join(", ")}. The roads can be
        closed, or have snow and ice.
      </Warning>
      <button id="show-unknown" type="button" class="control" disabled={busy} onclick={onunknown}>
        {busy ? "Looking for loops…" : "Show them anyway"}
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
          aria-pressed={selected?.id === loop.id}
          onclick={() => (selected = loop)}
        >
          <span class="heading-sm">
            {loop.name}{#if loop.draft}<span class="draft label">Draft</span>{/if}
          </span>
          <span class="facts meta-small">
            {kilometres(loop.metres)}, {duration(loop.riding_seconds)} riding,
            {loop.break_seconds ? `${duration(loop.break_seconds)} breaks` : "no breaks"}.
          </span>
          <span class="meta-small">
            {loop.forecast.outlook === "unknown" ? "Leave" : "Best departure"}
            {clock(loop.forecast.departure)}, back around
            {clock(loop.forecast.back)}.
          </span>
          <span class="meta-small">{outlook(loop)}</span>
        </button>
        {#if selected?.id === loop.id}
          <p>{loop.description}</p>
        {/if}
        {#each warnings(loop) as warning (warning.title)}
          <Warning title={warning.title}>{warning.text}</Warning>
        {/each}
        {#if selected?.id === loop.id}
          {#each open(loop) as pass (pass.name)}
            <p class="meta-small">
              {pass.name}: open, as of {longDate(pass.date!)}, <a href={pass.source}>source</a>.
            </p>
          {/each}
          <Export {loop} {ride} />
        {/if}
      </li>
    {/each}
  </ul>
  {#if found.loops.length}
    {#if fetched.length}
      <p>
        <a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a>, from
        <a href="https://www.meteoswiss.admin.ch">MeteoSwiss</a> models (<a
          href="https://creativecommons.org/licenses/by/4.0/"
        >
          CC BY 4.0
        </a>), fetched on {dayAndClock(fetched[0]!)}. A forecast can be wrong, and more so for later
        days.
      </p>
    {/if}
    <p>Dryline only knows the passes named here. Check any others on your way yourself.</p>
  {/if}
  {#if found.closures_checked}
    {#if found.closures_old}
      <Warning title="Old list of closed roads">
        A road on your way can have been closed since then.
      </Warning>
    {/if}
    <p>
      Closed roads checked on {dayAndClock(found.closures_checked)}. The list is incomplete. Data
      source: Federal Roads Office (FEDRO) Traffic Data Platform (TDP).
    </p>
  {:else if found.available}
    <p>The list of closed roads isn't available right now, so a road on your way can be closed.</p>
  {/if}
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

  li > button:first-child {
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

  li > button[aria-pressed="true"] {
    border-color: var(--ink);
    background: var(--canvas-soft);
    box-shadow: inset 0 0 0 1px var(--ink);
  }

  @media (hover: hover) and (pointer: fine) {
    li > button:first-child:hover {
      background: var(--canvas-soft);
    }
  }

  .facts {
    color: var(--ink-muted);
    font-variant-numeric: tabular-nums;
  }

  .draft {
    margin-left: var(--space-2);
    padding: 0.125rem var(--space-2);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }
</style>
