import json
import os
import stat
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from trace_app.llm.backend import GraderError, GraderUnavailableError, ModelOption
from trace_app.llm.claude_cli import (
    TOKEN,
    ClaudeCli,
    ClaudeCliStatus,
    OnLine,
    Ran,
    end_running_claude,
    newest,
    read_models,
    run_claude,
)
from trace_app.llm.provider import ModelList

FIXTURES: Path = Path(__file__).parents[1] / "fixtures" / "claude_cli"


def fixture_lines(name: str) -> list[str]:
    return (FIXTURES / name).read_text(encoding="utf-8").splitlines(keepends=True)


def answering(answer: Callable[[Sequence[str]], str | None]) -> Callable[..., Ran]:
    """A runner whose `claude` prints `answer(args)`, or fails if that is None."""

    def run(
        args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        text: str | None = answer(args)
        if text is None:
            return Ran(lines=[], stderr="error", returncode=1)
        return Ran(lines=text.splitlines(keepends=True), stderr="", returncode=0)

    return run


def fake_claude(version: str | None, auth: dict[str, object] | None) -> ClaudeCli:
    """A ClaudeCli whose `claude` answers with the given version and `auth status`."""

    def answer(args: Sequence[str]) -> str | None:
        if list(args) == ["--version"]:
            return f"{version} (Claude Code)" if version is not None else None
        return json.dumps(obj=auth) if auth is not None else None

    return ClaudeCli(expected_version="2.1.346", run=answering(answer))


def test_logged_in() -> None:
    claude_cli: ClaudeCli = fake_claude(
        version="2.1.346",
        auth={
            "loggedIn": True,
            "authMethod": "claude.ai",
            "loginExpiresAt": "2027-01-15T03:07:09.041Z",
            "email": "teacher@example.com",
        },
    )

    status: ClaudeCliStatus = claude_cli.status()

    assert status.version == "2.1.346"
    assert status.logged_in
    assert status.auth_method == "claude.ai"
    assert status.login_expires_at is not None
    assert status.login_expires_at.year == 2027
    assert "teacher@example.com" not in status.model_dump_json()  # never passed on


def test_not_logged_in() -> None:
    status: ClaudeCliStatus = fake_claude(version="2.1.346", auth={"loggedIn": False}).status()

    assert not status.logged_in
    assert status.auth_method is None
    assert status.login_expires_at is None


def test_cli_missing() -> None:
    status: ClaudeCliStatus = fake_claude(version=None, auth=None).status()

    assert status.version is None
    assert not status.logged_in


def test_cli_that_does_not_start() -> None:
    def run(
        _args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        raise FileNotFoundError("claude")

    status: ClaudeCliStatus = ClaudeCli(expected_version="2.1.346", run=run).status()

    assert status.version is None


def test_unreadable_auth_output_counts_as_not_logged_in() -> None:
    def answer(args: Sequence[str]) -> str | None:
        return "2.1.346 (Claude Code)" if list(args) == ["--version"] else "Error: something"

    status: ClaudeCliStatus = ClaudeCli(expected_version="2.1.346", run=answering(answer)).status()

    assert status.version == "2.1.346"
    assert not status.logged_in


def test_status_is_cached() -> None:
    calls: list[list[str]] = []

    def answer(args: Sequence[str]) -> str | None:
        calls.append(list(args))
        return "2.1.346 (Claude Code)" if list(args) == ["--version"] else '{"loggedIn": true}'

    claude_cli = ClaudeCli(expected_version="2.1.346", run=answering(answer))
    claude_cli.status()
    claude_cli.status()

    assert len(calls) == 2  # --version and auth status, once each


# ---- A stored login and the token ----------------------------------------------------------


class Credentials:
    """A `claude` with a stored login or not, and with the token in its environment or not:
    `auth status` answers as Claude Code does (the token wins unless it's hidden)."""

    def __init__(self, stored: bool, token: bool) -> None:
        self.stored: bool = stored
        self.token: bool = token
        self.runs: list[tuple[list[str], frozenset[str]]] = []

    def __call__(
        self,
        args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        hide: frozenset[str] = frozenset(),
    ) -> Ran:
        self.runs.append((list(args), hide))
        if list(args) == ["--version"]:
            return Ran(lines=["2.1.346 (Claude Code)\n"], stderr="", returncode=0)
        if list(args) == ["auth", "status", "--json"]:
            answer: dict[str, object] = {"loggedIn": False, "authMethod": "none"}
            if self.token and TOKEN not in hide:
                answer = {"loggedIn": True, "authMethod": "oauth_token", "loginExpiresAt": None}
            elif self.stored:
                answer = {
                    "loggedIn": True,
                    "authMethod": "claude.ai",
                    "loginExpiresAt": "2027-01-15T03:07:08.222Z",
                }
            return Ran(lines=[json.dumps(answer)], stderr="", returncode=0)
        if list(args) == ["auth", "logout"]:
            self.stored = False
            return Ran(lines=["Successfully logged out.\n"], stderr="", returncode=0)
        return Ran(lines=[], stderr="", returncode=0)

    def cli(self) -> ClaudeCli:
        return ClaudeCli(
            expected_version="2.1.346",
            run=self,
            environ={TOKEN: "made-up"} if self.token else {},
        )

    def hidden_in_calls(self) -> list[frozenset[str]]:
        return [hide for args, hide in self.runs if args[:1] == ["-p"]]


def test_a_stored_login_wins_over_the_token() -> None:
    claude = Credentials(stored=True, token=True)
    claude_cli: ClaudeCli = claude.cli()

    status: ClaudeCliStatus = claude_cli.status()
    claude_cli.run(["-p"], "", 10, lambda _line: False)

    assert (status.credentials, status.auth_method) == ("login", "claude.ai")
    assert status.login_expires_at is not None
    assert claude.hidden_in_calls() == [frozenset({TOKEN})]  # Claude Code would prefer it


def test_without_a_stored_login_the_token_is_used() -> None:
    claude = Credentials(stored=False, token=True)
    claude_cli: ClaudeCli = claude.cli()

    status: ClaudeCliStatus = claude_cli.status()
    claude_cli.run(["-p"], "", 10, lambda _line: False)

    assert (status.credentials, status.auth_method) == ("token", "oauth_token")
    assert status.login_expires_at is None
    assert claude.hidden_in_calls() == [frozenset()]


def test_neither_a_login_nor_a_token() -> None:
    claude = Credentials(stored=False, token=False)

    status: ClaudeCliStatus = claude.cli().status()

    assert (status.credentials, status.logged_in) == ("none", False)
    assert sum(args[:2] == ["auth", "status"] for args, _hide in claude.runs) == 1


def test_logging_out_goes_back_to_the_token() -> None:
    claude = Credentials(stored=True, token=True)
    claude_cli: ClaudeCli = claude.cli()
    assert claude_cli.status().credentials == "login"

    claude_cli.logout()

    assert (["auth", "logout"], frozenset({TOKEN})) in claude.runs
    assert claude_cli.status().credentials == "token"  # asked again, not remembered


def test_a_refused_logout() -> None:
    def run(
        args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        return Ran(lines=[], stderr="Error: something", returncode=1)

    with pytest.raises(GraderError, match="didn't log out: Error: something"):
        ClaudeCli(expected_version="2.1.346", run=run).logout()


# ---- The models Claude Code offers ------------------------------------------------------------


def test_models_as_claude_code_lists_them() -> None:
    listing: ModelList | None = read_models(fixture_lines("models.jsonl"))

    assert listing is not None
    assert listing.source == "account"
    ids: list[str] = [option.id for option in listing.models]
    assert len(ids) == len(set(ids))  # "opus" and its model are one option; "default" left out
    assert ids[:6] == [
        "claude-opus-5-5",
        "claude-opus-5-6",
        "claude-sonnet-5-5",
        "claude-sonnet-5-6",
        "claude-fable-5-2",
        "claude-haiku-5-5",
    ]
    opus: ModelOption = listing.models[1]
    assert (opus.label, opus.older) == ("Opus 5.6", False)
    assert opus.efforts == ("low", "medium", "high", "xhigh", "max")
    haiku_4_5: ModelOption = next(o for o in listing.models if o.label == "Haiku 4.5")
    assert (haiku_4_5.efforts, haiku_4_5.older) == ((), True)
    # Of the account only whether it has a plan is kept.
    assert "teacher@example.com" not in repr(listing)
    assert "Example School" not in repr(listing)


def test_without_a_login_only_the_short_names_are_listed() -> None:
    listing: ModelList | None = read_models(fixture_lines("models_not_logged_in.jsonl"))

    assert listing is not None
    assert listing.source == "none"
    assert not listing.signed_in
    assert [option.id for option in listing.models] == [
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-fable-5-2",
        "claude-haiku-5-5",
    ]


def test_a_list_with_full_model_ids_is_the_accounts() -> None:
    # e.g. with the token from `claude setup-token`, if Claude Code reports no plan for it
    answer = json.loads(fixture_lines("models.jsonl")[0])
    answer["response"]["response"]["account"] = {"apiProvider": "firstParty"}

    listing: ModelList | None = read_models([json.dumps(answer)])

    assert listing is not None
    assert listing.source == "account"


def test_a_token_sees_only_claude_codes_built_in_list() -> None:
    # As in TRACE's container with the token from `claude setup-token` (27.12.2026): the
    # account part names only where the token comes from, the list only the short names.
    answer = json.loads(fixture_lines("models_not_logged_in.jsonl")[0])
    answer["response"]["response"]["account"] = {
        "apiProvider": "firstParty",
        "tokenSource": "CLAUDE_CODE_OAUTH_TOKEN",
    }

    listing: ModelList | None = read_models([json.dumps(answer)])

    assert listing is not None
    assert listing.source == "built_in"
    assert listing.signed_in
    assert newest(listing.models, "opus") is not None


def test_no_model_list_in_other_output() -> None:
    assert read_models(fixture_lines("grade_ok.jsonl")) is None
    assert read_models(["not json\n"]) is None


def test_newest_of_a_family() -> None:
    listing: ModelList | None = read_models(fixture_lines("models.jsonl"))
    assert listing is not None

    def newest_id(family: str) -> str | None:
        found: ModelOption | None = newest(listing.models, family)
        return found.id if found is not None else None

    assert newest_id("opus") == "claude-opus-5-6"
    assert newest_id("sonnet") == "claude-sonnet-5-6"
    assert newest_id("haiku") == "claude-haiku-5-5"  # not claude-haiku-4-5-20251001
    assert newest_id("mythos") is None


def test_models_asks_claude_code_without_calling_a_model() -> None:
    asked: list[tuple[list[str], str]] = []

    def run(
        args: Sequence[str],
        stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        if "-p" not in args:
            return Ran(lines=[], stderr="", returncode=1)  # its status, asked first
        asked.append((list(args), stdin))
        return Ran(lines=fixture_lines("models.jsonl"), stderr="", returncode=0)

    claude_cli = ClaudeCli(expected_version="2.1.346", run=run)
    claude_cli.models()
    claude_cli.models()

    assert len(asked) == 1  # remembered
    args, stdin = asked[0]
    assert "--safe-mode" in args
    assert "--model" not in args
    assert json.loads(stdin)["request"] == {"subtype": "initialize"}


def test_a_list_without_login_is_not_remembered() -> None:
    asked: list[int] = []

    def run(
        args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        if "-p" not in args:
            return Ran(lines=[], stderr="", returncode=1)  # its status, asked first
        asked.append(1)
        return Ran(lines=fixture_lines("models_not_logged_in.jsonl"), stderr="", returncode=0)

    claude_cli = ClaudeCli(expected_version="2.1.346", run=run)
    claude_cli.models()
    claude_cli.models()

    assert len(asked) == 2  # after logging in, the next ask lists the account's models


@pytest.mark.parametrize("failure", ["no list", "does not start"])
def test_models_when_claude_code_does_not_answer(failure: str) -> None:
    def run(
        _args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        if failure == "does not start":
            raise FileNotFoundError("claude")
        return Ran(lines=[], stderr="Error: unknown option", returncode=1)

    with pytest.raises(GraderUnavailableError):
        ClaudeCli(expected_version="2.1.346", run=run).models()


# ---- Running `claude` ------------------------------------------------------------------------


@pytest.fixture
def fake_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Puts a `claude` that runs the given shell script first on the PATH."""
    folder: Path = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")

    def install(script: str) -> None:
        program: Path = folder / "claude"
        program.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
        program.chmod(program.stat().st_mode | stat.S_IXUSR)

    return install


def everything(_line: str) -> bool:
    return False


def test_stopping_trace_ends_running_calls(fake_cli: Callable[[str], None]) -> None:
    fake_cli("echo started; sleep 30")
    ending: list[threading.Thread] = []

    def on_line(_line: str) -> bool:
        ending.append(threading.Thread(target=end_running_claude))
        ending[0].start()
        return False

    begin: float = time.monotonic()
    ran: Ran = run_claude(["-p"], "", 30, on_line)
    ending[0].join()
    assert time.monotonic() - begin < 10
    assert ran.returncode != 0
    assert (ran.timed_out, ran.stopped) == (False, False)
    end_running_claude()  # none left


def test_run_passes_the_input_in_an_empty_folder_without_api_keys(
    fake_cli: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "api-key-for-the-test")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "test")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "subscription-token-for-the-test")
    fake_cli(
        'echo "args=$*"\n'
        'echo "files=$(ls -A | wc -l | tr -d " ")"\n'
        'echo "api_key=${ANTHROPIC_API_KEY:-none} auth_token=${ANTHROPIC_AUTH_TOKEN:-none}"\n'
        'echo "oauth=${CLAUDE_CODE_OAUTH_TOKEN:-none}"\n'
        "cat"
    )

    ran: Ran = run_claude(["-p", "--model", "opus"], "line one\nline two\n", 10, everything)

    assert ran.returncode == 0
    assert (ran.timed_out, ran.stopped) == (False, False)
    assert ran.lines == [
        "args=-p --model opus\n",
        "files=0\n",
        "api_key=none auth_token=none\n",  # never billed to an API key
        "oauth=subscription-token-for-the-test\n",  # the subscription's token stays
        "line one\n",
        "line two\n",
    ]


def test_run_stops_when_the_caller_says_so(fake_cli: Callable[[str], None]) -> None:
    fake_cli('echo "refused"\nsleep 30\necho "never read"')
    started: float = time.monotonic()

    ran: Ran = run_claude([], "", 60, lambda line: line == "refused\n")

    assert time.monotonic() - started < 10
    assert ran.stopped
    assert ran.lines == ["refused\n"]


def test_run_ends_after_the_timeout(fake_cli: Callable[[str], None]) -> None:
    fake_cli('echo "started"\nsleep 30')
    started: float = time.monotonic()

    ran: Ran = run_claude([], "", 0.5, everything)

    assert time.monotonic() - started < 10
    assert ran.timed_out
    assert ran.lines == ["started\n"]


def test_run_takes_a_large_input_while_it_prints(fake_cli: Callable[[str], None]) -> None:
    # A message with pictures is large; the CLI prints while it reads, so neither may block.
    fake_cli('i=0; while [ $i -lt 2000 ]; do echo "event $i"; i=$((i+1)); done\nwc -c')

    ran: Ran = run_claude([], "x" * 2_000_000, 30, everything)

    assert not ran.timed_out
    assert len(ran.lines) == 2001
    assert ran.lines[-1].strip() == "2000000"


def test_run_ends_what_claude_left_running(fake_cli: Callable[[str], None], tmp_path: Path) -> None:
    child: Path = tmp_path / "child.pid"
    fake_cli(f'sleep 30 >/dev/null 2>&1 <&- &\necho $! > "{child}"\necho "done"')

    ran: Ran = run_claude([], "", 10, everything)

    assert ran.lines == ["done\n"]
    pid: int = int(child.read_text())
    for _ in range(50):  # the signal arrives within moments
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("the child of `claude` is still running")


def test_run_keeps_the_error_output(fake_cli: Callable[[str], None]) -> None:
    fake_cli('echo "Error: unknown option" >&2\nexit 2')

    ran: Ran = run_claude([], "", 10, everything)

    assert (ran.returncode, ran.stderr) == (2, "Error: unknown option\n")


def test_run_without_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(FileNotFoundError):
        run_claude([], "", 10, everything)
