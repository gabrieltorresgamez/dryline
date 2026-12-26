"""Command line check for curated content folders (FR32)."""

from __future__ import annotations

import argparse
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path

from dryline.content.files import ContentError, read_folder
from dryline.content.tracks import check_tracks
from dryline.core.routing import RoutingError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m dryline.content",
        description="Validate curated loops and passes in a content folder.",
    )
    parser.add_argument("folder", type=Path, help="Path to the content folder.")
    parser.add_argument(
        "--tiles",
        type=Path,
        default=None,
        help="Optional Valhalla tiles.tar to verify loop tracks and pass proximity.",
    )
    args = parser.parse_args(argv)

    try:
        content = read_folder(args.folder)
        if args.tiles is not None:
            from dryline.adapters.valhalla import ValhallaRouter

            router = ValhallaRouter(args.tiles)
            check_tracks(content, router)
    except (
        ContentError,
        RoutingError,
        FileNotFoundError,
        ValueError,
        tarfile.TarError,
        OSError,
    ) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
