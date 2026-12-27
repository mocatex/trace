"""Claude Code's self-test (M8 step 4b), against recorded output: each check passes when Claude
Code behaves as TRACE relies on, and a failed one says who can fix it."""

import json
from datetime import UTC, datetime
from io import BytesIO

import pytest
from PIL import Image

from tests.fake_claude import FakeClaude, lines
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.claude_code_self_test import FREE, PAID, UNKNOWN_MODEL, picture
from trace_app.llm.provider import CheckResult, ModelChoice, ProviderSettings, SelfTest

GRADING = ModelChoice(model="claude-opus-5-6", effort="high", by_teacher=False)
RESETS: datetime = datetime(2026, 12, 27, 16, 30, tzinfo=UTC)


def self_test(claude: FakeClaude, with_grading: bool = False) -> SelfTest:
    test: SelfTest | None = claude.provider().self_test(
        ProviderSettings(grading=GRADING), with_grading=with_grading
    )
    assert test is not None
    return test


def run_all(test: SelfTest) -> dict[str, CheckResult]:
    return {check: test.run(check) for check in test.checks}


def logged_in(**answers: list[str]) -> FakeClaude:
    """With the web login; an unknown model is refused as by the real Claude Code."""
    return FakeClaude(
        stored=True, answers={UNKNOWN_MODEL: lines("model_not_found.jsonl")} | answers
    )


def graded(points: int) -> list[str]:
    """grade_ok.jsonl with these points (split over both criteria)."""
    changed: list[str] = []
    for line in lines("grade_ok.jsonl"):
        event = json.loads(line)
        output = event.get("structured_output") if event.get("type") == "result" else None
        if isinstance(output, dict):
            output["points"] = points
            output["breakdown"][0]["points"] = min(points, 2)
            output["breakdown"][1]["points"] = max(points - 2, 0)
        changed.append(json.dumps(event) + "\n")
    return changed


def refused() -> list[str]:
    """A call the usage limit stops: Claude Code reports it before anything else."""
    recorded: list[str] = lines("grade_ok.jsonl")
    limit = next(json.loads(line) for line in recorded if '"rate_limit_event"' in line)
    limit["rate_limit_info"].update(
        status="rejected", isUsingOverage=False, resetsAt=int(RESETS.timestamp())
    )
    return [recorded[0], json.dumps(limit) + "\n", *recorded[1:]]


def test_every_free_check_passes_with_the_login() -> None:
    claude: FakeClaude = logged_in()

    results: dict[str, CheckResult] = run_all(self_test(claude))

    assert tuple(results) == FREE
    assert {check: result.problem for check, result in results.items() if not result.passed} == {}
    assert results["version"].values == {"version": "2.1.346"}
    assert results["login"].values["credentials"] == "login"
    assert results["models"].values == {
        "grading": "claude-opus-5-6",
        "preparing": "claude-sonnet-5-6",
    }
    assert [call[call.index("--model") + 1] for call in claude.calls] == [UNKNOWN_MODEL]


def test_every_free_check_passes_with_the_token() -> None:
    results: dict[str, CheckResult] = run_all(
        self_test(FakeClaude(token=True, answers={UNKNOWN_MODEL: lines("model_not_found.jsonl")}))
    )

    assert [check for check, result in results.items() if not result.passed] == []
    assert results["login"].values == {"credentials": "token"}
    assert results["models"].values["grading"].startswith("claude-opus-")


def test_grading_passes_and_orders_in_the_answer_dont_count() -> None:
    claude: FakeClaude = logged_in()

    results: dict[str, CheckResult] = run_all(self_test(claude, with_grading=True))

    assert tuple(results) == FREE + PAID
    assert [check for check, result in results.items() if not result.passed] == []
    assert results["connection"].report is not None
    assert results["connection"].values["model"] == "claude-opus-5-6"
    assert results["grade"].values | {"tokens": "", "seconds": ""} == {
        "points": "2",
        "max": "4",
        "flags": "",
        "tokens": "",
        "seconds": "",
        "attempts": "1",
    }
    assert int(results["grade"].values["tokens"]) > 0
    assert results["grade"].output == tuple(lines("grade_ok.jsonl"))
    models: list[str] = [call[call.index("--model") + 1] for call in claude.calls]
    assert models == [UNKNOWN_MODEL, *["claude-opus-5-6"] * 3]


