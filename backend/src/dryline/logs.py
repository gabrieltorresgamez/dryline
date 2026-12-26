"""Logs without IP addresses, locations, or routes, also when something fails (QR11)."""

import logging
import sys
import threading
import traceback
from types import TracebackType

type ExcInfo = (
    tuple[type[BaseException], BaseException, TracebackType | None] | tuple[None, None, None]
)

# Only these write messages we have checked. Any other library could put rider data in its own.
CHECKED = ("dryline", "uvicorn")


class PrivateFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if record.name.split(".")[0] not in CHECKED:
            record = logging.makeLogRecord(
                {**record.__dict__, "msg": "(message hidden for privacy)", "args": None}
            )
        record.exc_text = None  # Another handler may have cached the full text.
        return super().format(record)

    def formatException(self, ei: ExcInfo) -> str:
        """Error types and code lines only, because error messages can contain rider data."""
        lines: list[str] = []
        error, seen = ei[1], set[int]()
        while error and id(error) not in seen:
            seen.add(id(error))
            lines.append(f"{type(error).__module__}.{type(error).__qualname__}")
            for frame in traceback.extract_tb(error.__traceback__):
                lines.append(f"  {frame.filename}:{frame.lineno} in {frame.name}")
            error = error.__cause__ or error.__context__
        return "\n".join(lines)


def _failed(
    kind: type[BaseException], error: BaseException | None, trace: TracebackType | None
) -> None:
    exc_info = (kind, error, trace) if error else None
    logging.getLogger("dryline").error("an error was not handled", exc_info=exc_info)


def set_up_logs() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(PrivateFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    for name in CHECKED:
        logging.getLogger(name).setLevel(logging.INFO)
    # Python prints these three with their full message.
    sys.excepthook = _failed
    sys.unraisablehook = lambda args: _failed(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = lambda args: _failed(args.exc_type, args.exc_value, args.exc_traceback)
    logging.raiseExceptions = False  # Python would print the arguments of a broken log call.
