"""New versions of TRACE (build plan M15): asks GitHub once a day which releases there are, and
hands an update over to the teacher's computer.

TRACE can't replace itself from inside its container. "Update now" writes the wanted version
into the data folder (`DataDir.wanted_version`); then the page opens a trace://update link, and
launcher/update on the computer downloads that version and starts it. The link itself names no
version, so another web page can't use it to install one.

Only releases have an address to ask (TRACE_UPDATES_URL, set in release/compose.yaml). The
request says nothing about the teacher or their exams.
"""

import logging
import threading
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app import __version__
from trace_app.db.models.setting import Setting
from trace_app.domain.jobs import JobStatus
from trace_app.domain.json import JSONObject
from trace_app.domain.releases import Notes, Version, read_changelog
from trace_app.services.errors import ConflictError
from trace_app.services.jobs import list_jobs
from trace_app.storage.data_dir import DataDir

logger: logging.Logger = logging.getLogger(name=__name__)

CHOICE_KEY: Final[str] = "updates"
FOUND_KEY: Final[str] = "updates.found"
RUNNING_KEY: Final[str] = "updates.running"
CHECK_EVERY: Final[timedelta] = timedelta(days=1)
TIMEOUT_SECONDS: Final[float] = 10
_LOOK_EVERY_SECONDS: Final[float] = 3600
_MAX_BYTES: Final[int] = 5_000_000

BUSY: Final[frozenset[JobStatus]] = frozenset(
    {JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.PAUSING, JobStatus.CANCELLING}
)
"""An update waits for these. Paused and scheduled jobs go on after the restart."""


class Release(BaseModel):
    version: str
    notes: str


class Found(BaseModel):
    """What the last check found: every release newer than the TRACE that asked."""

    checked_at: datetime
    failed: bool = False
    """GitHub couldn't be reached; `releases` are from the check before."""
    releases: list[Release] = []


class Choice(BaseModel):
    enabled: bool = True


class Running(BaseModel):
    """The version that runs with this data, and the one that ran before it."""

    version: str
    before: str | None = None


class _GitHubRelease(BaseModel):
    """The part of GitHub's answer TRACE reads."""

    tag_name: str
    body: str | None = None
    draft: bool = False
    prerelease: bool = False


_ANSWER: Final[TypeAdapter[list[_GitHubRelease]]] = TypeAdapter(list[_GitHubRelease])


def current() -> Version:
    version: Version | None = Version.parse(__version__)
    assert version is not None  # checked when a release is made
    return version


# ---- What's known ------------------------------------------------------------------------


def is_enabled(session: Session) -> bool:
    row: Setting | None = _row(session, CHOICE_KEY)
    return row is None or _choice(row).enabled


def set_enabled(session: Session, enabled: bool) -> None:
    _store(session, CHOICE_KEY, {"enabled": enabled})
    session.commit()


def last_check(session: Session) -> Found | None:
    row: Setting | None = _row(session, FOUND_KEY)
    if row is None:
        return None
    try:
        return Found.model_validate(row.value)
    except ValidationError:
        return None  # unreadable: as if nothing had been checked yet


def newer_versions(session: Session) -> list[Notes]:
    """The versions after this one, the newest first, each with what's new in it."""
    found: Found | None = last_check(session)
    return _newer(found.releases if found is not None else [], than=current())


def remember_version(session: Session) -> None:
    """At every start, so `news` knows what this TRACE was updated from."""
    row: Setting | None = _row(session, RUNNING_KEY)
    before: str | None = _running(row).version if row is not None else None
    if before != __version__:
        running = Running(version=__version__, before=before)
        _store(session, RUNNING_KEY, running.model_dump(mode="json"))
        session.commit()


def news(session: Session, changelog: Path) -> list[Notes]:
    """What's new since the version that ran before this one, the newest first. Only this
    version's if there was none, or a newer one."""
    try:
        text: str = changelog.read_text(encoding="utf-8")
    except OSError:
        return []
    known: list[Notes] = [n for n in read_changelog(text) if n.version <= current().released_as]
    row: Setting | None = _row(session, RUNNING_KEY)
    before: str | None = _running(row).before if row is not None else None
    since: Version | None = Version.parse(before) if before is not None else None
    return [n for n in known if since is not None and n.version > since] or known[:1]


# ---- Asking GitHub -----------------------------------------------------------------------


