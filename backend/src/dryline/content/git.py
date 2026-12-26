"""Load and refresh curated content from a Git repository safely (C8, FR31, FR32, QR11)."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from dryline.content.files import (
    MAX_FILE_BYTES,
    MAX_FILES,
    ContentError,
    TemporaryContentError,
    read_content,
    read_folder,
)
from dryline.core.content import Content

BUILT_IN_VERSION = "built-in"
MAX_TOTAL_BYTES = 16 * 1024 * 1024
DEFAULT_GIT_TIMEOUT = 30.0

_ALLOWED_SCHEMES = frozenset({"https", "http", "file"})
_CREDENTIAL_URL_RE = re.compile(r"(https?://)[^/\s]+@")
_COMMIT_SHA_RE = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
_BAD_BRANCH_CHARS = frozenset(" \t\r\n~^:?*[\\")

_SAFE_GIT_CONFIG = (
    "-c",
    "protocol.allow=never",
    "-c",
    "protocol.https.allow=always",
    "-c",
    "protocol.http.allow=always",
    "-c",
    "protocol.file.allow=always",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "submodule.recurse=false",
    "-c",
    "fetch.recurseSubmodules=false",
    "-c",
    "core.symlinks=false",
    # In the background it would outlive the cache lock, and nobody would collect the process.
    "-c",
    "gc.autoDetach=false",
    # Lets Git give up on a silent server by itself. Killing it would leave its helpers running.
    "-c",
    "http.lowSpeedLimit=1",
    "-c",
    "http.lowSpeedTime=20",
    "-c",
    "maintenance.autoDetach=false",
)


def check_repository(repository: str) -> str:
    """Validate repository URL and return a credential-free label (host + path)."""
    if not repository or repository.startswith("-"):
        raise ContentError("invalid git repository address")
    if any(ch.isspace() or ord(ch) < 32 for ch in repository):
        raise ContentError("invalid git repository address")

    try:
        parsed = urllib.parse.urlsplit(repository)
        port = parsed.port
    except ValueError:
        raise ContentError("invalid git repository address") from None
    scheme = parsed.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise ContentError(f"unsupported git repository protocol: {scheme or 'none'}")

    if scheme == "file":
        if not parsed.path or parsed.username is not None or parsed.password is not None:
            raise ContentError("invalid file:// repository address")
        return f"file://{parsed.path}"

    if not parsed.hostname:
        raise ContentError("git repository address has no host")
    host = parsed.hostname
    if port is not None:
        host = f"{host}:{port}"
    return f"{host}{parsed.path}"


def check_branch(branch: str) -> None:
    if (
        not branch
        or branch.startswith("-")
        or branch.startswith("/")
        or branch.endswith("/")
        or branch.endswith(".lock")
        or ".." in branch
        or "@{" in branch
        or "//" in branch
        or any(ch in _BAD_BRANCH_CHARS or ord(ch) < 32 for ch in branch)
    ):
        raise ContentError("invalid git branch name")


def _scrub(text: str, repository: str | None, safe_label: str | None) -> str:
    if repository and safe_label:
        text = text.replace(repository, safe_label)
    return _CREDENTIAL_URL_RE.sub(r"\1", text)


def _object_format(commit: str) -> str:
    return "sha1" if len(commit) == 40 else "sha256"


def _git_env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GCM_INTERACTIVE": "never",
        "LC_ALL": "C",
    }


def _atomic_write_json(path: Path, payload: dict[str, str]) -> None:
    data = json.dumps(payload, sort_keys=True).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix="state.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class ContentSource:
    """Provides the current validated Content and refreshes it atomically from Git."""

    def __init__(
        self,
        built_in: Path,
        cache: Path,
        repository: str | None,
        branch: str,
        check: Callable[[Content], None],
        *,
        timeout: float = DEFAULT_GIT_TIMEOUT,
    ) -> None:
        self._built_in = built_in
        self._cache = cache
        self._repository = repository
        self._safe_repo: str | None = None
        if repository is not None:
            self._safe_repo = check_repository(repository)
            check_branch(branch)
        self._branch = branch
        self._check = check
        self._timeout = timeout
        self._thread_lock = threading.Lock()
        self._failed_commit: str | None = None

        cached = self._load_cached()
        if cached is not None:
            self._state: tuple[Content, str] = cached
        else:
            content = read_folder(built_in)
            self._check(content)
            self._state = (content, BUILT_IN_VERSION)

    @property
    def current(self) -> Content:
        """The latest validated content snapshot."""
        return self._state[0]

    @property
    def version(self) -> str:
        """'built-in' or the Git commit id of `current`."""
        return self._state[1]

    @property
    def _repo_dir(self) -> Path:
        return self._cache / "repo.git"

    @property
    def _state_path(self) -> Path:
        return self._cache / "state.json"

    @contextmanager
    def _cache_lock(self) -> Iterator[None]:
        self._cache.mkdir(parents=True, exist_ok=True)
        lock_path = self._cache / "content.lock"
        with lock_path.open("a+b") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _run_git(
        self,
        args: list[str],
        *,
        git_dir: Path | None = None,
        stdin: bytes | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        cmd = ["git", *_SAFE_GIT_CONFIG]
        if git_dir is not None:
            cmd.extend(["--git-dir", str(git_dir)])
        cmd.extend(args)
        try:
            return subprocess.run(
                cmd,
                input=stdin,
                env=_git_env(),
                capture_output=True,
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TemporaryContentError(
                f"git command timed out after {self._timeout:.0f} s"
            ) from exc
        except OSError as exc:
            raise TemporaryContentError(f"could not run git: {exc.strerror}") from exc

    def _is_repo_healthy(self, object_format: str) -> bool:
        if not (self._repo_dir / "HEAD").is_file():
            return False
        res = self._run_git(
            ["rev-parse", "--is-bare-repository", "--show-object-format"], git_dir=self._repo_dir
        )
        return res.returncode == 0 and res.stdout.decode().split() == ["true", object_format]

    def _reset_repo(self, object_format: str) -> None:
        if self._repo_dir.is_symlink() or self._repo_dir.is_file():
            self._repo_dir.unlink()
        else:
            shutil.rmtree(self._repo_dir, ignore_errors=True)
        res = self._run_git(
            [
                "init",
                "--bare",
                "--quiet",
                f"--object-format={object_format}",
                "--",
                str(self._repo_dir),
            ]
        )
        if res.returncode != 0:
            err = _scrub(
                res.stderr.decode("utf-8", errors="replace").strip(),
                self._repository,
                self._safe_repo,
            )
            raise TemporaryContentError(f"could not initialise git cache: {err}")

    def _read_commit_files(self, commit: str) -> dict[str, bytes]:
        ls = self._run_git(
            ["ls-tree", "-r", "-z", "-l", commit, "--", "content"],
            git_dir=self._repo_dir,
        )
        if ls.returncode != 0:
            err = ls.stderr.decode("utf-8", errors="replace").strip()
            raise TemporaryContentError(f"could not list content tree: {err}")

        blobs: list[tuple[str, str, int]] = []
        problems: list[str] = []
        total_bytes = 0

        for record in ls.stdout.split(b"\x00"):
            if not record:
                continue
            tab = record.find(b"\t")
            if tab < 0:
                problems.append("content: malformed git tree entry")
                continue
            meta = record[:tab].decode("ascii", errors="replace").split()
            raw_path = record[tab + 1 :].decode("utf-8", errors="replace")
            if len(meta) != 4:
                problems.append(f"{raw_path}: malformed git tree metadata")
                continue
            mode, obj_type, obj_id, size_str = meta

            if mode == "120000":
                problems.append(f"{raw_path}: symbolic links are not allowed")
                continue
            if mode == "160000" or obj_type == "commit":
                problems.append(f"{raw_path}: submodules are not allowed")
                continue
            if mode not in ("100644", "100755") or obj_type != "blob":
                problems.append(f"{raw_path}: not a regular file (mode {mode})")
                continue
            if not raw_path.startswith("content/"):
                problems.append(f"{raw_path}: expected files inside 'content/'")
                continue

            rel_path = raw_path[len("content/") :]
            try:
                size = int(size_str)
            except ValueError:
                problems.append(f"{rel_path}: unknown file size")
                continue

            if len(blobs) >= MAX_FILES:
                problems.append(f"content: too many files (exceeds limit of {MAX_FILES})")
                break
            if size > MAX_FILE_BYTES:
                problems.append(f"{rel_path}: file exceeds {MAX_FILE_BYTES} bytes")
                continue
            total_bytes += size
            if total_bytes > MAX_TOTAL_BYTES:
                problems.append(f"content: total size exceeds {MAX_TOTAL_BYTES} bytes")
                break
            blobs.append((rel_path, obj_id, size))

        if problems:
            raise ContentError("\n".join(problems))
        if not blobs:
            return {}

        stdin = "".join(f"{obj_id}\n" for _, obj_id, _ in blobs).encode("ascii")
        cat = self._run_git(["cat-file", "--batch"], git_dir=self._repo_dir, stdin=stdin)
        if cat.returncode != 0:
            err = cat.stderr.decode("utf-8", errors="replace").strip()
            raise TemporaryContentError(f"could not read git blobs: {err}")

        out = cat.stdout
        pos = 0
        files: dict[str, bytes] = {}
        for rel_path, _obj_id, _expected_size in blobs:
            nl = out.find(b"\n", pos)
            if nl < 0:
                raise TemporaryContentError(f"{rel_path}: truncated git object stream")
            header = out[pos:nl].decode("ascii", errors="replace").split()
            if len(header) != 3 or header[1] != "blob":
                raise TemporaryContentError(f"{rel_path}: missing git blob")
            size = int(header[2])
            start = nl + 1
            end = start + size
            if end > len(out):
                raise TemporaryContentError(f"{rel_path}: truncated git blob")
            files[rel_path] = out[start:end]
            pos = end + 1  # Skip trailing newline emitted by cat-file --batch.

        return files

    def _load_cached(self) -> tuple[Content, str] | None:
        if self._repository is None or not self._state_path.is_file():
            return None
        try:
            with self._cache_lock():
                raw = json.loads(self._state_path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return None
                if (
                    raw.get("repository") != self._safe_repo
                    or raw.get("branch") != self._branch
                    or not isinstance(raw.get("commit"), str)
                    or not _COMMIT_SHA_RE.match(raw["commit"])
                ):
                    return None
                commit: str = raw["commit"]
                if not self._is_repo_healthy(_object_format(commit)):
                    return None
                files = self._read_commit_files(commit)
                content = read_content(files)
                self._check(content)
                return (content, commit)
        except (OSError, ValueError, ContentError):
            return None

    def _fetch_error(self, stderr: bytes) -> ContentError:
        text = stderr.decode("utf-8", errors="replace").strip() or "the branch does not exist"
        err = _scrub(text, self._repository, self._safe_repo)
        return ContentError(f"could not fetch {self._safe_repo} ({self._branch}): {err}")

    def _newest_commit(self) -> str:
        assert self._repository is not None
        res = self._run_git(["ls-remote", "--", self._repository, f"refs/heads/{self._branch}"])
        if res.returncode == 0:
            for line in res.stdout.decode("utf-8", errors="replace").splitlines():
                commit, _, name = line.partition("\t")
                # Git also answers with other names that end the same way.
                if name == f"refs/heads/{self._branch}" and _COMMIT_SHA_RE.match(commit):
                    return commit
        raise self._fetch_error(res.stderr)

    def _fetch_branch(self, object_format: str) -> str:
        """Git can only fetch into a repository of the same format, SHA-1 or SHA-256."""
        assert self._repository is not None
        assert self._safe_repo is not None

        refspec = f"+refs/heads/{self._branch}:refs/dryline/fetched"
        fetch_args = [
            "fetch",
            "--depth=1",
            "--no-tags",
            "--no-recurse-submodules",
            "--force",
            "--",
            self._repository,
            refspec,
        ]

        # We hold the cache lock, so any lock of Git is left over from a killed one, and would
        # make every later fetch fail.
        for left_over in self._repo_dir.rglob("*.lock"):
            left_over.unlink(missing_ok=True)

        existed = self._repo_dir.exists()
        if not self._is_repo_healthy(object_format):
            self._reset_repo(object_format)
            existed = False

        res = self._run_git(fetch_args, git_dir=self._repo_dir)
        if res.returncode != 0 and existed:
            # If the local bare repo is corrupt, throw it away and rebuild once.
            fsck = self._run_git(["fsck", "--no-dangling"], git_dir=self._repo_dir)
            if fsck.returncode != 0:
                self._reset_repo(object_format)
                res = self._run_git(fetch_args, git_dir=self._repo_dir)

        if res.returncode != 0:
            raise self._fetch_error(res.stderr)

        rev = self._run_git(
            ["rev-parse", "--verify", "refs/dryline/fetched^{commit}"],
            git_dir=self._repo_dir,
        )
        if rev.returncode != 0:
            raise ContentError(f"could not resolve fetched commit for branch '{self._branch}'")
        commit = rev.stdout.decode("ascii").strip()
        if not _COMMIT_SHA_RE.match(commit):
            raise ContentError("git returned an unexpected commit id")
        return commit

    def refresh(self) -> bool:
        """Fetch the newest commit, validate it, and swap it in atomically.

        Returns True if a new valid version was loaded, False if nothing changed.
        Raises ContentError on fetch or validation errors while keeping the old version.
        """
        if self._repository is None:
            return False

        with self._thread_lock, self._cache_lock():
            commit = self._newest_commit()
            if commit == self._state[1] or commit == self._failed_commit:
                return False

            commit = self._fetch_branch(_object_format(commit))
            try:
                files = self._read_commit_files(commit)
                new_content = read_content(files)
                self._check(new_content)
            except TemporaryContentError:
                raise
            except ContentError:
                self._failed_commit = commit
                raise

            # Keep the validated commit reachable so future shallow fetches preserve it.
            self._run_git(["update-ref", "refs/dryline/valid", commit], git_dir=self._repo_dir)
            assert self._safe_repo is not None
            _atomic_write_json(
                self._state_path,
                {"repository": self._safe_repo, "branch": self._branch, "commit": commit},
            )
            self._state = (new_content, commit)
            self._failed_commit = None
            return True
