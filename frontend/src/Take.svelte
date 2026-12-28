<script lang="ts">
  import type { Loop } from "./api";
  import { type Item, toTake } from "./take";

  let { loop }: { loop: Loop } = $props();

  const ICONS: Record<Item, string> = {
    coat: "M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11Z",
    glove:
      "M7 21v-5l-3-5a1.8 1.8 0 0 1 3-2l1 1V5a3 3 0 0 1 3-3h3a4 4 0 0 1 4 4v9l-1 2v4ZM7 17.5h10",
    layer: "M8 3 3 6v8h4v7h10v-7h4V6l-5-3-4 3ZM12 6v15",
    water: "M10 2h4v3l2 3v13H8V8l2-3ZM8 12h8",
    nothing: "M7 18a4 4 0 0 1 0-8 5.5 5.5 0 0 1 10.5 1.5A3.3 3.3 0 0 1 17 18Z",
    unknown: "M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4M12 17.5v.1",
  };
  const items = $derived(toTake(loop));
</script>

<section aria-labelledby="take-title">
  <h3 id="take-title" class="heading-sm">Take with you</h3>
  <ul>
    {#each items as { item, name } (item)}
      <li>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[item]} /></svg>
        {name}
      </li>
    {/each}
  </ul>
  <p class="meta-small">
    Only a suggestion from the forecast, on top of your full protective gear. You decide what you
    need.
  </p>
</section>

<style>
  section {
    display: grid;
    gap: var(--space-2);
  }

  ul {
    display: grid;
    grid-template-columns: repeat(
      auto-fit,
      minmax(min(6rem, 100%), 1fr)
    ); /* Fewer with large text */
    gap: var(--space-2);
    min-height: 6.5rem; /* Always the same, so that nothing moves when the forecast changes. */
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    display: grid;
    align-content: center;
    justify-items: center;
    gap: 0.25rem;
    padding: 0.25rem;
    border-radius: var(--radius-sm);
    background: var(--canvas-soft);
    font: var(--text-meta-small);
    font-weight: 600;
    text-align: center;
  }

  :global([data-theme^="hc"]) li {
    border: 1px solid var(--hairline);
  }

  svg {
    width: 1.5rem;
    height: 1.5rem;
    fill: none;
    stroke: currentColor;
    stroke-linecap: round;
    stroke-linejoin: round;
    stroke-width: 1.6;
  }

  p {
    color: var(--ink-muted);
  }
</style>
