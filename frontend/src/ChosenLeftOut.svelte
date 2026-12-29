<script lang="ts">
  import type { PassStatus } from "./api";
  import { dayName, isLink, reasons } from "./format";
  import Warning from "./Warning.svelte";

  let {
    passes,
    busy,
    includesClosed,
    onclosed,
    onunknown,
    onday,
  }: {
    /** That the rider chose, but the search can't use (FR62). */
    passes: PassStatus[];
    busy: boolean;
    includesClosed: boolean;
    onclosed: () => void;
    onunknown: () => void;
    onday: (day: string, pressed: string) => void;
  } = $props();

  const unknown = $derived(passes.filter(({ status, ban }) => status === "unknown" && !ban));
  const closed = $derived(passes.filter((pass) => !unknown.includes(pass)));
  /** With closed passes included, only a ban can keep one out. It ends on another day (FR61). */
  const canInclude = $derived(!includesClosed && closed.some(({ status }) => status === "closed"));
  const next = $derived(closed.flatMap(({ ban }) => ban?.next_day ?? []).sort()[0]);
</script>

{#if closed.length}
  <Warning title="Closed passes left out">
    You chose {closed.map(({ name }) => name).join(", ")}, but can't ride there at that time.
    {#snippet action()}
      <ul>
        {#each closed as pass (pass.name)}
          {#each reasons(pass) as { text, source } (text)}
            <li>
              {#if isLink(source)}<a href={source} aria-label="{pass.name}, source">
                  {pass.name}
                </a>{:else}<b>{pass.name}</b>{/if}: {text}
            </li>
          {/each}
        {/each}
      </ul>
      {#if canInclude}
        <button id="plan-closed" type="button" class="control" disabled={busy} onclick={onclosed}>
          Plan with closed passes
        </button>
      {:else if next}
        <button
          id="chosen-day"
          type="button"
          class="control"
          disabled={busy}
          onclick={() => onday(next, "chosen-day")}
        >
          Show {dayName(next)} instead
        </button>
      {/if}
    {/snippet}
  </Warning>
{/if}
{#if unknown.length}
  <Warning title="Unknown passes left out">
    You chose {unknown.map(({ name }) => name).join(", ")}. Dryline doesn't know if
    {unknown.length > 1 ? "they are" : "it is"} open. There can be snow and ice.
    {#snippet action()}
      <button id="show-unknown" type="button" class="control" disabled={busy} onclick={onunknown}>
        Include unknown passes
      </button>
    {/snippet}
  </Warning>
{/if}

<style>
  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }
</style>
