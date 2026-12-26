import logging
import sys
import threading

import pytest

from dryline.logs import set_up_logs

SECRET = "47.3782,8.5402 from 203.0.113.7"


def fail() -> None:
    try:
        raise ValueError(SECRET)
    except ValueError as error:
        raise RuntimeError(SECRET) from error


def test_qr11_errors_show_the_code_line_but_not_the_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_up_logs()
    try:
        fail()
    except RuntimeError:
        logging.getLogger("uvicorn.error").exception("Exception in ASGI application")
    out = capsys.readouterr().out
    assert SECRET not in out
    assert "builtins.RuntimeError" in out and "builtins.ValueError" in out
    assert "test_logs.py" in out and "in fail" in out


def test_qr11_messages_of_unchecked_libraries_are_hidden(
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_up_logs()
    logging.getLogger("asyncio").error("Task failed: %s", SECRET)
    out = capsys.readouterr().out
    assert "asyncio" in out and SECRET not in out


def test_qr11_failing_threads_do_not_print_their_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_up_logs()
    thread = threading.Thread(target=fail)
    thread.start()
    thread.join()
    captured = capsys.readouterr()
    assert "an error was not handled" in captured.out
    assert SECRET not in captured.out + captured.err


def test_qr11_own_messages_are_shown(capsys: pytest.CaptureFixture[str]) -> None:
    set_up_logs()
    logging.getLogger("dryline.start").info("map package loaded")
    assert "map package loaded" in capsys.readouterr().out


def test_qr11_a_broken_log_call_does_not_print_its_arguments(
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_up_logs()
    logging.getLogger("dryline").error("%d", SECRET)
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err


def test_qr11_crashes_and_failing_finalizers_do_not_print_their_message(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Restores what set_up_logs replaces, because the whole test run shares these.
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(sys, "unraisablehook", sys.unraisablehook)
    set_up_logs()
    try:
        fail()
    except RuntimeError as error:
        sys.excepthook(type(error), error, error.__traceback__)

    class Finalizer:
        def __del__(self) -> None:
            fail()

    Finalizer()
    captured = capsys.readouterr()
    assert captured.out.count("an error was not handled") == 2
    assert SECRET not in captured.out + captured.err
