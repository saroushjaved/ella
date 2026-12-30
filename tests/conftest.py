import os

import pytest

from ella import catalog

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("ELLA_HOME", str(tmp_path / "profile"))
    db = catalog.connect()
    catalog.initialize(db)
    yield db
    db.close()


@pytest.fixture
def vault(tmp_path):
    folder = tmp_path / "研究 & Notes"
    folder.mkdir()
    (folder / ".obsidian").mkdir()
    (folder / ".obsidian" / "settings.md").write_text("unshareable")
    (folder / "résumé.md").write_text(
        "---\naliases: [résumé, labbook]\ntags:\n  - circuits\n---\n# March\nSwitching capacitor #power\n",
        encoding="utf-8",
    )
    (folder / "Links.md").write_text(
        "See [[résumé#March|spec]] and ![[Drawing.png]]", encoding="utf-8"
    )
    return folder
