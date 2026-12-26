<script module lang="ts">
  import type { Bike } from "./saved";

  /** What is entered, so that it can be seen while the fields are closed. */
  export function entered({ full, left, reserve }: Bike): string {
    if (!full) return "enter it to see where to fill up";
    return `${full} km, ${left === null ? "full at the start" : `${left} km left`}, ${reserve}% reserve`;
  }
</script>

<script lang="ts">
  import Select from "./Select.svelte";

  let { bike = $bindable() }: { bike: Bike } = $props();
</script>

<details id="fuel" class="fold">
  <summary>
    <span>Range of your bike</span>
    <span class="meta-small now">{entered(bike)}</span>
  </summary>
  <div class="fields">
    <div class="pair">
      <div>
        <label for="full">With a full tank, km</label>
        <input
          id="full"
          class="control"
          type="number"
          inputmode="numeric"
          min="50"
          max="1000"
          bind:value={bike.full}
        />
      </div>
      <div>
        <label for="left">At the start, km</label>
        <input
          id="left"
          class="control"
          type="number"
          inputmode="numeric"
          min="0"
          max="1000"
          placeholder="Full"
          bind:value={bike.left}
        />
      </div>
    </div>
    <div>
      <label for="reserve">Always keep in the tank</label>
      <Select id="reserve" bind:value={bike.reserve}>
        {#each [0, 10, 20, 30, 40, 50] as share (share)}
          <option value={share}>{share ? `${share}%` : "Nothing"}</option>
        {/each}
      </Select>
    </div>
  </div>
</details>
