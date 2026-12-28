<script lang="ts">
  import result from "./forecast-score.json";

  interface Score {
    first: string;
    last: string;
    stations: number;
    days: number;
    dry: number;
  }
  const score = result as Score | null;

  const month = (date: string, year?: "numeric") =>
    new Date(`${date}T12:00Z`).toLocaleDateString("en-GB", { month: "long", year });
  const share = $derived(score ? Math.min(99, Math.round((score.dry / score.days) * 100)) : 0);
</script>

<!-- Without a result from backend/scripts/forecast_score.py, the file holds null. -->
{#if score}
  <details class="fold">
    <summary>
      <span>Can I trust this forecast?</span>
      <span class="now">
        “Dry” was right {share} of 100 times at one place, less often for a whole ride
      </span>
    </summary>
    <div class="fields">
      <p>
        {share} of 100 days stayed dry at one place when the forecast said so the day before.
      </p>
      <p class="muted">
        {month(score.first)} to {month(score.last, "numeric")}, 9 to 17, {score.stations} weather stations.
        A ride passes many places, so its chance is lower.
      </p>
      <p class="muted">
        Old forecasts from <a href="https://open-meteo.com/">Open-Meteo</a>, measured rain from
        <a href="https://www.meteoswiss.admin.ch/">MeteoSwiss stations</a>.
      </p>
    </div>
  </details>
{/if}

<style>
  p {
    font: var(--text-meta-small);
  }

  .fields {
    gap: var(--space-2);
  }

  .muted {
    color: var(--ink-muted);
  }
</style>
