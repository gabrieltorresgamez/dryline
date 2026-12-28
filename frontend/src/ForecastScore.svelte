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
  <section aria-labelledby="score-title">
    <h3 id="score-title" class="heading-sm">Can I trust this forecast?</h3>
    <p class="share">{share} of 100</p>
    <p>days stayed dry at one place when the forecast said so the day before.</p>
    <div class="bar" aria-hidden="true"><div style:width="{share}%"></div></div>
    <p class="muted">
      {month(score.first)} to {month(score.last, "numeric")}, 9 to 17, {score.stations} weather stations.
      A ride passes many places, so its chance is lower.
    </p>
    <p class="muted">
      Old forecasts from <a href="https://open-meteo.com/">Open-Meteo</a>, measured rain from
      <a href="https://www.meteoswiss.admin.ch/">MeteoSwiss stations</a>.
    </p>
  </section>
{/if}

<style>
  section {
    display: grid;
    gap: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
  }

  p {
    font: var(--text-meta-small);
  }

  .share {
    font: var(--text-section);
  }

  .bar {
    height: 0.5rem;
    border: 1px solid var(--ink);
    border-radius: var(--radius-sm);
    overflow: hidden;
  }

  .bar div {
    height: 100%;
    background: var(--ink);
  }

  .muted {
    color: var(--ink-muted);
  }
</style>
