<script lang="ts">
  function saved(): string {
    try {
      return localStorage.getItem("theme") ?? "auto";
    } catch {
      return "auto";
    }
  }

  let theme = $state(saved());

  function save() {
    try {
      localStorage.setItem("theme", theme);
    } catch {
      // Storage is blocked, so the choice can't be kept.
      theme = "auto";
    }
    window.applyTheme();
  }
</script>

<div>
  <select class="meta" aria-label="Theme" bind:value={theme} onchange={save}>
    <option value="auto">Auto</option>
    <option value="light">Light</option>
    <option value="dark">Dark</option>
    <option value="hc">High contrast</option>
  </select>
  <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" /></svg>
</div>

<style>
  div {
    position: relative;
  }

  select {
    height: var(--control-height);
    padding: 0 var(--space-8) 0 var(--space-3);
    appearance: none;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    background: var(--canvas);
    color: var(--ink);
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
