<script lang="ts">
  import Select from "./Select.svelte";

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

  function sync(event: StorageEvent) {
    if (event.key === null || event.key === "theme") theme = saved();
  }
</script>

<svelte:window onstorage={sync} />

<Select aria-label="Theme" bind:value={theme} onchange={save}>
  <option value="auto">Auto</option>
  <option value="light">Light</option>
  <option value="dark">Dark</option>
  <option value="hc">High contrast</option>
</Select>
