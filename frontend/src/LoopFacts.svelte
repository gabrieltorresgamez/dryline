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

<dl>
  <div>
    <dt>{isFixed || loop.forecast.outlook === "unknown" ? "Leave" : "Best start"}</dt>
    <dd>{clock(loop.forecast.departure)}</dd>
  </div>
  <div>
    <dt>{isOneWay ? "There" : "Back"} around</dt>
    <dd>{clock(loop.forecast.back)}</dd>
  </div>
  <div>
    <dt>Riding</dt>
    <dd>{duration(loop.riding_seconds)}</dd>
  </div>
  <div>
    <dt>Distance</dt>
    <dd>{kilometres(loop.metres)}</dd>
  </div>
</dl>
<p>{outlook(loop)}</p>
<p>
  {loop.break_seconds ? `With ${duration(loop.break_seconds)} of breaks.` : "Without breaks."}
  {#if loop.dead_end_metres}
    {kilometres(loop.dead_end_metres)} there and back on the same road.
  {/if}
</p>

<style>
  /* In one row, and below each other with large text. */
  dl {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    justify-content: space-between;
    margin: 0;
  }

  dt,
  p {
    font: var(--text-meta-small);
  }

  dt {
    color: var(--ink-muted);
    font-size: 0.8125rem; /* All four fit beside each other on a small phone. */
  }

  dd {
    margin: 0;
    font: var(--text-meta);
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
</style>
