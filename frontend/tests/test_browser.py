"""Browser + the existing six-process HTTP fixture, using disposable SQLite files.

Run from repo root: .venv/Scripts/python -m pytest frontend/tests/test_browser.py -q
Build frontend/dist first. Does not touch Compose databases or real accounts.
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
spec = importlib.util.spec_from_file_location("storefront_http_fixture", ROOT / "backend/services/order/tests/test_interservice.py")
stack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stack)
live_services = stack.live_services


def test_browser_against_actual_services(live_services):
    http, urls, paths = live_services
    if len(set(urls.values())) != 1:
        pytest.skip("Browser uses the gateway variant of the shared HTTP fixture")
    assert (ROOT / "frontend/dist/index.html").exists(), "Run npm run build in frontend first"
    headers = stack.admin_headers(http, urls)
    catalog = json.loads((ROOT / "frontend/src/data/catalog.json").read_text(encoding="utf-8"))
    for item in catalog:
        payload = {key: value for key, value in item.items() if key != "id"}
        response = http.post(urls["product"] + "/products", headers=headers, json=payload)
        assert response.status_code == 201, response.text
    env = dict(os.environ, FRONTEND_URL=urls["order"], AUTH_TESTMAILBOX=str(paths["mail"]))
    command = ["npm.cmd" if os.name == "nt" else "npm", "run", "test:e2e"]
    if os.getenv("BROWSER_GREP"):
        command += ["--", "--grep", os.environ["BROWSER_GREP"]]
    completed = subprocess.run(command, cwd=ROOT / "frontend", env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    print(completed.stdout)
