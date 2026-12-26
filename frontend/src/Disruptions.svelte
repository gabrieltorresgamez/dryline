<script lang="ts">
  import type { Disruption, Loop } from "./api";
  import { kilometres, longDate } from "./format";

  let { loop, isSimple }: { loop: Loop; isSimple: boolean } = $props();

  const NAMES: Record<Disruption["kind"], string> = {
    works: "Roadworks",
    jam: "Traffic jam",
    hazard: "Disruption",
  };
  const kinds = $derived(
    // Roadworks and jams only cost time, but anything else can be a danger.
    (isSimple ? (["hazard"] as const) : (["hazard", "jam", "works"] as const))
      .map((kind) => ({ kind, all: loop.disruptions.filter((one) => one.kind === kind) }))
      .filter(({ all }) => all.length),
  );
  const updated = $derived(kinds.flatMap(({ all }) => all.map((one) => one.updated)).sort());
</script>

{#each kinds as { kind, all } (kind)}
  <p>
    <strong>{NAMES[kind]}</strong> around {all
      .map((one) => kilometres(one.metres) + (one.is_part_time ? " (only at certain hours)" : ""))
      .join(", ")} from the start.
  </p>
{/each}
{#if kinds.length}
  <p class="meta-small">
    Reported by the Federal Roads Office, last change {longDate(updated.at(-1)!)}. There can be
    more.
  </p>
{/if}

<style>
  p {
    font: var(--text-meta);
  }

  .meta-small {
    color: var(--ink-muted);
    font: var(--text-meta-small);
  }
</style>
