import runpy
from datetime import datetime, timedelta
from pathlib import Path

compare = runpy.run_path(str(Path(__file__).parents[1] / "scripts/forecast_score.py"))["compare"]


def test_fr60_only_whole_dry_forecasts_from_9_to_17_count() -> None:
    first = datetime(2026, 7, 1)
    hours = [first + timedelta(hours=hour) for hour in range(5 * 24)]
    said: dict[datetime, float | None] = dict.fromkeys(hours, 0.0)
    measured = dict.fromkeys(hours, 0.0)
    measured[first.replace(hour=15)] = 0.4  # From 16 to 17 in Switzerland
    measured[first.replace(hour=16)] = 9.0  # After it
    measured[first.replace(hour=7)] = 9.0  # Before it
    said[first.replace(day=2, hour=8)] = 0.1  # Not said to be dry
    said[first.replace(day=3, hour=8)] = None
    del measured[first.replace(day=4, hour=8)]
    assert list(compare(said, measured)) == [(7, 0.4), (7, 0.0)]
