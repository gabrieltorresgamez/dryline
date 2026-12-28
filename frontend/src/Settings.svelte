<script lang="ts">
  import { message } from "./api";
  import { type Copy, readCopy } from "./copy";
  import { save } from "./gpx";
  import { everything } from "./saved";

  let {
    hasAny,
    isSimple,
    onview,
    ondeleteall,
    oncopy,
  }: {
    /** Whether anything is kept on this device. */
    hasAny: boolean;
    isSimple: boolean;
    onview: (isSimple: boolean) => void;
    ondeleteall: () => void;
    /** Says what was added, or null if there is no room. */
    oncopy: (copy: Copy) => string | null;
  } = $props();

  let isSure = $state(false);
  let told = $state("");
  let problem = $state("");
  let panel: HTMLElement;

  function deleteAll() {
    if (!isSure) return (isSure = true);
    panel.hidePopover?.();
    ondeleteall();
  }

  async function load({ currentTarget: field }: Event & { currentTarget: HTMLInputElement }) {
    const [file] = field.files!;
    field.value = ""; // So that the same file can be chosen again.
    if (!file) return;
    told = problem = "";
    try {
      told = oncopy(await readCopy(file)) ?? "";
      if (!told) problem = "This browser has no room for the copy, so nothing was added.";
    } catch (error) {
      problem = message(error);
    }
  }
</script>

<button
  type="button"
  class="control"
  popovertarget="settings"
  aria-label="Settings"
  title="Settings"
>
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M3 7h9m6 0h3M3 17h3m6 0h9" />
    <circle cx="15" cy="7" r="3" /><circle cx="9" cy="17" r="3" />
  </svg>
</button>
<div
  id="settings"
  popover
  bind:this={panel}
  role="group"
  aria-label="Settings"
  ontoggle={() => {
    isSure = false;
    told = problem = "";
  }}
>
  <h2 class="heading-sm">{isSimple ? "Simple view" : "Full view"}</h2>
  <p>
    {isSimple
      ? "The full view adds, for example, your own weather limits, rides from A to B, and fuel stations."
      : "The simple view has fewer options. The rides and their warnings are the same."}
  </p>
  <button type="button" class="control" onclick={() => onview(!isSimple)}>
    {isSimple ? "More options" : "Fewer options"}
  </button>
  <h2 class="heading-sm">On this device</h2>
  {#if hasAny}
    <p>Your rides, passes, and settings are only kept in this browser. Nobody else has a copy.</p>
    <div class="actions">
      <button
        type="button"
        class="control"
        onclick={() => save("dryline-my-data.json", everything(), "application/json")}
      >
        Save a copy
      </button>
      <button type="button" class="control" onclick={deleteAll} onblur={() => (isSure = false)}>
        {isSure ? "Yes, delete it all" : "Delete everything"}
      </button>
    </div>
  {:else}
    <p>
      No rides or entries are kept yet. Your first search saves your longest riding time, limits,
      and bike in this browser.
    </p>
  {/if}
  <input
    id="copy"
    class="hidden"
    type="file"
    accept=".json,application/json"
    aria-describedby="copy-help"
    onchange={load}
  />
  <label for="copy" class="control">Load a saved copy</label>
  <p id="copy-help">It adds its rides and passes to yours, and brings its settings.</p>
  <p role="status" class={{ hidden: !told }}>{told}</p>
  {#if problem}<p class="problem" role="alert">{problem}</p>{/if}
</div>

<style>
  button[popovertarget] {
    display: grid;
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

  #settings {
    inset: 4.5rem auto auto var(--gutter);
    width: min(22rem, calc(100vw - 2 * var(--gutter)));
    margin: 0;
    padding: var(--space-4);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--surface-raised);
    box-shadow: var(--elevation-2);
    color: var(--ink);
  }

  /* Only when it opens. It closes at once. */
  #settings:popover-open {
    transform-origin: top;
    transition:
      opacity 160ms cubic-bezier(0.23, 1, 0.32, 1),
      scale 160ms cubic-bezier(0.23, 1, 0.32, 1);

    @starting-style {
      opacity: 0;
      scale: 0.97;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    #settings:popover-open {
      transition-property: opacity;
    }
  }

  h2 ~ h2 {
    margin-top: var(--space-5);
  }

  p {
    margin-block: var(--space-2) var(--space-4);
    font: var(--text-meta);
  }

  p:last-child {
    margin-bottom: 0;
  }

  label {
    display: flex;
    align-items: center;
    width: fit-content;
    margin-top: var(--space-4);
    cursor: pointer;
  }

  #copy:focus-visible + label {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
  }
</style>
