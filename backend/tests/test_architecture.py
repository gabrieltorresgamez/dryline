import ast
import subprocess
import sys
from pathlib import Path

import dryline.core

# Extend it only with modules that do no input or output.
PURE = {
    "bisect",
    "collections",
    "dataclasses",
    "datetime",
    "enum",
    "itertools",
    "math",
    "random",
    "typing",
}


def test_qr16_core_uses_only_itself_and_pure_standard_library() -> None:
    files = list(Path(next(iter(dryline.core.__path__))).rglob("*.py"))
    assert files
    for file in files:
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, f"{file.name}: use absolute imports"
                names = [node.module or ""]
            else:
                continue
            for name in names:
                inside = name == "dryline.core" or name.startswith("dryline.core.")
                assert inside or name.split(".")[0] in PURE, f"{file.name} imports {name}"


def test_qr20_the_app_starts_without_what_only_the_map_build_needs() -> None:
    """The container doesn't have osmium."""
    code = "import sys; sys.modules['osmium'] = None; import dryline.__main__"
    subprocess.run([sys.executable, "-c", code], check=True)
