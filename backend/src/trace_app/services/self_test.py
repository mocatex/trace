"""The self-test from Settings > AI (M8 step 4b): the provider's checks one after another, in a
thread of their own, so Settings can show each as it finishes. One at a time in TRACE.

Its progress is kept in memory (gone after a restart); its outcome is also stored in
`setting` as "ai.<provider>.self_test", so Settings can say when the last one ran and whether
it passed.
"""

import contextlib
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app import __version__
from trace_app.db.models.setting import Setting
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.llm.backend import GraderUnavailableError
from trace_app.llm.provider import (
    CheckResult,
    Connection,
    Provider,
    ProviderId,
    ProviderSettings,
    SelfTest,
)
from trace_app.services import ai
from trace_app.services.errors import ConflictError

logger: logging.Logger = logging.getLogger(name=__name__)


@dataclass(frozen=True)
class CheckProgress:
    id: str
    result: CheckResult | None = None
    """None while it waits or runs."""
    running: bool = False


@dataclass(frozen=True)
class SelfTestRun:
    provider: ProviderId
    with_grading: bool
    started_at: datetime
    checks: tuple[CheckProgress, ...]
    version: str | None = None
    """The provider's software (Claude Code's version), for the report."""
    expected_version: str | None = None
    credentials: str = ""
    model: str | None = None
    """The grading model the paid calls use."""
    finished_at: datetime | None = None

    @property
    def passed(self) -> bool | None:
        """None while it runs."""
        if self.finished_at is None:
            return None
        return all(check.result is not None and check.result.passed for check in self.checks)

    @property
    def needs_update(self) -> bool:
        """Something failed that the teacher can't fix: TRACE needs an update."""
        return any(
            check.result is not None and check.result.remedy == "update" for check in self.checks
        )

    def report(self) -> str:
        """For an issue on GitHub: versions and each check's outcome, in Markdown. No names, no
        account details, no student data: only what TRACE and Claude Code said."""
        lines: list[str] = [
            f"**Self-test {'passed' if self.passed is True else 'failed'}**",
            "",
            f"- TRACE {__version__}, {self.provider} {self.version or '-'} "
            f"(TRACE expects {self.expected_version or '-'})",
            f"- Logged in with: {self.credentials or '-'}",
            f"- With grading: {'yes, ' + (self.model or '-') if self.with_grading else 'no'}",
            f"- Run at {self.started_at:%Y-%m-%d %H:%M} UTC",
            "",
            "| Check | Result |",
            "| --- | --- |",
        ]
        for check in self.checks:
            result: CheckResult | None = check.result
            outcome: str = "not run"
            if result is not None:
                outcome = (
                    "passed" if result.passed else f"failed ({result.remedy}): {result.problem}"
                )
            lines.append(f"| {check.id} | {_cell(outcome)} |")
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class SelfTestSummary:
    """The last self-test's outcome, as stored."""

    at: datetime
    passed: bool
    with_grading: bool
    version: str | None


class SelfTests:
    """At most one self-test at a time; keeps the last one's progress."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(tz=UTC)) -> None:
        self._now: Callable[[], datetime] = now
        self._lock = threading.Lock()
        self._run: SelfTestRun | None = None
        self._thread: threading.Thread | None = None

    def current(self, provider_id: ProviderId) -> SelfTestRun | None:
        with self._lock:
            return (
                self._run if self._run is not None and self._run.provider == provider_id else None
            )

    def start(
        self, sessions: sessionmaker[Session], provider: Provider, with_grading: bool
    ) -> SelfTestRun:
        """ConflictError `self_test_running` while one runs, `no_self_test` for a provider
        without one. With grading, the models are picked first if they weren't yet."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise ConflictError(code="self_test_running", message="A self-test is running")
        with sessions() as session:
            settings: ProviderSettings = ai.get_settings(session, provider.id)
        if with_grading:
            with contextlib.suppress(GraderUnavailableError):  # the checks say why
                settings = ai.settings_for_use(sessions, provider)
        test: SelfTest | None = provider.self_test(settings, with_grading)
        if test is None:
            raise ConflictError(code="no_self_test", message="This provider has no self-test")
        connection: Connection = provider.connection(settings)
        run = SelfTestRun(
            provider=provider.id,
            with_grading=with_grading,
            started_at=self._now(),
            checks=tuple(CheckProgress(id=check) for check in test.checks),
            version=connection.version,
            expected_version=connection.expected_version,
            credentials=connection.credentials,
            model=settings.grading.model if with_grading and settings.grading else None,
        )
        thread = threading.Thread(
            target=self._work, args=(sessions, test), name="self-test", daemon=True
        )
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise ConflictError(code="self_test_running", message="A self-test is running")
            self._run = run
            self._thread = thread
        thread.start()
        return run

    def join(self, timeout: float | None = None) -> None:
        """Waits for the running self-test (tests)."""
        thread: threading.Thread | None = self._thread
        if thread is not None:
            thread.join(timeout=timeout)

    def _work(self, sessions: sessionmaker[Session], test: SelfTest) -> None:
        for index, check in enumerate(test.checks):
            self._set(index, CheckProgress(id=check, running=True))
            result: CheckResult = test.run(check)
            if result.report is not None:
                try:
                    ai.store_report(sessions, self._provider(), result.report)
                except Exception:  # only shown in Settings: never fail the test over it
                    logger.exception("Couldn't store what the self-test's call reported")
            self._set(index, CheckProgress(id=check, result=result))
        with self._lock:
            assert self._run is not None
            self._run = replace(self._run, finished_at=self._now())
            run: SelfTestRun = self._run
        logger.info("Self-test %s", "passed" if run.passed is True else "failed")
        try:
            _store_summary(sessions, run)
        except Exception:
            logger.exception("Couldn't store the self-test's outcome")

    def _set(self, index: int, progress: CheckProgress) -> None:
        with self._lock:
            assert self._run is not None
            checks: list[CheckProgress] = list(self._run.checks)
            checks[index] = progress
            self._run = replace(self._run, checks=tuple(checks))

    def _provider(self) -> ProviderId:
        with self._lock:
            assert self._run is not None
            return self._run.provider


def _key(provider_id: ProviderId) -> str:
    return f"ai.{provider_id}.self_test"


def get_summary(session: Session, provider_id: ProviderId) -> SelfTestSummary | None:
    """None before the first self-test."""
    row: Setting | None = session.scalars(
        statement=select(Setting).where(Setting.key == _key(provider_id))
    ).one_or_none()
    if row is None:
        return None
    value: JSONObject = row.value
    at: JSONValue = value.get("at")
    version: JSONValue = value.get("version")
    if not isinstance(at, str):
        return None
    return SelfTestSummary(
        at=datetime.fromisoformat(at),
        passed=value.get("passed") is True,
        with_grading=value.get("with_grading") is True,
        version=version if isinstance(version, str) else None,
    )


def _store_summary(sessions: sessionmaker[Session], run: SelfTestRun) -> None:
    value: JSONObject = {
        "at": (run.finished_at or run.started_at).isoformat(),
        "passed": run.passed is True,
        "with_grading": run.with_grading,
        "version": run.version,
    }
    with sessions() as session:
        row: Setting | None = session.scalars(
            statement=select(Setting).where(Setting.key == _key(run.provider))
        ).one_or_none()
        if row is None:
            session.add(instance=Setting(key=_key(run.provider), value=value))
        else:
            row.value = value
        session.commit()


def _cell(text: str) -> str:
    """One table cell: no line breaks, no column bars."""
    return " ".join(text.split()).replace("|", "/")[:400]
