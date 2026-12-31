<script lang="ts">
  import type { Loop } from "./api";
  import { duration, kilometres } from "./format";
  import { clock } from "./weather";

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
    <dd class="data">{clock(loop.forecast.departure)}</dd>
  </div>
  <div>
    <dt>{isOneWay ? "There" : "Back"} around</dt>
    <dd class="data">{clock(loop.forecast.back)}</dd>
  </div>
  <div>
    <dt>Riding</dt>
    <dd class="data">{duration(loop.riding_seconds)}</dd>
  </div>
  <div>
    <dt>Distance</dt>
    <dd class="data">{kilometres(loop.metres)}</dd>
  </div>
</dl>

<style>
  /* In one row, and below each other with large text. */
  dl {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
    justify-content: space-between;
    margin: 0;
  }

  dt {
    color: var(--ink-muted);
    font: var(--text-meta-small);
    font-size: 0.8125rem; /* All four fit beside each other on a small phone. */
  }

  dd {
    margin: 0;
    font-weight: 600;
  }
</style>
