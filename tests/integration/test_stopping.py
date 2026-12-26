# SPDX-License-Identifier: GPL-3.0-or-later
"""The service itself, stopped as Docker stops it: within the 10 seconds Docker waits, whatever
is under way (the review of release candidate 31)."""

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path


def test_an_upload_that_never_ends_doesnt_hold_the_stop_up(tmp_path: Path) -> None:
    """Requests under way had a minute; Docker ended the curator before, and the next start
    said that it had stopped unexpectedly."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = {
        **os.environ,
        "CURATOR_CONFIG": str(tmp_path / "config"),
        "CURATOR_FOLDERS": str(tmp_path),
        "CURATOR_PORT": str(port),
        "PYTHONPATH": str(Path(__file__).parents[2] / "src"),
    }
    service = subprocess.Popen(
        [sys.executable, "-m", "gexis_curator"], env=env, stdout=subprocess.PIPE, text=True
    )
    try:
        for _ in range(300):
            try:
                upload = socket.create_connection(("127.0.0.1", port))
                break
            except OSError:
                time.sleep(0.1)
        upload.sendall(b"POST /api/setup HTTP/1.1\r\nHost: x\r\nContent-Length: 99999\r\n\r\n{")
        time.sleep(0.5)
        began = time.monotonic()
        service.send_signal(signal.SIGTERM)
        said, _ = service.communicate(timeout=30)
        assert time.monotonic() - began < 8
        assert service.returncode == 0 and "stopped" in said.splitlines()[-1]
        upload.close()
    finally:
        service.kill()
