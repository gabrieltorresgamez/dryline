<script lang="ts">
  import type { Ride, Start } from "./api";
  import { duration, isoDate, nextSaturday } from "./format";
  import Select from "./Select.svelte";
  import StartField from "./StartField.svelte";

  let {
    start = $bindable(),
    problem = $bindable(),
    busy,
    onsubmit,
  }: {
    start: Start | null;
    problem: string;
    busy: boolean;
    onsubmit: (ride: Ride) => void;
  } = $props();

  const today = new Date();
  let date = $state(nextSaturday(today));
  let leave = $state("09:00");
  let back = $state("17:00");
  let riding = $state(360);
  let breaks = $state("auto");

  // A new start can solve the problem.
  $effect(() => {
    if (start) problem = "";
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    problem = "";
    if (!start) {
      problem = "Choose a start from the list, or tap the map.";
      document.getElementById("start")?.focus();
    } else if (!date || !leave || !back) {
      problem = "Fill in the date and both times.";
      document.getElementById(!date ? "date" : !leave ? "leave" : "back")?.focus();
    } else if (date < isoDate(new Date())) {
      problem = "Choose today or a later date.";
      document.getElementById("date")?.focus();
    } else if (back <= leave) {
      problem = "The time to be back must be after the time you leave.";
      document.getElementById("back")?.focus();
    } else {
      onsubmit({
        start,
        date,
        leave,
        back,
        maxRidingMinutes: riding,
        breakMinutes: breaks === "auto" ? null : Number(breaks),
      });
    }
  }
</script>

<form id="ride" tabindex="-1" aria-label="Your ride" onsubmit={submit} novalidate>
  <fieldset disabled={busy}>
    <StartField bind:start />
    <div>
      <label for="date">Date</label>
      <input
        id="date"
        class="control"
        type="date"
        required
        min={isoDate(today)}
        bind:value={date}
      />
    </div>
    <div class="pair">
      <div>
        <label for="leave">Leave at</label>
        <input id="leave" class="control" type="time" required bind:value={leave} />
      </div>
      <div>
        <label for="back">Back by</label>
        <input id="back" class="control" type="time" required bind:value={back} />
      </div>
    </div>
    <div class="pair">
      <div>
        <label for="riding">Ride at most</label>
        <Select id="riding" bind:value={riding}>
          {#each Array.from({ length: 21 }, (_, i) => 120 + i * 30) as minutes (minutes)}
            <option value={minutes}>{duration(minutes * 60)}</option>
          {/each}
        </Select>
      </div>
      <div>
        <label for="breaks">Breaks</label>
        <Select id="breaks" bind:value={breaks}>
          <option value="auto">Automatic</option>
          <option value="0">None</option>
          {#each [15, 30, 45, 60, 90, 120, 180] as minutes (minutes)}
            <option value={String(minutes)}>{duration(minutes * 60)}</option>
          {/each}
        </Select>
      </div>
    </div>
    {#if breaks === "auto"}
      <p class="meta-small">Automatic adds 15 min for every 1 h 30 min of riding.</p>
    {/if}
    {#if problem}
      <p class="problem" role="alert">{problem}</p>
    {/if}
    <button id="find" class="primary">{busy ? "Looking for loops…" : "Find loops"}</button>
  </fieldset>
</form>

<style>
  fieldset {
    display: grid;
    gap: var(--space-5);
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }

  .pair {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--space-3);
  }

  .pair > div {
    min-width: 0;
  }

  .meta-small {
    margin-top: calc(-1 * var(--space-3));
    color: var(--ink-muted);
  }
</style>
