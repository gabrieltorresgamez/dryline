<script lang="ts">
  import type { ComponentProps } from "svelte";
  import type { Loop, Roads } from "./api";
  import Export from "./Export.svelte";
  import GoogleMaps from "./GoogleMaps.svelte";

  let {
    loop,
    roads,
    meeting,
    file,
    isMain = false,
  }: {
    loop: Loop;
    roads: Roads;
    meeting?: string;
    /** What the GPX file needs. */
    file: Omit<ComponentProps<typeof Export>, "loop" | "isMain" | "children">;
    /** Whether nothing on the screen is more important. */
    isMain?: boolean;
  } = $props();

  let button = $state<HTMLButtonElement>();
  let menu = $state<HTMLElement>();
  let isOpen = $state(false);

  /** While it is open, it stays above its button, or below it if there is no room. The button can
   * move without scrolling, when something above it changes. */
  function follow() {
    if (!isOpen || !button || !menu) return;
    const { top, bottom, left } = button.getBoundingClientRect();
    if (bottom < 0 || top > innerHeight) return menu.hidePopover();
    const { right } = button.parentElement!.getBoundingClientRect();
    const { offsetWidth: width, offsetHeight: height } = menu;
    const above = top - height - 8;
    menu.style.left = `${Math.max(8, Math.min(left, right - width))}px`;
    menu.style.top = `${above >= 8 ? above : Math.max(8, Math.min(bottom + 8, innerHeight - height - 8))}px`;
    requestAnimationFrame(follow);
  }

  /** Otherwise it would stay over what the rider goes on to. */
  function leave({ target }: FocusEvent) {
    if (isOpen && target !== button && !menu?.contains(target as Node)) menu?.hidePopover();
  }

  /** The question before it is outside of the menu, so that it stays. After it, the focus goes back
   * to where it was. */
  function choose(action: () => void) {
    menu?.hidePopover?.();
    button?.focus();
    action();
  }
</script>

<svelte:document onfocusin={leave} />

<GoogleMaps {loop} {roads} {meeting}>
  {#snippet children(openMaps)}
    <Export {loop} {...file}>
      {#snippet children(saveFile)}
        <button
          type="button"
          class={isMain ? "primary" : "control"}
          popovertarget="navigate"
          bind:this={button}
        >
          Navigate
          <svg class={{ open: isOpen }} viewBox="0 0 16 16" aria-hidden="true">
            <path d="m4 6 4 4 4-4" />
          </svg>
        </button>
        <div
          id="navigate"
          popover
          role="group"
          aria-label="Navigate"
          bind:this={menu}
          onbeforetoggle={({ newState }) => {
            isOpen = newState === "open";
            requestAnimationFrame(follow); // It has no size before.
          }}
        >
          <button type="button" onclick={() => choose(openMaps)}>
            Google Maps <span>Check live traffic</span>
          </button>
          <button type="button" onclick={() => choose(saveFile)}>
            GPX file <span>For your navigation device or app</span>
          </button>
        </div>
      {/snippet}
    </Export>
  {/snippet}
</GoogleMaps>

<style>
  [popovertarget] {
    display: flex;
    gap: var(--space-1);
    align-items: center;
    justify-content: center;
  }

  svg {
    flex: none;
    width: 1rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
    stroke-linejoin: round;
  }

  svg.open {
    rotate: 180deg;
  }

  #navigate {
    inset: auto;
    width: min(18rem, calc(100vw - 1rem));
    max-height: calc(100dvh - 1rem);
    margin: 0;
    padding: var(--space-1);
    border: 1px solid var(--hairline);
    border-radius: var(--radius);
    background: var(--surface-raised);
    box-shadow: var(--elevation-2);
    color: var(--ink);
  }

  #navigate button {
    width: 100%;
    min-height: var(--control-height);
    padding: var(--space-2) var(--space-3);
    border: 0;
    border-radius: var(--radius-sm);
    background: none;
    color: inherit;
    font: var(--text-meta);
    text-align: left;
    cursor: pointer;
  }

  #navigate button:focus-visible {
    outline-offset: -2px;
  }

  #navigate span {
    display: block;
    color: var(--ink-muted);
    font: var(--text-meta-small);
  }

  @media (hover: hover) and (pointer: fine) {
    #navigate button:hover {
      background: var(--canvas-soft);
    }
  }
</style>
