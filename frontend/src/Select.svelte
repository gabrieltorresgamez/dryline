<script lang="ts" generics="Value">
  import type { Snippet } from "svelte";
  import type { HTMLSelectAttributes } from "svelte/elements";

  let {
    value = $bindable(),
    children,
    ...rest
  }: Omit<HTMLSelectAttributes, "value"> & { value: Value; children: Snippet } = $props();
</script>

<div>
  <select class="control" bind:value {...rest}>{@render children()}</select>
  <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" /></svg>
</div>

<style>
  div {
    position: relative;
    min-width: 0;
  }

  select {
    padding-right: var(--space-8);
    text-overflow: ellipsis;
    appearance: none;
  }

  svg {
    position: absolute;
    top: calc(50% - 0.5rem);
    right: var(--space-2);
    width: 1rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.5;
    stroke-linejoin: round;
    pointer-events: none;
  }
</style>
