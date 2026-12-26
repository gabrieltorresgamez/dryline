<script module lang="ts">
  /** How much of a phone's screen the panel covers. The map has the rest. */
  const SIZES = ["low", "half", "full"] as const;
  export type Size = (typeof SIZES)[number];
</script>

<script lang="ts">
  import { tick } from "svelte";

  let { size = $bindable() }: { size: Size } = $props();

  let bar: HTMLElement;
  let grabbed: { pointer: number; from: number; height: number } | null = null;

  const at = $derived(SIZES.indexOf(size));

  // The sheet is the parent. Its height only follows the finger until it is let go.
  function grab(event: PointerEvent) {
    if (event.button || (event.target as Element).closest("button")) return;
    bar.setPointerCapture(event.pointerId);
    grabbed = {
      pointer: event.pointerId,
      from: event.clientY,
      height: bar.parentElement!.offsetHeight,
    };
  }

  function drag(event: PointerEvent) {
    if (grabbed?.pointer !== event.pointerId) return;
    bar.parentElement!.style.height = `${Math.max(grabbed.height + grabbed.from - event.clientY, 0)}px`;
  }

  async function step(by: number) {
    size = SIZES[at + by]!;
    await tick();
    // At the ends, one of the buttons can't be used any more.
    if (at === 0 || at === SIZES.length - 1) bar.querySelector<HTMLElement>(":enabled")!.focus();
  }

  function letGo() {
    grabbed = null;
    bar.parentElement!.style.height = "";
  }

  function drop(event: PointerEvent) {
    if (grabbed?.pointer !== event.pointerId) return;
    const moved = grabbed.from - event.clientY;
    letGo();
    if (Math.abs(moved) < 24) return;
    // A long pull goes all the way.
    const steps = Math.abs(moved) > innerHeight * 0.45 ? 2 : 1;
    size = SIZES[Math.min(Math.max(at + Math.sign(moved) * steps, 0), SIZES.length - 1)]!;
  }
</script>

<!-- Dragging is a shortcut. The buttons do the same. -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
  class="bar"
  bind:this={bar}
  onpointerdown={grab}
  onpointermove={drag}
  onpointerup={drop}
  onpointercancel={letGo}
>
  <i></i>
  <button
    type="button"
    aria-label="Make the map bigger"
    disabled={at === 0}
    onclick={() => step(-1)}
  >
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
  </button>
  <button
    type="button"
    aria-label="Make the map smaller"
    disabled={at === SIZES.length - 1}
    onclick={() => step(1)}
  >
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 15 6-6 6 6" /></svg>
  </button>
</div>

<style>
  .bar {
    position: relative;
    display: flex;
    flex: none;
    justify-content: flex-end;
    padding-inline: var(--space-2);
    border-bottom: 1px solid var(--hairline);
    cursor: grab;
    touch-action: none;
    user-select: none; /* A marked text would be dragged instead. */
  }

  i {
    position: absolute;
    top: calc(50% - 2px);
    left: calc(50% - 1.25rem);
    width: 2.5rem;
    height: 4px;
    border-radius: 2px;
    background: var(--border);
  }

  button {
    display: grid;
    place-items: center;
    width: var(--control-height);
    height: var(--control-height);
    padding: 0;
    border: 0;
    background: none;
    color: var(--ink);
    cursor: pointer;
  }

  button:disabled {
    color: var(--hairline);
    cursor: default;
  }

  svg {
    width: 1.5rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
  }
</style>