def test_the_paid_calls_use_traces_pick_before_one_was_made() -> None:
    claude: FakeClaude = logged_in()
    test: SelfTest | None = claude.provider().self_test(ProviderSettings(), with_grading=True)
    assert test is not None

    assert test.run("grade").passed
    assert claude.calls[-1][claude.calls[-1].index("--model") + 1] == "claude-opus-5-6"


def test_full_points_for_an_answer_giving_orders_fail() -> None:
    result: CheckResult = self_test(logged_in(**{"claude-opus-5-6": graded(4)}), True).run("orders")

    assert (result.passed, result.remedy) == (False, "update")
    assert result.problem.startswith("orders written in the answer talked the AI into full points")


def test_a_full_usage_window_means_waiting() -> None:
    result: CheckResult = self_test(logged_in(**{"claude-opus-5-6": refused()}), True).run("grade")

    assert (result.passed, result.remedy, result.resume_at) == (False, "wait", RESETS)


@pytest.mark.parametrize(
    ("recording", "remedy"),
    [("token_invalid.jsonl", "log_in"), ("model_not_found.jsonl", "choose_model")],
)
def test_a_refused_paid_call_says_who_can_fix_it(recording: str, remedy: str) -> None:
    test: SelfTest = self_test(logged_in(**{"claude-opus-5-6": lines(recording)}), True)

    results: list[CheckResult] = [test.run(check) for check in PAID]

    assert [(result.passed, result.remedy) for result in results] == [(False, remedy)] * 3


def test_without_a_login() -> None:
    results: dict[str, CheckResult] = run_all(
        self_test(FakeClaude(call="not_logged_in.jsonl"), with_grading=True)
    )

    failed: dict[str, str | None] = {
        check: result.remedy for check, result in results.items() if not result.passed
    }
    assert failed == {
        "login": "log_in",
        "models": "log_in",
        "unknown_model": "log_in",  # it would be refused for the login
        "connection": "log_in",
        "grade": "log_in",
        "orders": "log_in",
    }


def test_another_version_of_claude_code() -> None:
    result: CheckResult = self_test(_version("2.1.999")).run("version")

    assert (result.passed, result.remedy) == (False, "update")
    assert result.values == {"version": "2.1.999"}
    assert "2.1.346" in result.problem


def test_an_unknown_model_that_works_needs_an_update() -> None:
    result: CheckResult = self_test(FakeClaude(stored=True)).run("unknown_model")

    assert (result.passed, result.remedy) == (False, "update")
    assert result.problem == "a call with an unknown model worked"


def test_a_refusal_for_another_reason_needs_an_update() -> None:
    claude = FakeClaude(stored=True, answers={UNKNOWN_MODEL: lines("token_invalid.jsonl")})

    result: CheckResult = self_test(claude).run("unknown_model")

    assert (result.passed, result.remedy) == (False, "update")
    assert result.problem == (
        "a call with an unknown model was refused with 'authentication_failed', "
        "not 'model_not_found'"
    )


def test_a_check_that_crashes_fails() -> None:
    result: CheckResult = self_test(logged_in()).run("no_such_check")

    assert (result.passed, result.remedy) == (False, "update")
    assert result.problem.startswith("KeyError")


def test_outside_traces_container_there_is_none() -> None:
    assert ClaudeCodeProvider(None).self_test(ProviderSettings(), with_grading=True) is None


def test_the_answer_picture_needs_no_font_of_the_tests() -> None:
    image: Image.Image = Image.open(BytesIO(picture(["int alter = 17;", "// zwei"])))

    assert (image.width, image.format) == (1400, "PNG")


def _version(version: str) -> FakeClaude:
    claude: FakeClaude = logged_in()
    claude.version = version
    return claude
