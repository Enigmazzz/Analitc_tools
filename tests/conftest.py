import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
_tmp = tempfile.mkdtemp(prefix="sitepulse-test-")
os.environ["DATA_DIR"] = _tmp
os.environ["ALLOW_PRIVATE_URLS"] = "1"
os.environ["GIGACHAT_AUTH_URL"] = "http://127.0.0.1:8099/api/v2/oauth"
os.environ["GIGACHAT_API_URL"] = "http://127.0.0.1:8099/api/v1"


def _wait(port, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.2)
    raise RuntimeError(f"порт {port} не открылся")


@pytest.fixture(scope="session")
def testsite():
    p = subprocess.Popen([sys.executable, "-m", "http.server", "8080", "--directory", str(ROOT / "tools" / "testsite")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _wait(8080)
    yield "http://127.0.0.1:8080"
    p.terminate()


@pytest.fixture(scope="session")
def fake_giga():
    import uvicorn
    import fake_gigachat
    server = uvicorn.Server(uvicorn.Config(fake_gigachat.app, host="127.0.0.1", port=8099, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    _wait(8099)
    yield fake_gigachat.STATE
    server.should_exit = True


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
