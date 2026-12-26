"""Tests for loading and refreshing content from Git (C8, FR31, FR32, QR11)."""

import logging
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from dryline.content.files import ContentError
from dryline.content.git import ContentSource, _scrub
from dryline.core.content import Content

PASS_V1 = b'name = "Klausen"\nlon = 8.8554\nlat = 46.8681\n'
PASS_V2 = b'name = "Klausen"\nlon = 8.8554\nlat = 46.8681\n'
PASS_EXTRA = b'name = "Sattelegg"\nlon = 8.8400\nlat = 47.1200\n'
PASS_INVALID = b'name = ""\nlon = 99.0\nlat = 47.0\n'


def _git_env() -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.org",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.org",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }
    return env


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _write_built_in(path: Path, pass_bytes: bytes = PASS_V1) -> Path:
    (path / "passes").mkdir(parents=True, exist_ok=True)
    (path / "passes" / "klausen.toml").write_bytes(pass_bytes)
    return path


def _init_repo(work: Path, branch: str = "main", object_format: str = "sha1") -> str:
    work.mkdir(parents=True, exist_ok=True)
    _git(work, "init", "-b", branch, f"--object-format={object_format}")
    (work / "content" / "passes").mkdir(parents=True)
    (work / "content" / "passes" / "klausen.toml").write_bytes(PASS_V1)
    _git(work, "add", ".")
    _git(work, "commit", "-m", "v1")
    return _git(work, "rev-parse", "HEAD")


def _noop_check(_content: Content) -> None:
    return None


def test_c8_first_start_without_git(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    source = ContentSource(built_in, tmp_path / "cache", None, "main", _noop_check)
    assert source.version == "built-in"
    assert "klausen" in source.current.passes
    assert source.refresh() is False


def test_fr32_invalid_built_in_raises_at_construction(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in", PASS_INVALID)
    with pytest.raises(ContentError):
        ContentSource(built_in, tmp_path / "cache", None, "main", _noop_check)


def test_c8_refresh_new_commit_and_unchanged_commit(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)
    checks = 0

    def counting_check(_content: Content) -> None:
        nonlocal checks
        checks += 1

    source = ContentSource(built_in, tmp_path / "cache", repo.as_uri(), "main", counting_check)
    assert source.version == "built-in"
    checks = 0

    assert source.refresh() is True
    assert source.version == c1
    assert checks == 1

    # Unchanged commit: nothing to do, returns False, does not re-check.
    assert source.refresh() is False
    assert checks == 1

    # New commit adds a pass.
    (repo / "content" / "passes" / "sattelegg.toml").write_bytes(PASS_EXTRA)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "v2")
    c2 = _git(repo, "rev-parse", "HEAD")

    assert source.refresh() is True
    assert source.version == c2
    assert set(source.current.passes) == {"klausen", "sattelegg"}
    assert checks == 2


def test_fr32_invalid_commit_keeps_old_version_skips_recheck_then_repairs(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)

    fail_on_pass: set[str] = set()
    checks = 0

    def check(content: Content) -> None:
        nonlocal checks
        checks += 1
        for pid in fail_on_pass:
            if pid in content.passes:
                raise ContentError(f"bad track for {pid}")

    source = ContentSource(built_in, tmp_path / "cache", repo.as_uri(), "main", check)
    assert source.refresh() is True
    assert source.version == c1

    # Commit with invalid TOML keeps c1.
    (repo / "content" / "passes" / "broken.toml").write_bytes(PASS_INVALID)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "bad toml")
    with pytest.raises(ContentError):
        source.refresh()
    assert source.version == c1
    assert "broken" not in source.current.passes

    # Same bad commit is not checked again until branch moves.
    checks_before = checks
    assert source.refresh() is False
    assert checks == checks_before
    assert source.version == c1

    # Commit that passes TOML parsing but fails check() also keeps c1 and is not re-checked.
    (repo / "content" / "passes" / "broken.toml").unlink()
    (repo / "content" / "passes" / "sattelegg.toml").write_bytes(PASS_EXTRA)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "fails check")
    fail_on_pass.add("sattelegg")
    checks_before = checks
    with pytest.raises(ContentError):
        source.refresh()
    assert checks == checks_before + 1
    assert source.version == c1

    assert source.refresh() is False
    assert checks == checks_before + 1

    # Repaired commit succeeds.
    fail_on_pass.clear()
    (repo / "content" / "README.md").write_text("repaired\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "repair")
    c_good = _git(repo, "rev-parse", "HEAD")

    assert source.refresh() is True
    assert source.version == c_good
    assert "sattelegg" in source.current.passes


def test_c8_missing_branch_and_gone_repo_keep_old_version(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)

    # Missing branch keeps built-in.
    wrong_branch = ContentSource(built_in, tmp_path / "c1", repo.as_uri(), "nope", _noop_check)
    with pytest.raises(ContentError):
        wrong_branch.refresh()
    assert wrong_branch.version == "built-in"

    # Good fetch, then repository is deleted.
    source = ContentSource(built_in, tmp_path / "c2", repo.as_uri(), "main", _noop_check)
    assert source.refresh() is True
    assert source.version == c1

    shutil.rmtree(repo)
    with pytest.raises(ContentError):
        source.refresh()
    assert source.version == c1
    assert "klausen" in source.current.passes


def test_c8_force_pushed_branch_is_picked_up(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)

    source = ContentSource(built_in, tmp_path / "cache", repo.as_uri(), "main", _noop_check)
    assert source.refresh() is True
    assert source.version == c1

    # Rewrite history (amend / orphan commit) to simulate force-push.
    (repo / "content" / "passes" / "sattelegg.toml").write_bytes(PASS_EXTRA)
    _git(repo, "add", ".")
    _git(repo, "commit", "--amend", "-m", "rewritten")
    c_forced = _git(repo, "rev-parse", "HEAD")
    assert c_forced != c1

    assert source.refresh() is True
    assert source.version == c_forced
    assert "sattelegg" in source.current.passes


def test_fr32_symlink_and_submodule_in_git_content_rejected(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)

    source = ContentSource(built_in, tmp_path / "cache", repo.as_uri(), "main", _noop_check)
    assert source.refresh() is True
    assert source.version == c1

    # Add symlink in content/passes/
    (repo / "content" / "passes" / "link.toml").symlink_to("klausen.toml")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "add symlink")
    with pytest.raises(ContentError):
        source.refresh()
    assert source.version == c1

    # Replace symlink with a gitlink (submodule entry, mode 160000).
    (repo / "content" / "passes" / "link.toml").unlink()
    _git(repo, "rm", "content/passes/link.toml")
    _git(
        repo,
        "update-index",
        "--add",
        "--cacheinfo",
        f"160000,{c1},content/passes/submod",
    )
    _git(repo, "commit", "-m", "add submodule")
    with pytest.raises(ContentError):
        source.refresh()
    assert source.version == c1


