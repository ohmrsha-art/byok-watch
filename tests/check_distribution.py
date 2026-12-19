"""Confirm the published artifacts only contain SDK code and packaging metadata."""

import tarfile
from pathlib import Path
from zipfile import ZipFile

FILES = {"__init__.py", "watch.py", "diagnose.py", "py.typed"}
ROOT = Path(__file__).resolve().parents[1]


def check():
    dist = ROOT / "dist"
    (wheel,) = dist.glob("*.whl")
    (archive,) = dist.glob("*.tar.gz")
    with ZipFile(wheel) as package:
        modules = {
            name
            for name in package.namelist()
            if not name.endswith("/") and ".dist-info/" not in name
        }
        assert modules == {f"byok_watch/{name}" for name in FILES}, modules
        for name in modules:
            assert package.read(name) == (ROOT / "src" / name).read_bytes()
        assert any(n.endswith("/licenses/LICENSE") for n in package.namelist())
    with tarfile.open(archive) as tar:
        files = {m.name.split("/", 1)[1] for m in tar if m.isfile()}
        expected = {"LICENSE", "pyproject.toml", "README.md", "PKG-INFO"}
        expected.update(f"src/byok_watch/{name}" for name in FILES)
        assert files == expected, files
    print("Verified the package contents of", wheel.name, "and", archive.name)


if __name__ == "__main__":
    check()
