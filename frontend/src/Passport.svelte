<script lang="ts">
  import { untrack } from "svelte";
  import { onMap, OUTLINE } from "./outline";
  import { byName, type Pass, PASSES, search, toPassportLink } from "./passport";

  let {
    stamps,
    news,
    problem,
    onstamp,
    onclose,
  }: {
    /** The ids of the ridden passes. */
    stamps: string[];
    /** What a link has added. */
    news: string;
    problem: string;
    /** Adds the stamp, or removes it. */
    onstamp: (id: string) => void;
    onclose: () => void;
  } = $props();

  const FEW = 12;
  const VIEWS = ["To ride", "Ridden"] as const;

  const isRidden = ({ id }: Pass) => stamps.includes(id);
  const ridden = $derived(byName.filter(isRidden));

  /** The ridden ones on top. */
  const dots = $derived(
    PASSES.map((one) => ({ id: one.id, at: onMap(one.lon, one.lat), isIn: isRidden(one) })).sort(
      (a, b) => Number(a.isIn) - Number(b.isIn),
    ),
  );

  let view = $state<(typeof VIEWS)[number]>("To ride");
  let text = $state("");
  let showsAll = $state(false);
  let told = $state("");
  let shownLink = $state("");

  /** Fixed until the view changes, so that a wrong tap can be undone in the same place. */
  const open = (isRiddenView: boolean) => byName.filter((one) => isRidden(one) === isRiddenView);
  let passes = $state.raw(untrack(() => open(false)));

  // A link can add stamps while this is open.
  $effect(() => {
    void news;
    untrack(change);
  });

  function change() {
    passes = open(view === "Ridden");
    text = "";
    showsAll = false;
  }

  const matches = $derived(search(passes, text));
  const shown = $derived(
    view === "Ridden" || showsAll || text.trim() || matches.length <= FEW + 3
      ? matches
      : matches.slice(0, FEW),
  );
  const elsewhere = $derived(matches.length ? [] : search(ridden, text));

  function stamp(pass: Pass) {
    shownLink = told = ""; // It has other passes.
    onstamp(pass.id);
  }

  async function copy() {
    const link = toPassportLink(stamps, location.origin + location.pathname);
    shownLink = link;
    try {
      await navigator.clipboard.writeText(link);
      told = "Link copied. Keep it somewhere safe, or open it on your other device.";
    } catch {
      told = "The link can't be copied on its own. Copy it from the field below."; // Without HTTPS.
    }
  }
</script>

