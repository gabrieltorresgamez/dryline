<script lang="ts">
  let {
    busy,
    onplan,
    onexample,
  }: {
    /** The example is on its way. */
    busy: boolean;
    onplan: () => void;
    onexample: () => void;
  } = $props();
</script>

<section aria-labelledby="welcome-title">
  <h1 id="welcome-title" tabindex="-1">Find a motorcycle ride that fits your day</h1>
  <p>
    Say where you start and when you're free. Dryline suggests round trips in Switzerland, and shows
    the weather you would meet along the way.
  </p>
  <ul>
    <li>Rides that fit your day, with the best time to leave</li>
    <li>Warnings about closed passes, ice, and storms</li>
    <li>Free, without an account</li>
  </ul>
  <div>
    <button type="button" class="primary" disabled={busy} onclick={onplan}>Plan a ride</button>
    <button type="button" class="quiet" disabled={busy} onclick={onexample}>
      See an example from Zürich
    </button>
    <p class="meta-small" role="status">{busy ? "Looking for rides from Zürich…" : ""}</p>
  </div>
</section>

<style>
  section {
    display: grid;
    gap: var(--space-5);
  }

  h1 {
    font: var(--text-section);
    text-wrap: balance;
  }

  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding-left: var(--space-5);
  }

  div {
    display: grid;
    gap: var(--space-2);
    margin-top: var(--space-2);
  }

  .quiet {
    justify-self: center;
  }

  /* It keeps its place, so that nothing moves once it says something. */
  .meta-small {
    min-height: 1.5em;
    color: var(--ink-muted);
    text-align: center;
  }
</style>
