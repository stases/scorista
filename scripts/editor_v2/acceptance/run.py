"""Run Vitest under the job's display, with a fresh legacy service per repetition."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    suite = sys.argv[1]
    command = ["npm", "run", "e2e", "--", "--reporter=verbose"]
    if suite == "acceptance":
        return subprocess.call([*command, "acceptance.e2e.ts"])
    if suite == "legacy":
        command.extend(["--exclude", "**/acceptance.e2e.ts"])
    with tempfile.TemporaryDirectory() as tmp:
        service = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "scorista.service",
                "--project",
                str(Path(tmp) / "project"),
                "--fake",
                "--port",
                "0",
                "--allow-origin",
                "http://127.0.0.1:*",
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            port = json.loads(service.stdout.readline())["port"]
            return subprocess.call(
                command, env={**os.environ, "SCORISTA_SERVICE": f"http://127.0.0.1:{port}"}
            )
        finally:
            service.terminate()
            service.wait()


if __name__ == "__main__":
    sys.exit(main())
