import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    home = tmp_path / "Dữ liệu thử có dấu"
    monkeypatch.setenv("AIVSP_HOME", str(home))
    from app.paths import data_home
    from app.storage import DB
    h = data_home()
    db = DB(h / "db" / "studio.sqlite3")
    yield db, h
    db.close()
