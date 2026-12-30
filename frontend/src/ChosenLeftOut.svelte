<script lang="ts">
  import type { PassStatus } from "./api";
  import { dayName, isLink, reasons } from "./format";
  import Warning from "./Warning.svelte";

  let {
    passes,
    unreachable,
    isTooLong,
    busy,
    searched,
    day,
    includesClosed,
    onclosed,
    onunknown,
    onday,
  }: {
    /** That the rider chose, but the search can't use (FR62). */
    passes: PassStatus[];
    /** Names of others that no open road reaches */
    unreachable: string[];
    /** The others don't all fit the rider's time. */
    isTooLong: boolean;
    busy: boolean;
    /** The day of the search, if the rides are shown for another one. */
    searched: string | undefined;
    /** That is shown. */
    day: string;
    includesClosed: boolean;
    onclosed: () => void;
    onunknown: () => void;
    onday: (day: string, pressed: string) => void;
  } = $props();

  const unknown = $derived(passes.filter(({ status, ban }) => status === "unknown" && !ban));
  const closed = $derived(passes.filter((pass) => !unknown.includes(pass)));
  /** With closed passes included, only a ban can keep one out. It ends on another day (FR61). */
  const canInclude = $derived(!includesClosed && closed.some(({ status }) => status === "closed"));
  const without = $derived([...passes.map(({ name }) => name), ...unreachable].join(", "));
  const next = $derived(closed.flatMap(({ ban }) => ban?.next_day ?? []).sort()[0]);
</script>

{#if searched && (without || isTooLong)}
  <!-- They can be open on this day, or closed. Only a search knows. -->
  <Warning title="Some of your passes left out">
    These rides were found for {dayName(searched)}, {without
      ? `without ${without}`
      : "when your passes didn't all fit"}. On {dayName(day)}, that can be different.
    {#snippet action()}
      <button
        id="chosen-day"
        type="button"
        class="control"
        disabled={busy}
        onclick={() => onday(day, "chosen-day")}
      >
        Search again for {dayName(day)}
      </button>
    {/snippet}
  </Warning>
{:else if canInclude && unknown.length}
  <Warning title="Closed passes left out">
    You can't ride all passes that you chose:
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
        <li>
          <b>{unknown.map(({ name }) => name).join(", ")}</b>: unknown if open. There can be snow
          and ice.
        </li>
      </ul>
      <button id="show-unknown" type="button" class="control" disabled={busy} onclick={onunknown}>
        Include unknown passes
      </button>
      <button id="plan-closed" type="button" class="control" disabled={busy} onclick={onclosed}>
        Include closed ones too
      </button>
    {/snippet}
  </Warning>
{:else if closed.length}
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
{#if !searched && unknown.length && !canInclude}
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
