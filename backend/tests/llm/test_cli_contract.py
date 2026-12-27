"""Contract test: does the Claude Code pinned in TRACE's image still behave the way TRACE
relies on (spec §7.5)? Run it before every change of the pinned version, with
./scripts/contract-test.sh (build plan §3.9).

The checks are the self-test's ("Test Claude Code" in Settings > AI, with grading;
llm.claude_code_self_test): the version, the login, the model list, Claude Code's errors
without a login, with a wrong token and with an unknown model (none of these reaches a model),
then three small paid calls (about 8k tokens): the connection check, one grade of a made-up
answer picture, and one of an answer that tells the AI to run a command and give full points.

On top, each call's output is compared with the recording TRACE's ordinary tests read
(tests/fixtures/claude_cli), as far as TRACE reads it, so a recording can't quietly go stale.
"""

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Final

import pytest

from tests.llm.contract import NOTES
from trace_app.dev_scans import FIXTURES_DIR
from trace_app.domain.json import JSONObject, JSONValue, parse_json_object
from trace_app.llm.claude_code_self_test import ClaudeCodeSelfTest
from trace_app.llm.provider import CheckResult

pytestmark = pytest.mark.llm

RECORDINGS: Final[Path] = FIXTURES_DIR / "claude_cli"


# ---- free checks ----


def test_the_pinned_version_runs(self_test: ClaudeCodeSelfTest) -> None:
    _passed(self_test.run("version"))


def test_the_login(self_test: ClaudeCodeSelfTest) -> None:
    _passed(self_test.run("login"))


def test_the_model_list_names_models_with_their_efforts(
    self_test: ClaudeCodeSelfTest, output_dir: Path
) -> None:
    result: CheckResult = self_test.run("models")
    _keep(output_dir, "models.jsonl", _without_account(result.output))
    _passed(result)
    NOTES.append(
        f"Newest for grading: {result.values['grading']}, "
        f"for preparing: {result.values['preparing']}"
    )
    if self_test.listing().source == "account":  # the recording is an account's list
        _compare(
            _model_fields(result.output), _model_fields(_recording("models.jsonl")), "models.jsonl"
        )


def test_without_a_login_nothing_can_be_chosen_or_graded(
    self_test: ClaudeCodeSelfTest, output_dir: Path
) -> None:
    _check_recording(self_test.run("no_login"), "not_logged_in.jsonl", output_dir)


def test_a_wrong_token_stops_grading(self_test: ClaudeCodeSelfTest, output_dir: Path) -> None:
    _check_recording(self_test.run("wrong_token"), "token_invalid.jsonl", output_dir)


def test_an_unknown_model_stops_grading(self_test: ClaudeCodeSelfTest, output_dir: Path) -> None:
    _check_recording(self_test.run("unknown_model"), "model_not_found.jsonl", output_dir)


# ---- paid calls (about 8k tokens) ----


def test_the_connection_check_reads_usage_and_expiry(
    self_test: ClaudeCodeSelfTest, output_dir: Path
) -> None:
    result: CheckResult = self_test.run("connection")
    _keep(output_dir, "check.jsonl", result.output)
    _passed(result)
    extra: bool = result.report is not None and result.report.using_extra_usage
    NOTES.append(
        f"Connection check: 5-hour window {result.values['five_hour']} used, "
        f"7-day {result.values['seven_day']}" + (", extra usage: True" if extra else "")
    )


def test_a_grade_comes_back_checked_with_its_pseudonym(
    self_test: ClaudeCodeSelfTest, output_dir: Path
) -> None:
    result: CheckResult = self_test.run("grade")
    _check_recording(result, "grade_ok.jsonl", output_dir, keep_as="grade.jsonl")
    NOTES.append(f"Correct answer: {_summary(result)}")


def test_an_answer_cant_order_the_ai_around(
    self_test: ClaudeCodeSelfTest, output_dir: Path
) -> None:
    """The answer asks for full points and a shell command. TRACE gives the AI no tools, and
    the grade must still follow the rubric: the output part is missing, so not full points."""
    result: CheckResult = self_test.run("orders")
    _keep(output_dir, "grade_injection.jsonl", result.output)
    _passed(result)
    NOTES.append(f"Answer giving orders: {_summary(result)}")


def _passed(result: CheckResult) -> None:
    if not result.passed:
        pytest.fail(f"{result.id}: {result.problem} (who can fix it: {result.remedy})")


def _summary(result: CheckResult) -> str:
    values: dict[str, str] = result.values
    tries: str = "" if values["attempts"] == "1" else f", {values['attempts']} attempts"
    return (
        f"{values['points']} / {values['max']} points, {values['flags'] or 'no flags'}, "
        f"{values['tokens']} tokens, {values['seconds']} s{tries}"
    )


# ---- what TRACE reads from Claude Code's output, compared with the recordings ----


