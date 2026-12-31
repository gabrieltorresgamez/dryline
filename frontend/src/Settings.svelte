<script lang="ts">
  import { message } from "./api";
  import { type Copy, readCopy } from "./copy";
  import { save } from "./gpx";
  import { everything } from "./saved";
  import ThemeSelect from "./ThemeSelect.svelte";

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
  /** How often everything was deleted. That also resets the colours, so they are read again. */
  let wipes = $state(0);
  let panel: HTMLElement;

  function deleteAll() {
    if (!isSure) return (isSure = true);
    panel.hidePopover?.();
    ondeleteall();
    wipes++;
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
  onbeforetoggle={() => {
    isSure = false;
    told = problem = "";
  }}
>
  <h2 class="heading-sm">Options</h2>
  <div class="segments" role="radiogroup" aria-label="Options">
    <label>
      <input type="radio" name="view" checked={isSimple} onchange={() => onview(true)} />
      <span>Simple</span>
    </label>
    <label>
      <input type="radio" name="view" checked={!isSimple} onchange={() => onview(false)} />
      <span>All</span>
    </label>
  </div>
  <p class="meta-small">Same rides, same warnings.</p>
  <h2 class="heading-sm">Colours</h2>
  {#key wipes}<ThemeSelect />{/key}
  <h2 class="heading-sm">On this device</h2>
  <p>
    {hasAny
      ? "Your rides, passes, and settings are only kept in this browser."
      : "No rides or entries are kept yet."}
  </p>
  <div class="actions">
    {#if hasAny}
      <button
        type="button"
        class="control"
        onclick={() => save("dryline-my-data.json", everything(), "application/json")}
      >
        Save a copy
      </button>
    {/if}
    <input
      id="copy"
      class="hidden"
      type="file"
      accept=".json,application/json"
      aria-describedby="copy-help"
      onchange={load}
    />
    <label for="copy" class="control">Load a copy</label>
  </div>
  <p id="copy-help" class="meta-small">Loading adds rides and passes, and replaces settings.</p>
  {#if hasAny}
    <button type="button" class="quiet" onclick={deleteAll} onblur={() => (isSure = false)}>
      {isSure ? "Yes, delete it all" : "Delete everything"}
    </button>
  {/if}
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
    inset: calc(4.5rem + 1px + var(--space-2)) auto auto var(--gutter);
    /* On a phone held sideways, it scrolls. */
    max-height: calc(100dvh - 4.5rem - 1px - 2 * var(--space-2));
    width: min(22rem, calc(100vw - 2 * var(--gutter)));
    margin: 0;
    padding: var(--space-4);
    border: 1px solid var(--hairline);
    border-radius: var(--radius);
    background: var(--surface-raised);
    box-shadow: var(--elevation-2);
    color: var(--ink);
  }

  /* Only when it opens. It closes at once. */
  #settings:popover-open {
    transform-origin: top right; /* Where its button is */
    transition:
      opacity 160ms var(--ease-out),
      scale 160ms var(--ease-out);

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

  h2 + :global(div) {
    margin-top: var(--space-2);
  }

  label[for] {
    display: flex;
    align-items: center;
    width: fit-content;
    cursor: pointer;
  }

  #copy:focus-visible + label {
    outline: 2px solid var(--accent);
    outline-offset: 3px;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
  }
</style>
