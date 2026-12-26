<script lang="ts">
  import ThemeSelect from "./ThemeSelect.svelte";
</script>

<header>
  <a class="wordmark" href="/" aria-label="Dryline">DRYLINE<span>.</span></a>
  <ThemeSelect />
</header>

<main>
  <h1>Where will you ride?</h1>
  <p>Dryline is still being built. There is nothing to plan yet.</p>
</main>

<style>
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-3) var(--gutter);
  }

  a {
    display: flex;
    align-items: center;
    height: var(--control-height);
    color: var(--ink);
    text-decoration: none;
  }

  span {
    color: var(--accent);
  }

  main {
    max-width: 40rem;
    padding: var(--space-8) var(--gutter);
  }

  h1 {
    margin-bottom: var(--space-5);
    font: var(--text-display);
    font-size: clamp(2.25rem, 7vw, 3.5rem);
    letter-spacing: -0.025em;
  }
</style>
