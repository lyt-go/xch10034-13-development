"""后端测试公共引导：保证从任意目录调用 pytest 都能导入 app 包，
并为测试会话指定独立的 SQLite（可用 WORKBENCH_DB 覆盖）。"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile

BACKEND_DIR = pathlib.Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "WORKBENCH_DB",
    str(pathlib.Path(tempfile.gettempdir()) / "wb_pytest_reporting.sqlite3"),
)
