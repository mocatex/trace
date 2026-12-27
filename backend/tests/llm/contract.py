"""Shared by the contract test and its fixtures (one module, so both see the same notes)."""

from collections.abc import Sequence

from trace_app.llm.claude_cli import OnLine, Ran, run_claude

NOTES: list[str] = []
"""What the run found (version, login, model, tokens, the grades): shown at its end."""


class Capture:
    """Runs `claude` the way TRACE does (`run_claude`) and keeps what each run printed."""

    def __init__(self) -> None:
        self.runs: list[Ran] = []

    def __call__(
        self,
        args: Sequence[str],
        stdin: str,
        timeout: float,
        on_line: OnLine,
        hide: frozenset[str] = frozenset(),
    ) -> Ran:
        ran: Ran = run_claude(args, stdin, timeout, on_line, hide)
        self.runs.append(ran)
        return ran

    @property
    def last(self) -> Ran:
        return self.runs[-1]
