"""Verify the packaged map and its map-only API before publishing an image."""

import json
import os
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


def get(path):
    with urlopen(f"http://127.0.0.1:18793{path}", timeout=3) as response:
        return response.read()


def main():
    env = {**os.environ, "HOST": "127.0.0.1", "PORT": "18793", "TFNSW_API_KEY": "",
           "CONFIG_PATH": "/tmp/no-rail-map-smoke-config.json"}
    server = subprocess.Popen([sys.executable, "-u", "server.py"], env=env)
    try:
        for _ in range(40):
            if server.poll() is not None:
                raise RuntimeError("The packaged map server exited on startup")
            try:
                status = json.loads(get("/api/status"))
                break
            except URLError:
                time.sleep(0.25)
        else:
            raise RuntimeError("The packaged map server did not answer")
        assert status["ok"] and status["lines"] > 0
        assert b"Sydney Rail" in get("/")
        assert json.loads(get("/lines.geojson"))["features"]
        overlay = json.loads(get("/service-corridors.geojson"))["features"]
        assert any(f["properties"].get("service_ids") == ["T9", "CCN"] for f in overlay)
        assert json.loads(get("/api/vehicles"))["vehicles"] == []
        print("Packaged map smoke test passed")
    finally:
        server.terminate()
        server.wait(timeout=5)


if __name__ == "__main__":
    main()
