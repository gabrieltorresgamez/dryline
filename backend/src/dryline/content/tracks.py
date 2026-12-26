"""Validate that every curated loop has a routable track passing its named passes (FR32)."""

from __future__ import annotations

import math

from dryline.content.files import ContentError
from dryline.core.content import MAX_PASS_DISTANCE_METRES, Content, distance_to_line_metres
from dryline.core.routing import NoRouteError, Router


def check_tracks(content: Content, router: Router) -> None:
    """Calculate each loop's closed track and verify it comes within 300 m of every named pass.

    A RoutingError goes through, because it says nothing about the content.
    """
    problems: list[str] = []

    for loop_id, loop in sorted(content.loops.items()):
        path = f"loops/{loop_id}.toml"
        stops = [wp.point for wp in loop.waypoints] + [loop.waypoints[0].point]
        try:
            legs = router.route(stops)
        except NoRouteError as exc:
            problems.append(f"{path}: track could not be calculated ({exc})")
            continue

        for pass_id in loop.passes:
            a_pass = content.passes.get(pass_id)
            if a_pass is None:
                problems.append(f"{path}: unknown pass id '{pass_id}'")
                continue
            dist = min(
                (distance_to_line_metres(a_pass.point, leg.line) for leg in legs),
                default=math.inf,
            )
            if dist > MAX_PASS_DISTANCE_METRES:
                problems.append(
                    f"{path}: track does not come within {MAX_PASS_DISTANCE_METRES:.0f} m "
                    f"of pass '{pass_id}' ({dist:.0f} m away)"
                )

    if problems:
        raise ContentError("\n".join(problems))
