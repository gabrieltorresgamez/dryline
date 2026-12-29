# Loops and pass statuses

Running instances of Dryline load these files by themselves. A change is only published after the automatic checks pass and the maintainer approves it.

- `loops/` holds round trips as hand-picked waypoints in riding order. The app calculates the track from them, and closes the loop from the last waypoint to the first. A new loop starts with `draft = true` until the maintainer has approved it.
- `passes/` holds passes that rides can cross, and their status if someone has checked it. Add one only if swisstopo lists it as a road pass, its point is on the road, and motorcycles may use that road. A pass without a status is shown as unknown, never as open. A new pass also goes at the end of `frontend/src/passes.json`, where no line is ever moved or removed, or old passport links would show the wrong passes.

`closure_metres` is only for passes whose place in the road closures of the Federal Roads Office (FEDRO) is more than 700 m from the point here. A closure within this distance closes the pass, so no other through road should be that close.

A status needs a source that you read yourself:

```toml
[status]
state = "open"               # or "closed", which has no expiry date
source = "https://..."       # the official page
date = 2026-06-20            # when you read it
expires = 2026-07-10
```

An open status lasts at most 7 days, or 30 days if all of it lies between June and September.

If motorcycles may not use the road at certain times, add the ban with its official source, also read by yourself:

```toml
[ban]
days = ["Sunday"]
holidays = true              # also on public holidays of any canton
months = [5, 6, 7, 8, 9]     # without it, all year
from = 09:00:00              # without both times, the whole day
until = 16:00:00
source = "https://..."       # an official page or document
date = 2026-06-20            # when you read it
```

Leave out exceptions without fixed dates. Dryline then avoids the pass although it would be allowed.

How to propose a change, step by step: [CONTRIBUTING.md](../CONTRIBUTING.md).

## Licence

The loops and descriptions are under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), by the Dryline contributors. By proposing a change, you agree to this licence. Positions and heights of the passes: © swisstopo.
