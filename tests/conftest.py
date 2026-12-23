import os
import subprocess
import sys
import time
import socket
import urllib.request

import pytest
from sqlalchemy import create_engine, text, inspect
from dotenv import load_dotenv

# Load development DATABASE_URL from .env
load_dotenv()
DEV_DATABASE_URL = os.getenv("DATABASE_URL")

if not DEV_DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set in .env. Cannot configure test database isolation.")

# Derive a dedicated test database URL from the development URL.
# Replace the database name with "ecommerce_test".
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    if "/ecommerce" in DEV_DATABASE_URL:
        TEST_DATABASE_URL = DEV_DATABASE_URL.replace("/ecommerce", "/ecommerce_test")
    else:
        raise RuntimeError(
            "Cannot derive a test database URL from DATABASE_URL. "
            "Set TEST_DATABASE_URL explicitly."
        )

# SAFETY: refuse to run if the test database resolves to the development database.
if TEST_DATABASE_URL == DEV_DATABASE_URL:
    raise RuntimeError(
        "ABORTING: TEST_DATABASE_URL matches DATABASE_URL. "
        "Tests would modify the development database. "
        "Configure a separate test database (e.g. ecommerce_test)."
    )

# Point the pytest process at the test database so direct DB helpers
# (e.g. _create_admin_user) connect to the test database, not development.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

# Test server configuration
TEST_SERVER_PORT = int(os.getenv("TEST_SERVER_PORT", "8001"))
TEST_BASE_URL = f"http://127.0.0.1:{TEST_SERVER_PORT}"

# Make the test base URL available to test modules.
os.environ["TEST_BASE_URL"] = TEST_BASE_URL


def _kill_process_on_port(port: int) -> None:
    """Kill any process listening on the given TCP port."""
    import subprocess

    try:
        result = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                parts = line.split()
                if len(parts) >= 5:
                    pid = parts[-1]
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/PID", pid],
                            capture_output=True, timeout=5
                        )
                    except Exception:
                        pass
    except Exception:
        pass


def _ensure_test_database_exists():
    """Create the test database if it does not already exist."""
    import psycopg
    from sqlalchemy.engine import make_url

    # Build keyword arguments for psycopg from the SQLAlchemy URL components.
    url = make_url(TEST_DATABASE_URL).set(database="postgres")
    conn_params = {
        "host": url.host,
        "port": url.port,
        "dbname": url.database,
        "user": url.username,
        "password": url.password,
        "connect_timeout": 5,
        "autocommit": True,
    }

    # Connect to the maintenance database to run CREATE DATABASE.
    conn = psycopg.connect(**conn_params)
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", ("ecommerce_test",))
        if not cur.fetchone():
            cur.execute("CREATE DATABASE ecommerce_test")
    finally:
        conn.close()


def _create_test_tables():
    """Create (or recreate) all tables in the test database.

    Drops and recreates so schema changes (new columns, constraints) are
    picked up. The test database is isolated and ephemeral; the development
    database is never touched.
    """
    # Import models so base.metadata includes every table before drop/create.
    import models  # noqa: F401
    from database import base

    engine = create_engine(TEST_DATABASE_URL)
    try:
        base.metadata.drop_all(bind=engine)
        base.metadata.create_all(bind=engine)
    finally:
        engine.dispose()


def _truncate_all_tables():
    """Remove all rows from every table in the test database."""
    engine = create_engine(TEST_DATABASE_URL)
    try:
        inspector = inspect(engine)
        table_names = inspector.get_table_names()
        if not table_names:
            return
        quoted = ", ".join(f'"{t}"' for t in table_names)
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    finally:
        engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def test_server():
    """Start an isolated API server bound to the test database."""
    # Kill any leftover process on the test port from a previous run.
    _kill_process_on_port(TEST_SERVER_PORT)
    time.sleep(1)

    _ensure_test_database_exists()
    _create_test_tables()

    env = os.environ.copy()
    env["DATABASE_URL"] = TEST_DATABASE_URL
    # Run Razorpay gateway calls in mock mode so tests never hit the real API.
    env["RAZORPAY_MOCK_MODE"] = "true"
    # Use mock sentence-transformers model so tests never download/load
    # the real all-MiniLM-L6-v2 model (avoids startup memory/timeout issues).
    env["SENTENCE_TRANSFORMERS_MOCK"] = "true"

    # Redirect server output to files so the subprocess pipes never fill up
    # and block the server.
    server_log = open(os.path.join(os.path.dirname(__file__), ".test_server.log"), "w")
    server_process = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "main:app",
            "--host", "127.0.0.1",
            "--port", str(TEST_SERVER_PORT),
        ],
        env=env,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        stdout=server_log,
        stderr=subprocess.STDOUT,
    )

    # Wait for the server to become ready.
    ready = False
    log_path = os.path.join(os.path.dirname(__file__), ".test_server.log")
    for _ in range(120):  # up to ~60 seconds
        try:
            urllib.request.urlopen(f"{TEST_BASE_URL}/", timeout=1)
            ready = True
            break
        except Exception:
            if server_process.poll() is not None:
                server_log.close()
                try:
                    with open(log_path, "r") as f:
                        stderr = f.read()
                except Exception:
                    stderr = "(no log)"
                raise RuntimeError(
                    f"Test server exited early. stderr:\n{stderr}"
                )
            time.sleep(0.5)

    if not ready:
        server_process.terminate()
        try:
            server_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server_process.kill()
        server_log.close()
        raise RuntimeError("Test server failed to become ready within timeout.")

    yield TEST_BASE_URL

    # Tear down the test server.
    server_process.terminate()
    try:
        server_process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        server_process.kill()
        server_process.wait()
    server_log.close()


@pytest.fixture(autouse=True)
def clean_test_database(test_server):
    """Truncate all tables before each test for repeatable runs."""
    _truncate_all_tables()
    yield