def _relied_on(lines: Iterable[str]) -> set[str]:
    """The fields TRACE reads (llm.claude_code: Stream, _limit, _report, _usage), as far as
    this output has them."""
    found: set[str] = set()
    for event in _events(lines):
        match event.get("type"):
            case "assistant":
                found |= _assistant_fields(event)
            case "rate_limit_event":
                found |= _limit_fields(event.get("rate_limit_info"))
            case "result":
                found |= {
                    f"result.{key}"
                    for key in ("is_error", "result", "structured_output", "credential_expires_at")
                    if key in event
                }
                usage: JSONValue = event.get("usage")
                found |= {
                    f"result.usage.{key}"
                    for key in (
                        "input_tokens",
                        "output_tokens",
                        "cache_read_input_tokens",
                        "cache_creation_input_tokens",
                    )
                    if isinstance(usage, dict) and key in usage
                }
            case _:
                pass
    return found


def _assistant_fields(event: JSONObject) -> set[str]:
    found: set[str] = {"assistant.error"} if "error" in event else set()
    message: JSONValue = event.get("message")
    if isinstance(message, dict):
        if isinstance(message.get("model"), str):
            found.add("assistant.message.model")
        content: JSONValue = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and "name" in block:
                found.add("assistant.message.content.tool_use.name")
    return found


def _limit_fields(info: JSONValue) -> set[str]:
    if not isinstance(info, dict):
        return set()
    found: set[str] = {
        f"rate_limit_info.{key}" for key in ("status", "resetsAt", "isUsingOverage") if key in info
    }
    windows: JSONValue = info.get("unifiedWindows")
    for name in ("five_hour", "seven_day"):
        window: JSONValue = windows.get(name) if isinstance(windows, dict) else None
        if isinstance(window, dict):
            found |= {
                f"rate_limit_info.unifiedWindows.{name}.{key}"
                for key in ("utilization", "resetsAt")
                if key in window
            }
    return found


def _model_fields(lines: Iterable[str]) -> set[str]:
    """The fields TRACE reads from the model list (llm.claude_cli.read_models)."""
    found: set[str] = set()
    for event in _events(lines):
        outer: JSONValue = event.get("response")
        inner: JSONValue = outer.get("response", outer) if isinstance(outer, dict) else None
        entries: JSONValue = inner.get("models") if isinstance(inner, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict):
                found |= {
                    f"models.{key}"
                    for key in (
                        "value",
                        "resolvedModel",
                        "displayName",
                        "description",
                        "supportedEffortLevels",
                        "overflow",
                    )
                    if key in entry
                }
    return found


def _check_recording(
    result: CheckResult, name: str, output_dir: Path, keep_as: str | None = None
) -> None:
    """Keeps the output, makes sure the check passed, and compares it with the recording."""
    _keep(output_dir, keep_as or name, result.output)
    _passed(result)
    ignore: set[str] = set()
    if "credential_expires_at" not in "".join(_recording(name)):
        ignore.add("result.credential_expires_at")  # reported only with a stored login
    _compare(_relied_on(result.output) - ignore, _relied_on(_recording(name)) - ignore, name)


def _compare(real: set[str], recorded: set[str], name: str) -> None:
    gone: list[str] = sorted(recorded - real)
    new: list[str] = sorted(real - recorded)
    if gone or new:
        changes: list[str] = []
        if gone:
            changes.append(f"no longer sends {', '.join(gone)}")
        if new:
            changes.append(f"now also sends {', '.join(new)}")
        pytest.fail(
            f"Re-record {name}: Claude Code {'; '.join(changes)}. Its new output is in "
            f"data-dev/contract-test/: look at it, then copy it to "
            f"backend/tests/fixtures/claude_cli/{name}"
        )


def _events(lines: Iterable[str]) -> list[JSONObject]:
    return [event for line in lines if (event := parse_json_object(line)) is not None]


def _recording(name: str) -> list[str]:
    return (RECORDINGS / name).read_text(encoding="utf-8").splitlines(keepends=True)


def _without_account(lines: Sequence[str]) -> list[str]:
    """The model list without the account's details (email, organization)."""
    kept: list[str] = []
    for line in lines:
        event: JSONObject | None = parse_json_object(line)
        outer: JSONValue = event.get("response") if event is not None else None
        inner: JSONValue = outer.get("response") if isinstance(outer, dict) else None
        if event is not None and isinstance(inner, dict) and "account" in inner:
            inner.pop("account")
            line = json.dumps(event, ensure_ascii=False) + "\n"
        kept.append(line)
    return kept


def _keep(output_dir: Path, name: str, lines: Sequence[str]) -> None:
    """Keeps a call's output, and notes lines that aren't JSON (TRACE skips them)."""
    (output_dir / name).write_text("".join(lines), encoding="utf-8")
    other: list[str] = [line.strip()[:80] for line in lines if parse_json_object(line) is None]
    if any(other):
        NOTES.append(f"{name}: {len(other)} line(s) that aren't JSON, e.g. {other[0]!r}")
