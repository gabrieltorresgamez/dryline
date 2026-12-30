"""The entrance for chatbots over MCP (FR39, FR40, QR25). Read-only, and off by default.

It asks the web API of the same app, so planning, input checks, and messages are the same.
"""

import asyncio
import json
import logging
import math
import re
import time
import unicodedata
from base64 import urlsafe_b64encode
from collections import deque
from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from difflib import get_close_matches
from typing import Annotated, Any

from anyio import CancelScope
from httpx2 import ASGITransport, AsyncClient, Timeout
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, model_validator
from starlette.types import ASGIApp

from dryline.core.bans import Ban
from dryline.core.chosen import MOST_CHOSEN
from dryline.core.judging import OLD_AFTER
from dryline.core.own import MAX_STOPS
from dryline.core.routing import Point
from dryline.limits import INSIDE
from dryline.planner import Planner
from dryline.web import (
    STILL_LOADING,
    SWITZERLAND,
    BanAnswer,
    Day,
    DayAnswer,
    DayWarning,
    LocalTime,
    LoopAnswer,
    OwnRideRequest,
    PassAnswer,
    Position,
    RoadsRequest,
    SharedStopsAnswer,
    SuggestionAnswer,
    SuggestionRequest,
    in_utc,
)
from dryline.wording import (
    clock,
    day_and_clock,
    duration,
    kilometres,
    long_date,
    opening_hours,
    outlook,
    warnings,
)

log = logging.getLogger(__name__)

MOST_RIDES = 5
MOST_NAMED = 5  # Passes that a name could mean
MOST_LINK = 4000  # Characters (FR45)
LINK_VERSION = "2"  # As in frontend/src/link.ts
CURVES = ("direct", "some", "most")
HOUR_SECONDS = 3600.0

INSTRUCTIONS = """\
Dryline plans motorcycle rides in Switzerland by riding quality and weather.

- Tell the rider every warning, note, and unknown value of an answer, and how old the data is. \
Unknown or missing never means dry, open, or safe. null means unknown.
- Never call a pass or road open unless Dryline says "open" with a source and a date.
- Ask for a village or station as the start. You don't need a home address.
- Positions are WGS 84 longitude and latitude. Times are Swiss local times.
- Give the stops of a ride to other tools exactly as you got them, with the start and the end.
- Dryline is a planning aid. Road signs and actual conditions come first.
- Name the credits when you show data from an answer."""

CREDITS = [
    "Roads, fuel stations: © OpenStreetMap contributors, ODbL, "
    "https://www.openstreetmap.org/copyright",
    "Road heights, positions of passes: © swisstopo",
    "Forecast: Open-Meteo, https://open-meteo.com/, from MeteoSwiss models, "
    "https://www.meteoswiss.admin.ch, CC BY 4.0",
    "Closed roads and roadworks: Data source: Federal Roads Office (FEDRO) "
    "Traffic Data Platform (TDP)",
    "Loops picked by hand: Dryline contributors, CC BY-SA 4.0, "
    "https://creativecommons.org/licenses/by-sa/4.0/",
]