<section aria-labelledby="passport-title">
  <button type="button" class="control back" onclick={onclose}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
    Back
  </button>
  <div>
    <h1 id="passport-title" tabindex="-1">Your passport</h1>
    <p class="muted" role="status">
      {ridden.length} of {PASSES.length} ridden{news && `. ${news}`}
    </p>
  </div>
  <figure>
    <svg
      class="map"
      viewBox="3 3 313 202"
      role="img"
      aria-label="Map of Switzerland. {ridden.length} of {PASSES.length} passes are ridden. The lists name them."
    >
      <path d={OUTLINE} />
      {#each dots as { id, at, isIn } (id)}
        <circle cx={at[0]} cy={at[1]} r={isIn ? 5 : 3} class={{ ridden: isIn }} />
      {/each}
    </svg>
    <figcaption class="muted">
      Filled: ridden. Empty: to ride. Map: <a href="https://www.swisstopo.admin.ch">
        ©&nbsp;swisstopo
      </a>
    </figcaption>
  </figure>

  <div class="segments" role="radiogroup" aria-label="Show">
    {#each VIEWS as name (name)}
      <label>
        <input type="radio" name="passes" value={name} bind:group={view} onchange={change} />
        <span>{name}</span>
      </label>
    {/each}
  </div>

  {#if view === "To ride" && passes.length}
    <label class="find">
      <span class="hidden">Find a pass</span>
      <input
        class="control"
        type="search"
        placeholder="Find a pass"
        autocomplete="off"
        bind:value={text}
      />
    </label>
  {/if}
  {#if shown.length}
    <ul>
      {#each shown as pass (pass.id)}
        <li>
          <button
            type="button"
            class={{ ridden: isRidden(pass) }}
            aria-pressed={isRidden(pass)}
            onclick={() => stamp(pass)}
          >
            <span class="name" lang="de">{pass.name}</span>
            <span class="mark" aria-hidden="true">{isRidden(pass) ? "ridden" : ""}</span>
          </button>
        </li>
      {/each}
    </ul>
    {#if shown.length < matches.length}
      <button type="button" class="quiet" onclick={() => (showsAll = true)}>
        Show all {matches.length}
      </button>
    {/if}
  {:else if text.trim()}
    <p role="status">
      {elsewhere.length
        ? `You have already ridden ${elsewhere.map(({ name }) => name).join(", ")}.`
        : "Dryline knows no pass with this name."}
    </p>
  {:else}
    <p>
      {view === "Ridden"
        ? "No stamps yet. Tap a pass under “To ride” once you have ridden it."
        : "You have ridden all of them."}
    </p>
  {/if}
  <p class="muted">A stamp says nothing about whether the pass is open.</p>
  {#if problem}<p class="problem" role="alert">{problem}</p>{/if}

  {#if ridden.length}<div class="copy">
      <h2 class="heading-sm">Keep a copy</h2>
      <p>Your passes are only on this device, and this link adds them on another one.</p>
      <button type="button" class="control" onclick={copy}>Copy my passport link</button>
      <p role="status" class={{ hidden: !told }}>{told}</p>
      {#if shownLink}
        <input
          class="control"
          type="text"
          readonly
          aria-label="Your passport link"
          value={shownLink}
          onfocus={(event) => event.currentTarget.select()}
        />
      {/if}
    </div>{/if}
</section>

<style>
  section,
  .copy {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-4);
  }

  h1 {
    font: var(--text-title);
    outline: none;
  }

  p,
  figcaption {
    font: var(--text-meta-small);
  }

  /* In sight, and nothing moves when it comes. */
  .problem {
    position: var(--go-position);
    z-index: 1;
    bottom: var(--space-2);
    background: var(--canvas);
  }

  .muted {
    color: var(--ink-muted);
  }

  .back {
    display: flex;
    gap: var(--space-2);
    align-items: center;
    justify-self: start;
  }

  .back svg {
    width: 1.25rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }

  ul {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(6rem, 100%), 1fr));
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li button {
    display: grid;
    align-content: center;
    justify-items: center;
    width: 100%;
    min-height: 4.5rem;
    padding: 0.25rem;
    border: 1px dashed var(--border);
    border-radius: var(--radius);
    background: none;
    color: var(--ink-muted);
    font: var(--text-meta-small);
    cursor: pointer;
  }

  @media (prefers-reduced-motion: no-preference) {
    li button {
      transition:
        scale 180ms var(--ease-out),
        rotate 180ms var(--ease-out);
    }

    li button:active {
      scale: 0.94;
    }
  }

  .name {
    max-width: 100%;
    font-weight: 600;
    line-height: 1.2;
    hyphens: auto;
    overflow-wrap: anywhere;
    text-align: center;
  }

  /* As high as with the word, so that nothing moves. */
  .mark {
    min-height: 1.45em;
    font: var(--text-label);
  }

  li .ridden {
    border: 2px solid var(--ink);
    background: var(--canvas-soft);
    color: var(--ink);
    rotate: -1.5deg;
  }

  li:nth-child(even) .ridden {
    rotate: 1.5deg;
  }

  @media (hover: hover) and (pointer: fine) {
    li button:hover {
      background: var(--canvas-soft);
    }
  }

  figure {
    display: grid;
    gap: var(--space-2);
    margin: 0;
  }

  .map path {
    fill: var(--canvas-soft);
    stroke: var(--border);
    stroke-width: 0.6;
  }

  circle {
    fill: var(--canvas);
    stroke: var(--ink);
    stroke-width: 0.9;
  }

  circle.ridden {
    fill: var(--ink);
    stroke: var(--canvas);
  }

  .copy {
    gap: var(--space-2);
    padding-top: var(--space-4);
    border-top: 1px solid var(--hairline);
  }

  .copy button {
    justify-self: start;
  }
</style>
