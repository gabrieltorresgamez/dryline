import ast
import sys
from pathlib import Path

import dryline.core

IO_MODULES = {"http", "io", "os", "pathlib", "shutil", "socket", "sqlite3", "subprocess", "urllib"}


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
                top = name.split(".")[0]
                pure = top in sys.stdlib_module_names and top not in IO_MODULES
                inside = name == "dryline.core" or name.startswith("dryline.core.")
                assert pure or inside, f"{file.name} imports {name}"