class TotalLimit:
    """How many questions all chatbots together may ask in an hour (QR25)."""

    def __init__(self, per_hour: int, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._monotonic = monotonic
        self._times: deque[float] = deque(maxlen=per_hour)  # The oldest leaves on its own.

    def take(self) -> bool:
        now = self._monotonic()
        if len(self._times) == self._times.maxlen and now - self._times[0] < HOUR_SECONDS:
            return False
        self._times.append(now)
        return True


type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class PublicPlace(Position):
    """Everyone with the link sees it."""

    name: Name


class GroupRequest(BaseModel):
    """The whole ride from the rider's own start. The rider leaves there at `leave`."""

    stops: Annotated[list[Position], Field(min_length=2, max_length=MAX_STOPS + 2)]
    date: Day
    leave: LocalTime
    back: LocalTime
    roads: RoadsRequest = RoadsRequest()
    include_closed: bool = False  # Stays on closed passes, to plan ahead (FR21).


class LinkRequest(GroupRequest):
    name: Name
    meeting: PublicPlace
    end: PublicPlace | None = None  # Needed if the ride doesn't come back
    meeting_time: LocalTime | None = None  # None: as soon as the rider gets there
    break_minutes: Annotated[int, Field(ge=0, le=1440)] | None = None
    confirmed_warnings: Annotated[list[Name], Field(max_length=20)] = []

    @model_validator(mode="after")
    def _has_public_end(self) -> "LinkRequest":
        if self.end is None and self.stops[0] != self.stops[-1]:
            raise ValueError("this ride doesn't come back, so `end` must be a public place")
        return self


def to_link(
    page: str,
    ride: LinkRequest,
    stops: Sequence[tuple[float, float]],
    leave: clock_time,
    is_from_loop: bool,
    is_closed: bool,
) -> str:
    """The same as `toLink` in frontend/src/link.ts. The ride is after the #, never sent (FR27)."""
    roads = ride.roads
    content = [
        ride.name,
        ride.meeting.name,
        ride.end.name if ride.end else None,
        ride.date.isoformat(),
        f"{leave:%H:%M}",
        ride.break_minutes,
        is_from_loop,
        [
            CURVES.index(roads.curviness),
            int(roads.motorways),
            int(roads.tolls),
            int(roads.unpaved),
        ],
        [math.floor(value * 1e5 + 0.5) for stop in stops for value in stop],
    ]
    if ride.include_closed and is_closed:  # Otherwise others would get a way around (FR21).
        content.append(True)
    data = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()
    text = urlsafe_b64encode(data).decode().rstrip("=")
    return f"{page}#ride={LINK_VERSION}.{text}.{_checksum(LINK_VERSION + text)}"


def _checksum(text: str) -> str:
    total = 0x811C9DC5
    for char in text:
        total = (total ^ ord(char)) * 0x01000193 & 0xFFFFFFFF
    digits = ""
    while total or not digits:
        total, rest = divmod(total, 36)
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"[rest] + digits
    return digits


def _pass(one: PassAnswer) -> dict[str, Any]:
    found: dict[str, Any] = {"name": one.name, "status": one.status}
    if one.date:
        found["as_of"] = one.date.isoformat()
        found["source"] = one.source
    if one.ban:
        found |= _ban(one.ban)
    if one.expires:
        found["valid_until"] = one.expires.isoformat()
    return found


def _plain(name: str) -> str:
    """Without accents, and without "pass" at the end, as in "Furkapass"."""
    letters = unicodedata.normalize("NFD", name.casefold())
    words = re.sub(r"[^a-z0-9]+", " ", re.sub(r"[\u0300-\u036f]", "", letters)).strip()
    return words.removesuffix("pass").strip() or words


def _without_passes(ride: Any) -> Any:
    """Otherwise they would be ignored without a word."""
    if isinstance(ride, dict) and "passes" in ride:
        raise ValueError("Give passes beside ride, not inside it.")
    return ride


def _chosen(wanted: Sequence[str], passes: Mapping[str, str]) -> list[str]:
    """The ids of these passes. Asks back instead of guessing or leaving one out (FR62)."""
    # An id has "ue" for "ü", as many people write it.
    plain = {name: (_plain(full), _plain(name)) for name, full in passes.items()}
    found, problems = [], []
    for one in wanted:
        text = _plain(one)
        same = [name for name, its in plain.items() if text in its]
        same = same or [
            name
            for name, its in plain.items()
            # Only whole words: "Bernard" isn't San Bernardino.
            if text and any(f" {text} " in f" {one} " for one in its)
        ]
        if len(same) == 1:
            found += same
        elif same:
            names = ", ".join(sorted(passes[name] for name in same)[:MOST_NAMED])
            problems.append(f"{one!r} can mean several passes, such as {names}.")
        else:
            near = [full for full in passes.values() if text and text in _plain(full)]
            alike = get_close_matches(text, [_plain(full) for full in passes.values()], MOST_NAMED)
            near += [full for its in alike for full in passes.values() if _plain(full) == its]
            names = ", ".join(list(dict.fromkeys(near))[:MOST_NAMED])
            problems.append(
                f"Dryline doesn't know a pass called {one!r}."
                + (f" The closest names are {names}." if names else "")
            )
    if problems:
        raise ToolError(f"{' '.join(problems)} Ask the rider which ones they mean.")
    return list(dict.fromkeys(found))


def _ban(ban: Ban | BanAnswer) -> dict[str, Any]:
    return {
        "closed_to_motorcycles": ban.when,
        "ban_as_of": ban.date.isoformat(),
        "ban_source": ban.source,
    }


def _is_closed(loop: LoopAnswer) -> bool:
    """Nobody can ride it now (FR21), or not at that time (FR61)."""
    return loop.closed_road is not None or any(
        one.status == "closed" or one.ban for one in loop.passes
    )


OUTLOOKS = {"dry": "Dry", "within": "Within the limits", "unknown": "Unknown, so it may rain"}
DAY_WARNINGS: dict[DayWarning, str] = {
    "storm": "Thunderstorm possible",
    "ice": "Ice possible",
    "gusts": "Strong gusts",
    "unknown": "Pass or high road with unknown status",
    "closure": "Possible closure on the way",
    "wet": "Wet roads possible",
    "dark": "Before sunrise or after sunset",
}


def _days(
    asked: Iterable[date], parts: Sequence[SuggestionAnswer]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The best ride of each day in any of the answers, and what isn't known (FR56, QR7)."""
    days = list(dict.fromkeys(asked))
    if not days:
        return [], []
    if not any(one.loops for one in parts):
        return [], ["The days can't be compared, because no ride was found."]
    rated = [day for one in parts for day in one.best_days or []]
    found, notes = [], []
    is_unrated = any(one.best_days is None for one in parts)
    if is_unrated:
        notes.append(
            "Some rides couldn't be rated on the other days. A day can be better than shown here."
            if rated
            else "The days couldn't be rated. Try again later."
        )
    missing = []
    for day in days:
        of_day = [one for one in rated if one.date == day]
        if not of_day:
            missing.append(long_date(day))
            continue
        best = min(of_day, key=lambda one: (one.is_closed, one.rank))
        found.append(_day(best))
    if missing and (rated or not is_unrated):
        why = (
            "some rides couldn't be rated"
            if is_unrated
            else "the day is over, or none of these rides fits"
        )
        notes.append(f"No rating for {', '.join(missing)}: {why}.")
    return found, notes


def _day(best: DayAnswer) -> dict[str, Any]:
    over = f"Over the limits: {', '.join(best.over)}"
    return {
        "date": best.date.isoformat(),
        "weather": OUTLOOKS.get(best.outlook, over),
        "is_closed": best.is_closed,
        "warnings": ["Closed"] * best.is_closed + [DAY_WARNINGS[one] for one in best.warnings],
        "best_departure": None if best.outlook == "unknown" else clock(best.departure),
        "forecast_still_newest_at": day_and_clock(best.checked) if best.checked else None,
    }


def _age(loop: LoopAnswer) -> dict[str, str | None]:
    fetched, checked = loop.forecast.fetched, loop.forecast.checked
    return {
        "forecast_fetched": day_and_clock(fetched) if fetched else None,
        "forecast_still_newest_at": day_and_clock(checked) if checked else None,
    }


def _ride(
    loop: LoopAnswer, first: Position, last: Position, *, is_one_way: bool, is_fixed: bool
) -> dict[str, Any]:
    """What the app shows, without the line, which is too long for a chatbot."""
    forecast = loop.forecast
    leave = "Leave" if is_fixed or forecast.outlook == "unknown" else "Best departure"
    breaks = f"{duration(loop.break_seconds)} breaks" if loop.break_seconds else "no breaks"
    found: dict[str, Any] = {
        "name": loop.name,
        "description": loop.description,
        "summary": f"{kilometres(loop.metres)}, {duration(loop.riding_seconds)} riding, {breaks}. "
        f"{leave} {clock(forecast.departure)}, {'there' if is_one_way else 'back'} around "
        f"{clock(forecast.back)}. {outlook(loop)}",
        "warnings": [one._asdict() for one in warnings(loop)],
        **_age(loop),
        "passes": [_pass(one) for one in loop.passes],
        "stops": [
            first.model_dump(),
            *(one.model_dump() for one in loop.waypoints),
            last.model_dump(),
        ],
    }
    if loop.missing:
        found["missing_passes"] = loop.missing
    if loop.also:
        found["also_on_the_way"] = loop.also
    if loop.avoided:
        found["goes_around"] = [_pass(one) for one in loop.avoided]
    if loop.dead_end_metres:
        found["dead_end"] = f"{kilometres(loop.dead_end_metres)} there and back on the same road"
    if loop.draft:
        found["draft"] = "Not approved yet"
    if loop.disruptions:
        kinds = {"hazard": "Disruption", "jam": "Traffic jam", "works": "Roadworks"}
        found["roadworks"] = [
            f"{name} around "
            + ", ".join(
                kilometres(one.metres) + (" (only at certain hours)" if one.is_part_time else "")
                for one in loop.disruptions
                if one.kind == kind
            )
            for kind, name in kinds.items()
            if any(one.kind == kind for one in loop.disruptions)
        ]
        found["roadworks"].append(
            "From the start. Reported by the Federal Roads Office, last change "
            f"{long_date(max(one.updated for one in loop.disruptions))}. There can be more."
        )
    if loop.fuel and loop.fuel.stops:
        found["fuel_stops"] = [
            f"{place.name}, {kilometres(place.metres)} from the start. {opening_hours(place)}"
            for place in (loop.places[i] for i in loop.fuel.stops)
        ]
    return found


def _weather(loop: LoopAnswer) -> list[dict[str, Any]]:
    return [
        {
            "km": f"{part.from_metres / 1000:.0f} to {part.to_metres / 1000:.0f}",
            "time": f"{clock(part.earliest)} to {clock(part.latest)}",
            "rain_mm_per_h": part.rain,
            "rain_chance_percent": part.rain_probability,
            "temperature_c": part.temperature,
            "gusts_km_per_h": part.gusts,
            "thunderstorm": part.thunderstorm,
            "is_complete": part.is_complete,
        }
        for part in loop.forecast.parts
    ]


def _closures(checked: datetime | None) -> list[str]:
    if checked is None:
        return ["The list of closed roads isn't available, so a road on the way can be closed."]
    notes = [
        f"Closed roads checked on {day_and_clock(checked)}. The list is incomplete, "
        "and can miss closed passes."
    ]
    if datetime.now(UTC) - checked > OLD_AFTER:
        notes.append("This list is old. A road on the way can have been closed since then.")
    return notes


def _reasons(one: PassAnswer) -> list[str]:
    """Why it is closed. It can be both."""
    found = []
    if one.status == "closed" and one.date:
        found.append(f"closed, as of {long_date(one.date)}, source: {one.source}")
    if one.ban:
        found.append(
            f"closed to motorcycles {one.ban.when}, as of {long_date(one.ban.date)}, "
            f"source: {one.ban.source}"
        )
    return found


def _notes(found: SuggestionAnswer) -> list[str]:
    """What was left out and why, as in the app (FR21, FR22)."""
    notes = []
    for one in found.closed:
        reasons = [
            f"{a_pass.name} is {reason}" for a_pass in one.passes for reason in _reasons(a_pass)
        ]
        if one.road_updated and not one.passes:
            reasons.append(
                f"a road on it is closed, as of {long_date(one.road_updated)}, "
                "reported by the Federal Roads Office"
            )
        notes.append(f"Left out: {one.name}. {', '.join(reasons)}.")
    # Not those of a ride, which has its own warning.
    notes += [
        f"The rides avoid {one.name}, which is {', and '.join(_reasons(one))}."
        + (
            f" The first day without this ban is {long_date(one.ban.next_day)}, but the pass can "
            "still be closed for other reasons then."
            if one.ban.next_day
            else ""
        )
        for one in found.passes_closed
        if one.ban and not one.ban.arrival
    ]
    if found.not_usable:
        names = ", ".join(one.name for one in found.not_usable)
        notes.append(
            f"No ride goes over {names}, although the rider wants that. "
            "See not_usable for the status, the source, and the date."
        )
        if any(one.status == "closed" and not one.ban for one in found.not_usable):
            notes.append("With include_closed, Dryline plans ahead over closed passes.")
    if found.unreachable:
        notes.append(
            f"Dryline found no open road from the start to {', '.join(found.unreachable)}."
        )
    if found.needed:
        breaks = found.needed.break_seconds
        others = "other " if found.not_usable or found.unreachable else ""
        notes.append(
            f"The {others}chosen passes don't all "
            f"fit. Together, they need {duration(found.needed.riding_seconds)} of riding"
            f"{f' and {duration(breaks)} of breaks' if breaks else ''}. "
            + (
                "Each ride names the missing ones."
                if found.loops
                else "Leave earlier, or ride longer."
            )
        )
    if found.unknown:
        names = ", ".join(dict.fromkeys(name for one in found.unknown for name in one.passes))
        notes.append(
            "Pass status unknown: some loops are left out, because nobody has checked lately "
            f"whether these passes are open: {names}."
        )
    elif found.avoids_unknown:
        notes.append(
            "Pass status unknown: Dryline avoids some passes and high roads near the start, "
            "because nobody has checked lately whether they are open."
        )
    if found.unknown or found.avoids_unknown:
        notes.append(
            "With include_unknown, Dryline shows them too. "
            "The roads can be closed, or have snow and ice."
        )
    if not found.loops and found.shortest:
        notes.append(
            f"The shortest way is {found.shortest.name or 'the direct one'}, with "
            f"{duration(found.shortest.riding_seconds)} of riding. "
            "Leave earlier, or ride longer."
        )
    if found.loops:
        notes += [
            "Dryline only knows the passes named here. Check any others on the way.",
            "A forecast can be wrong, and more so for later days.",
        ]
    return notes + _closures(found.closures_checked)


class Chatbot:
    """The tools, and what they share."""

    def __init__(
        self,
        app: ASGIApp,
        planner: Callable[[], Planner | None],
        page: str,
        source_url: str,
        per_hour: int,
    ) -> None:
        self._app = app
        self._planner = planner
        self._page = page
        self._about = {"credits": CREDITS, "source_code": source_url}
        self._limit = TotalLimit(per_hour)
        # Leaves the other threads to riders who use the app itself.
        self._turn = asyncio.Semaphore(1)

    async def _ask[Answer: BaseModel](
        self, path: str, body: dict[str, Any], answer: type[Answer]
    ) -> Answer:
        async with AsyncClient(
            transport=ASGITransport(self._app, client=(INSIDE, 0)),
            base_url="http://dryline",
            headers={"Accept-Encoding": "identity"},
            timeout=Timeout(None),  # The app has its own limits.
        ) as client:
            response = await client.post(path, json=body)
        if response.status_code != 200:
            detail = response.json().get("detail")
            raise ToolError(detail if isinstance(detail, str) else "Check the values.")
        return answer.model_validate_json(response.content)

    @asynccontextmanager
    async def _alone(self) -> AsyncIterator[None]:
        """One question at a time. A question that has begun ends even if nobody waits for it:

        its thread can't be stopped, and the next question would run beside it.
        """
        async with self._turn:
            with CancelScope(shield=True):
                yield

    def _count(self) -> None:
        if not self._limit.take():
            raise ToolError(
                "Too many questions from chatbots. Try again within an hour, or use the app at "
                f"{self._page}"
            )

    def _loaded(self) -> Planner:
        planner = self._planner()
        if planner is None:
            raise ToolError(STILL_LOADING)
        return planner

    async def suggest_rides(
        self,
        ride: Annotated[SuggestionRequest, BeforeValidator(_without_passes)],
        passes: Annotated[list[Name], Field(max_length=MOST_CHOSEN)] | None = None,
    ) -> dict[str, Any]:
        """Suggest motorcycle rides from a start, the best weather first. Takes up to 30 seconds.

        Without `end`, they are round trips. `date` is within the next days, because the forecast
        ends after five. `leave` and `back` are the earliest departure and the latest return.
        `max_riding_minutes` counts riding without breaks. `limits` says what weather the rider
        accepts: `rain` in mm/h, `coldest` in °C, `gusts` in km/h. `is_riding_first` puts the best
        roads before the driest among the rides within these limits. Set `include_unknown` only if
        the rider accepts passes that can be closed. `include_closed` is only for planning ahead: it
        adds rides over closed and unknown passes. Nobody can ride over a closed one now, so say so.
        They come last. `days` are up to five days within the forecast: the answer then says how
        good the best of the rides found would be on each. To see the rides of another day, ask
        again with it as `date`. `fuel` is the range of the motorcycle.

        `passes`, beside `ride`, are the names of mountain passes that round trips must include.
        They only work without `end`.
        Give them in any order, and don't put them in order yourself: Dryline finds different ways.
        `missing_passes` of a ride are those that it leaves out, and `also_on_the_way` are others.
        """
        self._count()
        body = ride.model_dump(mode="json")
        if passes and ride.end:
            raise ToolError("Passes can only be chosen for round trips. Leave out end or passes.")
        chosen = _chosen(passes, self._loaded().pass_names()) if passes else []
        async with self._alone():
            # Loops picked by hand always come back to the start.
            is_made = ride.end or chosen
            paths = ["/api/generated"] if is_made else ["/api/suggestions", "/api/generated"]
            if chosen:
                body["passes"] = chosen
            answers = await asyncio.gather(
                *(self._ask(path, body, SuggestionAnswer) for path in paths), return_exceptions=True
            )
        found = [one for one in answers if isinstance(one, SuggestionAnswer)]
        failed = [one for one in answers if isinstance(one, BaseException)]
        if not found:
            raise failed[0]
        for error in failed:
            if not isinstance(error, ToolError):  # Those have a message for the rider.
                log.error("a part of the rides can't be suggested", exc_info=error)
        checked = [one.closures_checked for one in found]
        both = found[0].model_copy(
            update={
                "loops": sorted(
                    (loop for one in found for loop in one.loops),
                    key=lambda loop: (_is_closed(loop), loop.forecast.rank),
                ),
                "avoids_unknown": found[-1].avoids_unknown,
                "closures_checked": None
                if None in checked
                else min(one for one in checked if one is not None),
            }
        )
        notes = _notes(both)
        if failed:
            notes.insert(0, "Some rides are missing, because a part of Dryline has a problem.")
        days, about_days = _days(ride.days, found)
        notes += about_days
        if len(both.loops) > MOST_RIDES:
            notes.insert(0, f"These are the best {MOST_RIDES} of {len(both.loops)} rides.")
        return {
            "rides": [
                _ride(
                    loop,
                    ride.start,
                    ride.end or ride.start,
                    is_one_way=ride.end is not None,
                    is_fixed=False,
                )
                for loop in both.loops[:MOST_RIDES]
            ],
            **({"not_usable": [_pass(one) for one in both.not_usable]} if chosen else {}),
            **({"days": days} if ride.days else {}),
            "notes": notes,
            **self._about,
        }

    async def check_ride(self, ride: OwnRideRequest) -> dict[str, Any]:
        """Check the weather, pass statuses, and dangers of one ride over given stops, in order.

        With `back`, Dryline finds the best departure from `leave` on. Without it, the ride leaves
        exactly at `leave`. The answer has the weather along the way. `include_closed` keeps
        the ride on closed passes, only to plan ahead. Without it, Dryline leads around them.
        """
        self._count()
        async with self._alone():
            found = await self._ask("/api/rides", ride.model_dump(mode="json"), SuggestionAnswer)
        (loop,) = found.loops
        first, last = ride.stops[0], ride.stops[-1]
        answer = _ride(loop, first, last, is_one_way=first != last, is_fixed=ride.back is None) | {
            "weather": _weather(loop)
        }
        return {"ride": answer, "notes": _notes(found), **self._about}

    async def check_passes(
        self, date: Day, names: Annotated[list[Name], Field(max_length=20)] | None = None
    ) -> dict[str, Any]:
        """Check whether mountain passes are open on a day. Without names, all that Dryline knows.

        A name can be a part, such as "furka".
        """
        self._count()
        midnight, next_midnight = (
            in_utc(date + timedelta(days=days), clock_time.min) for days in (0, 1)
        )
        async with self._alone():
            known, checked = await asyncio.to_thread(
                self._loaded().pass_statuses, date, midnight, next_midnight
            )
        wanted = {
            name: [one for one in known if name.casefold() in one[0].name.casefold()]
            for name in names or []
        }
        chosen = (
            known if not names else [one for one in known if any(one in w for w in wanted.values())]
        )
        passes = []
        for one, status in chosen:
            passes.append(
                _pass(
                    PassAnswer(
                        name=one.name,
                        status=status.state,
                        source=status.source,
                        date=status.date,
                        expires=status.expires,
                        lon=one.point.lon,
                        lat=one.point.lat,
                    )
                )
                | {"lon": one.point.lon, "lat": one.point.lat}
                | (_ban(one.ban) if one.ban and one.ban.applies_on(date) else {})
            )
        notes = [
            f"Dryline doesn't know a pass called {name!r}, so it can't say whether it is open."
            for name, found in wanted.items()
            if not found
        ]
        if any(one["status"] == "unknown" for one in passes):
            notes.append(
                "Unknown means that nobody has checked lately. The road can be closed, "
                "or have snow and ice."
            )
        return {"passes": passes, "notes": notes + _closures(checked), **self._about}

    async def find_meeting_points(self, ride: GroupRequest) -> dict[str, Any]:
        """Find the fuel stations nearest to the start of a ride, where a group can meet.

        One close to the start hints at where the rider lives, so say so.
        """
        self._count()
        async with self._alone():
            found = await self._ask(
                "/api/shared-stops", ride.model_dump(mode="json"), SharedStopsAnswer
            )
        return {
            "meeting_points": [
                {
                    "name": one.name,
                    "lon": one.lon,
                    "lat": one.lat,
                    "from_start": f"{one.metres_from_start / 1000:.1f} km",
                    "warning": "Less than 2 km from the start, so others can guess where the "
                    "rider lives."
                    if one.is_close
                    else None,
                }
                for one in found.proposed
            ],
            "notes": [] if found.proposed else ["No fuel station was found."],
            **self._about,
        }

    async def create_link(self, ride: LinkRequest) -> dict[str, Any]:
        """Create a link that shows a ride to others, from a public meeting point on.

        The link never contains the rider's own start. The page behind it always has the current
        forecast, and can save the ride as GPX. If the ride has warnings, there is no link at first:
        tell the rider all of them, and only after a yes, call this again with their titles in
        `confirmed_warnings`. `end` is a public place, needed if the ride doesn't come back.
        The warnings are only about the ride from the meeting point on, so check the whole ride with
        check_ride first. Set `include_closed` if the ride was planned with it. Otherwise the link
        leads around closed passes.
        """
        self._count()
        planner = self._loaded()
        points = [Point(stop.lon, stop.lat) for stop in ride.stops]
        published, passes = planner.published_stops()
        is_from_loop = any(point in published for point in points[1:-1])
        flags = [point in published or (is_from_loop and point in passes) for point in points]
        body = ride.model_dump(
            mode="json",
            include={"date", "leave", "back", "roads", "meeting", "end", "include_closed"},
        ) | {
            "stops": [
                stop.model_dump() | {"is_public": flag}
                for stop, flag in zip(ride.stops, flags, strict=True)
            ]
        }
        async with self._alone():
            seen = await self._ask("/api/shared-stops", body, SharedStopsAnswer)
            assert seen.seconds_to_meeting is not None
            there = timedelta(seconds=seen.seconds_to_meeting)
            arrival = in_utc(ride.date, ride.leave) + there
            leave = ride.meeting_time or _next_five_minutes(arrival)
            if not ride.meeting_time and in_utc(ride.date, leave) < arrival:
                raise ToolError("The rider only gets to the meeting point on the next day.")
            found = await self._ask(
                "/api/rides",
                {
                    "stops": [{"lon": lon, "lat": lat} for lon, lat in seen.stops],
                    "date": ride.date.isoformat(),
                    "leave": leave.isoformat(),
                    "break_minutes": ride.break_minutes,
                    "roads": ride.roads.model_dump(),
                    "include_closed": ride.include_closed,
                },
                SuggestionAnswer,
            )
        (loop,) = found.loops
        dangers = warnings(loop)
        notes = _notes(found)
        about = {
            "summary": f"{kilometres(loop.metres)}, {duration(loop.riding_seconds)} riding. "
            f"Leave the meeting point at {leave:%H:%M}. {outlook(loop)}",
            "leave_own_start_by": clock(in_utc(ride.date, leave) - there),
            "warnings": [one._asdict() for one in dangers],
            **_age(loop),
        }
        if any(one.title not in ride.confirmed_warnings for one in dangers):
            notes.insert(0, "No link yet: the rider has to confirm all warnings first.")
            return {"link": None, **about, "notes": notes, **self._about}
        link = to_link(self._page, ride, seen.stops, leave, is_from_loop, _is_closed(loop))
        if len(link) > MOST_LINK:
            raise ToolError("This ride has too many stops for a link.")
        return {"link": link, **about, "notes": notes, **self._about}


def _next_five_minutes(moment: datetime) -> clock_time:
    """Rounded before it becomes a clock time, because 02:00 doesn't exist on one night a year."""
    return datetime.fromtimestamp(math.ceil(moment.timestamp() / 300) * 300, SWITZERLAND).time()


def session_manager(
    app: ASGIApp,
    planner: Callable[[], Planner | None],
    page: str,
    source_url: str,
    per_hour: int,
) -> StreamableHTTPSessionManager:
    chatbot = Chatbot(app, planner, page, source_url, per_hour)
    server = MCPServer(
        "Dryline",
        instructions=INSTRUCTIONS,
        website_url=page,
        version="1",
        subscriptions=False,  # Nothing changes, and each one would keep a connection open.
        log_level=None,  # Otherwise it changes how the whole app writes its log (QR11).
    )
    for tool in (
        chatbot.suggest_rides,
        chatbot.check_ride,
        chatbot.check_passes,
        chatbot.find_meeting_points,
        chatbot.create_link,
    ):
        server.add_tool(
            tool, annotations=ToolAnnotations(read_only_hint=True), structured_output=False
        )
    server.streamable_http_app(
        json_response=True,
        json_cancel_on_disconnect=True,
        stateless_http=True,
        # Browsers always say which site asks, so other sites can't use an instance at home.
        # The host isn't checked, because proxies often change it.
        transport_security=TransportSecuritySettings(
            validate_host=False, allowed_origins=[page.rstrip("/")]
        ),
    )
    return server.session_manager