def test_c8_broken_cache_is_rebuilt_and_never_fatal(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)
    cache = tmp_path / "cache"

    source = ContentSource(built_in, cache, repo.as_uri(), "main", _noop_check)
    assert source.refresh() is True

    # Corrupt both state.json and repo.git.
    (cache / "state.json").write_text("{not json", encoding="utf-8")
    (cache / "repo.git" / "HEAD").write_text("garbage", encoding="utf-8")

    # Construction falls back to built-in, and refresh rebuilds the cache cleanly.
    restarted = ContentSource(built_in, cache, repo.as_uri(), "main", _noop_check)
    assert restarted.version == "built-in"
    assert restarted.refresh() is True
    assert restarted.version == c1


def test_c8_restart_uses_remembered_version_for_same_branch_only(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "content" / "passes" / "sattelegg.toml").write_bytes(PASS_EXTRA)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "v2")
    c2 = _git(repo, "rev-parse", "HEAD")

    cache = tmp_path / "cache"
    source = ContentSource(built_in, cache, repo.as_uri(), "main", _noop_check)
    assert source.refresh() is True
    assert source.version == c2

    # Delete remote repo: restart with same repo+branch must still load c2 from cache.
    shutil.rmtree(repo)
    restarted = ContentSource(built_in, cache, repo.as_uri(), "main", _noop_check)
    assert restarted.version == c2
    assert "sattelegg" in restarted.current.passes

    # Restart with a different branch must NOT use the remembered version.
    other_branch = ContentSource(built_in, cache, repo.as_uri(), "staging", _noop_check)
    assert other_branch.version == "built-in"
    assert "sattelegg" not in other_branch.current.passes


def test_qr11_credentials_never_appear_in_errors_or_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    secret_user = "alice-token"
    secret_pass = "s3cr3t-p4ssw0rd"
    url = f"http://{secret_user}:{secret_pass}@127.0.0.1:1/org/dryline-content.git"

    source = ContentSource(built_in, tmp_path / "cache", url, "main", _noop_check, timeout=5.0)
    with caplog.at_level(logging.DEBUG), pytest.raises(ContentError) as exc_info:
        source.refresh()

    combined = str(exc_info.value) + "\n" + "\n".join(r.getMessage() for r in caplog.records)
    assert secret_user not in combined
    assert secret_pass not in combined
    assert "127.0.0.1" in str(exc_info.value)
    assert "/org/dryline-content.git" in str(exc_info.value)


