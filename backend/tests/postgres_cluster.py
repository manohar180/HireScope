"""Run pytest against a disposable PostgreSQL cluster, never a configured database."""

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
            env["HIRESCOPE_ISOLATED_TEST_DB"] = (
                f"postgresql://hs_test:{password}@127.0.0.1:{port}/postgres"
            )
            return subprocess.call(
                [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *sys.argv[1:]], env=env
            )
        finally:
            subprocess.run([*ctl, "stop", "-m", "fast"], check=True)


if __name__ == "__main__":
    sys.exit(main())
