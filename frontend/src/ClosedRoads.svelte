<script module lang="ts">
  import type { Suggestions } from "./api";
  import type { Warning as Notice } from "./warnings";
  import { dayAndClock } from "./weather";

  /** Whether the warning below says it. */
  export const isListMissing = (found: Suggestions) => !found.closures_checked && !!found.available;

  /** The same in one box with something else. null: the list is there, and new enough. */
  export const roadsTold = (found: Suggestions) => {
    if (found.closures_checked && found.closures_old)
      return `The list of closed roads is old, from ${dayAndClock(found.closures_checked)}, so a road on your way can be closed.`;
    return isListMissing(found)
      ? "There is no list of closed roads right now, so a road on your way can be closed."
      : null;
  };

  /** What to tell about a ride, on the screen and before it is shared (QR19). */
  export const roadsWarnings = (found: Suggestions): Notice[] => {
    if (found.closures_checked && found.closures_old)
      return [
        {
          title: "Old list of closed roads",
          text: `It is from ${dayAndClock(found.closures_checked)}. A road on your way can have been closed since then.`,
        },
      ];
    if (!isListMissing(found)) return [];
    const text = "It isn't available right now, so a road on your way can be closed.";
    return [{ title: "No list of closed roads", text }];
  };
</script>

<script lang="ts">
  import Warning from "./Warning.svelte";

  let { found }: { found: Suggestions } = $props();
</script>

{#each roadsWarnings(found) as { title, text } (title)}
  <Warning {title}>{text}</Warning>
{/each}
