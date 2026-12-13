"""Run pytest or serve the offline demo on a disposable PostgreSQL cluster."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    with tempfile.TemporaryDirectory(prefix="hirescope-test-") as tmp:
        root = Path(tmp)
        password = secrets.token_hex(24)
        pw = root / "pw"
        pw.write_text(password)
        data = root / "db"
        subprocess.run(
            [
                "initdb",
                "-D",
                data,
                "-U",
                "hs_test",
                "-A",
                "scram-sha-256",
                "--pwfile",
                pw,
                "--encoding=UTF8",
                "--locale=C",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        pw.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        ctl = ["pg_ctl", "-D", data, "-w"]
        subprocess.run(
            [*ctl, "-l", root / "postgres.log", "-o", f"-h 127.0.0.1 -p {port}", "start"],
            check=True,
        )
        try:
            env = os.environ.copy()
            for key in list(env):
                if key.startswith(
                    (
                        "GEMINI_",
                        "ADZUNA_",
                        "HIRESCOPE_OWNER_TOKEN",
                        "GOOGLE_API_KEY",
                        "DATABASE_URL",
                    )
                ):
                    del env[key]
            env.update(
                HIRESCOPE_LIVE="disabled", LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false"
            )
            env["HIRESCOPE_ISOLATED_TEST_DB"] = (
                f"postgresql://hs_test:{password}@127.0.0.1:{port}/postgres"
            )
            if sys.argv[1:] == ["--demo"]:
                env["DEMO_DATABASE_URL"] = env["HIRESCOPE_ISOLATED_TEST_DB"]
                return subprocess.call(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "hirescope.demo:create_demo",
                        "--factory",
                        "--no-access-log",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "5176",
                    ],
                    env=env,
                )
            if sys.argv[1:] in (["--serve"], ["--browser"]):
                browser = sys.argv[1] == "--browser"
                web_port = 5176 if browser else 5173
                env.update(
                    DATABASE_URL=env["HIRESCOPE_ISOLATED_TEST_DB"],
                    FRONTEND_ORIGINS=f"http://localhost:{web_port},http://127.0.0.1:{web_port}",
                )
                subprocess.run([sys.executable, "-m", "hirescope.persistence"], env=env, check=True)
                return subprocess.call(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "hirescope.api:app",
                        "--no-access-log",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "8016" if browser else "8000",
                    ],
                    env=env,
                )
            return subprocess.call(
                [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *sys.argv[1:]], env=env
            )
        finally:
            subprocess.run([*ctl, "stop", "-m", "fast"], check=True)


if __name__ == "__main__":
    sys.exit(main())
