"""Run a column a model wrote (E or E2) for one day of case 4.

    python3 bench/case4/run_written.py E <day folder> --state <state folder>

The system was written to be started as `python3 system/run.py <day folder> --state <state
folder>` from a folder that holds `system/` and, on the import path, byte copies of case 3's
`reading.py`, `check.py` and `call_model.py` and this case's `model.py`. This lays that folder
out and becomes that command. The folder is made once per content of the column and the four
files (its name carries their hash) under the system's temporary folder, so a killed run leaves
nothing behind that the next one does not use.

Nothing else is on the import path: not this repository, not the judge, not the stages' reading.
"""
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GIVEN = (HERE.parent / "case3" / "reading.py", HERE.parent / "case3" / "check.py",
         HERE.parent / "case3" / "call_model.py", HERE / "model.py")
SKIP = ("BUILD.json", "BRIEF.md")


def files_of(column: Path) -> list:
    return [path for path in sorted(column.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts and path.name not in SKIP]


def laid_out(column: Path) -> Path:
    """The folder the system is started from, made if it is not there yet."""
    digest = hashlib.sha256()
    for path in [*files_of(column), *GIVEN]:
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    home = Path(tempfile.gettempdir()) / f"case4-{column.name}-{digest.hexdigest()[:16]}"
    if home.exists():                                # left by an earlier call: held to the bytes it should have
        expected = {str(Path("system") / path.relative_to(column)): path.read_bytes() for path in files_of(column)}
        expected.update({path.name: path.read_bytes() for path in GIVEN})
        found = {str(path.relative_to(home)): path.read_bytes() for path in sorted(home.rglob("*"))
                 if path.is_file() and "__pycache__" not in path.parts}
        if found != expected:
            sys.exit(f"{home.name} in the temporary folder does not hold the column's files as they are: remove it")
    else:
        fresh = Path(tempfile.mkdtemp(prefix=f"case4-{column.name}-"))
        for path in files_of(column):
            target = fresh / "system" / path.relative_to(column)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        for path in GIVEN:
            shutil.copyfile(path, fresh / path.name)
        try:
            fresh.rename(home)
        except OSError:                              # another run laid it out at the same moment
            shutil.rmtree(fresh, ignore_errors=True)
    return home


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ("E", "E2"):
        sys.exit("usage: run_written.py E|E2 <day folder> --state <state folder>")
    column = HERE / "columns" / argv[0]
    if not (column / "run.py").is_file():
        sys.exit(f"column {argv[0]} was not written: there is no columns/{argv[0]}/run.py")
    home = laid_out(column)
    rest = [str(Path(word).resolve()) if not word.startswith("-") else word for word in argv[1:]]
    env = {**os.environ, "PYTHONPATH": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    os.chdir(home)
    os.execve(sys.executable, [sys.executable, "system/run.py", *rest], env)


if __name__ == "__main__":
    main()
