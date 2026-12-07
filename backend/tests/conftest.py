"""pytest 夹具：所有测试使用独立临时 SQLite，且在导入 app 之前指定 WORKBENCH_DB。"""
from __future__ import annotations

import os
import pathlib
import tempfile

_DB_PATH = pathlib.Path(tempfile.gettempdir()) / "wb_pytest_reporting.sqlite3"
if _DB_PATH.exists():
    _DB_PATH.unlink()
os.environ["WORKBENCH_DB"] = str(_DB_PATH)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
