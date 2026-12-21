"""Rebuilds data-dev/ with made-up test data, for trying TRACE during development.

Run it with: uv run python -m trace_app.dev_data   (in backend/)

It only ever touches data-dev/ at the project root, never real data, and refuses while a
TRACE (native or compose.dev.yaml) is using data-dev/. Every milestone adds its part of the
test data to `add_test_data()`.
"""

import shutil
import sys

from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import Session

from trace_app.config import DEV_DATA_DIR
from trace_app.db.engine import create_db_engine, create_session_factory
from trace_app.db.migrate import upgrade_database
from trace_app.services import classes, students
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirInUseError, DataDirLock


def rebuild(data_dir: DataDir) -> str | None:
    """Delete everything in `data_dir` and fill it with fresh test data.

    Raises DataDirInUseError (and deletes nothing) if a TRACE is using it.
    Returns the database revision.
    """
    data_dir.root.mkdir(parents=True, exist_ok=True)
    lock = DataDirLock(path=data_dir.lock_file)
    lock.acquire()
    try:
        for child in data_dir.root.iterdir():
            if child == data_dir.lock_file:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        engine: Engine = create_db_engine(path=data_dir.database)
        try:
            revision: str | None = upgrade_database(engine=engine, data_dir=data_dir)
            with create_session_factory(engine=engine)() as session:
                add_test_data(session)
                session.commit()
        finally:
            engine.dispose()
    finally:
        lock.release()
    return revision


def add_test_data(session: Session) -> None:
    """Made-up test data, created through the services just like real data.

    Grows with each milestone. Now: three classes (one empty), students with umlauts and
    accents, one student who left, one class with student numbers.
    """
    inf23a = classes.create_class(session, name="INF23a")
    students.import_students(session, inf23a.id, text=INF23A, dry_run=False)
    left = next(s for s in classes.get_class(session, inf23a.id).students if s.last_name == "Frei")
    students.set_left(session, left.id, left=True)

    inf23b = classes.create_class(session, name="INF23b")
    students.import_students(session, inf23b.id, text=INF23B, dry_run=False)

    classes.create_class(session, name="INF24a")  # an empty class


INF23A = """\
Müller, Anna
Keller, Ben
Schneider, Lea
Huber, Noah
Meier, Mia
Weber, Luca
Brunner, Sara
Frei, Elias
Baumann, Lina
Fischer, Jonas
Ärni, Zoë
Gerber, Nina
"""

INF23B = """\
Steiner\tTim\t1001
Graf\tLaura\t1002
Zürcher\tJan\t1003
Bühler\tEmma\t1004
Wyss\tNico\t1005
Kunz\tAlina\t1006
Roth\tDavid\t1007
Moser\tJulia\t1008
"""
"""Columns as copied from Excel: last name, first name, student number."""


def main() -> None:
    try:
        revision: str | None = rebuild(data_dir=DataDir(root=DEV_DATA_DIR))
    except DataDirInUseError:
        sys.exit("data-dev/ is in use: stop the dev backend (native or compose.dev.yaml) first.")
    print(f"Rebuilt {DEV_DATA_DIR} with fresh test data (database revision {revision}).")


if __name__ == "__main__":
    main()