def test_c8_rejects_disallowed_protocols_and_option_injection(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    with pytest.raises(ContentError):
        ContentSource(built_in, tmp_path / "c1", "ssh://example.org/repo.git", "main", _noop_check)
    with pytest.raises(ContentError):
        ContentSource(built_in, tmp_path / "c2", "--upload-pack=evil", "main", _noop_check)
    with pytest.raises(ContentError):
        ContentSource(built_in, tmp_path / "c3", "file:///tmp/repo", "-bad-branch", _noop_check)


def test_c8_two_instances_sharing_one_cache(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    repo = tmp_path / "repo"
    c1 = _init_repo(repo)
    cache = tmp_path / "shared_cache"

    s1 = ContentSource(built_in, cache, repo.as_uri(), "main", _noop_check)
    s2 = ContentSource(built_in, cache, repo.as_uri(), "main", _noop_check)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(s1.refresh)
        f2 = pool.submit(s2.refresh)
        assert f1.result() is True
        assert f2.result() is True

    assert s1.version == c1
    assert s2.version == c1

    (repo / "content" / "passes" / "sattelegg.toml").write_bytes(PASS_EXTRA)
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "v2")
    c2 = _git(repo, "rev-parse", "HEAD")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(s1.refresh)
        f2 = pool.submit(s2.refresh)
        assert f1.result() is True
        assert f2.result() is True

    assert s1.version == c2
    assert s2.version == c2
    assert "sattelegg" in s1.current.passes
    assert "sattelegg" in s2.current.passes


def test_c8_lock_left_by_a_killed_git_does_not_block_updates(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _init_repo(work)
    source = ContentSource(
        _write_built_in(tmp_path / "built_in"),
        tmp_path / "cache",
        work.as_uri(),
        "main",
        _noop_check,
    )
    assert source.refresh() is True
    (work / "content" / "passes" / "sattelegg.toml").write_bytes(PASS_EXTRA)
    _git(work, "add", ".")
    _git(work, "commit", "-m", "v2")
    (tmp_path / "cache" / "repo.git" / "shallow.lock").touch()
    assert source.refresh() is True
    assert "sattelegg" in source.current.passes


def test_c8_both_git_formats_work_and_survive_a_restart(tmp_path: Path) -> None:
    built_in = _write_built_in(tmp_path / "built_in")
    for object_format in ("sha256", "sha1"):  # The second one replaces the cache of the first.
        work = tmp_path / object_format
        commit = _init_repo(work, object_format=object_format)
        address = work.as_uri()
        source = ContentSource(built_in, tmp_path / "cache", address, "main", _noop_check)
        assert source.refresh() is True
        again = ContentSource(built_in, tmp_path / "cache", address, "main", _noop_check)
        assert source.version == again.version == commit


def test_c8_a_short_failure_does_not_block_a_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "work"
    commit = _init_repo(work)
    source = ContentSource(
        _write_built_in(tmp_path / "built_in"),
        tmp_path / "cache",
        work.as_uri(),
        "main",
        _noop_check,
    )
    run = subprocess.run

    def fails_once(cmd: list[str], **options: object) -> object:
        if "ls-tree" in cmd:
            monkeypatch.undo()
            raise subprocess.TimeoutExpired(cmd, 1)
        return run(cmd, **options)  # type: ignore[call-overload]

    monkeypatch.setattr(subprocess, "run", fails_once)
    with pytest.raises(ContentError, match="timed out"):
        source.refresh()
    assert source.refresh() is True
    assert source.version == commit


def test_c8_a_strange_file_name_can_be_logged(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _init_repo(work)
    (work / "content" / "passes" / os.fsdecode(b"\xff.toml")).write_bytes(PASS_V1)
    _git(work, "add", ".")
    _git(work, "commit", "-m", "strange")
    built_in = _write_built_in(tmp_path / "built_in")
    source = ContentSource(built_in, tmp_path / "cache", work.as_uri(), "main", _noop_check)
    with pytest.raises(ContentError) as error:
        source.refresh()
    assert str(error.value).encode()


def test_qr11_a_password_with_an_at_sign_is_removed_completely() -> None:
    text = _scrub("fatal: https://user:p@ss@example.org/other.git", None, None)
    assert text == "fatal: https://example.org/other.git"