def check(sessions: sessionmaker[Session], url: str) -> None:
    """Asks now and stores the answer. No transaction is open while it waits."""
    releases: list[Release] | None = None
    try:
        releases = _fetch(url)
    except (OSError, ValidationError) as error:
        logger.warning("Couldn't ask for new versions of TRACE: %s", error)
    with sessions() as session:
        before: Found | None = last_check(session)
        found = Found(
            checked_at=datetime.now(tz=UTC),
            failed=releases is None,
            releases=releases
            if releases is not None
            else (before.releases if before is not None else []),
        )
        _store(session, FOUND_KEY, found.model_dump(mode="json"))
        session.commit()


def _fetch(url: str) -> list[Release]:
    request = urllib.request.Request(
        url, headers={"Accept": "application/vnd.github+json", "User-Agent": "TRACE"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        answer: list[_GitHubRelease] = _ANSWER.validate_json(response.read(_MAX_BYTES))
    running: Version = current()
    releases: list[Release] = [
        Release(version=release.tag_name.removeprefix("v"), notes=release.body or "")
        for release in answer
        # Test versions are only for those who run one already.
        if not release.draft and (not running.final or not release.prerelease)
    ]
    return [Release(version=str(n.version), notes=n.text) for n in _newer(releases, than=running)]


def _newer(releases: Sequence[Release], than: Version) -> list[Notes]:
    known: list[tuple[Version | None, Release]] = [(Version.parse(r.version), r) for r in releases]
    notes: list[Notes] = [
        Notes(version=version, text=release.notes)
        for version, release in known
        if version is not None and version > than
    ]
    return sorted(notes, key=lambda found: found.version, reverse=True)


class UpdateChecker:
    """Asks once a day while TRACE runs, unless that's switched off in Settings; never without
    an address."""

    def __init__(self, sessions: sessionmaker[Session], url: str | None) -> None:
        self._sessions: sessionmaker[Session] = sessions
        self._url: str | None = url
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._url is None:
            return
        self._thread = threading.Thread(
            target=self._run, args=(self._url,), name="update-checker", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=TIMEOUT_SECONDS + 1)

    def _run(self, url: str) -> None:
        while not self._stop.is_set():
            try:
                self.check_if_due(url, now=datetime.now(tz=UTC))
            except Exception:
                logger.exception("The check for new versions failed")  # never TRACE's problem
            self._stop.wait(timeout=_LOOK_EVERY_SECONDS)

    def check_if_due(self, url: str, now: datetime) -> None:
        """After a failed check it's due again at the next look, an hour later."""
        with self._sessions() as session:
            found: Found | None = last_check(session)
            due: bool = found is None or found.failed or now - found.checked_at >= CHECK_EVERY
            if not due or not is_enabled(session):
                return
        check(self._sessions, url)


# ---- Updating ----------------------------------------------------------------------------


def request_update(session: Session, data_dir: DataDir) -> None:
    """Asks for the newest version. ConflictError if there is none, or while jobs run."""
    newer: list[Notes] = newer_versions(session)
    if not newer:
        raise ConflictError(code="no_update", message="This is the newest version of TRACE")
    if any(JobStatus(job.status) in BUSY for job in list_jobs(session, active=True)):
        raise ConflictError(
            code="trace_busy", message="TRACE is working on an exam: wait for it or pause it"
        )
    data_dir.internal.mkdir(parents=True, exist_ok=True)
    data_dir.wanted_version.write_text(f"{newer[0].version}\n", encoding="ascii")


def forget_request(data_dir: DataDir) -> None:
    """At every start: an update has been done, or it wasn't followed up."""
    data_dir.wanted_version.unlink(missing_ok=True)


# ---- Settings ----------------------------------------------------------------------------


def _choice(row: Setting) -> Choice:
    try:
        return Choice.model_validate(row.value)
    except ValidationError:
        return Choice()


def _running(row: Setting) -> Running:
    try:
        return Running.model_validate(row.value)
    except ValidationError:
        return Running(version=__version__)


def _row(session: Session, key: str) -> Setting | None:
    return session.scalar(select(Setting).where(Setting.key == key))


def _store(session: Session, key: str, value: JSONObject) -> None:
    row: Setting | None = _row(session, key)
    if row is None:
        session.add(Setting(key=key, value=value))
    else:
        row.value = value
