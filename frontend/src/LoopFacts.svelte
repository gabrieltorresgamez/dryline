<script lang="ts">
  import type { Loop } from "./api";
  import { duration, kilometres } from "./format";
  import { clock, outlook } from "./weather";

  let {
    loop,
    isFixed = false,
    isOneWay = false,
  }: {
    loop: Loop;
    /** Others are waiting, so there is no better time to leave. */
    isFixed?: boolean;
    isOneWay?: boolean;
  } = $props();
</script>

<!-- Spans, because this can be inside a button. -->
<span class="facts meta-small">
  {kilometres(loop.metres)}, {duration(loop.riding_seconds)} riding,
  {loop.break_seconds ? `${duration(loop.break_seconds)} breaks` : "no breaks"}.
</span>
<span class="meta-small">
  {isFixed || loop.forecast.outlook === "unknown" ? "Leave" : "Best departure"}
  {clock(loop.forecast.departure)}, {isOneWay ? "there" : "back"} around
  {clock(loop.forecast.back)}.
</span>
<span class="meta-small">{outlook(loop)}</span>

<style>
  span {
    display: block;
  }

  .facts {
    color: var(--ink-muted);
    font-variant-numeric: tabular-nums;
  }
</style>
