"""Serve the production bundle over the real isolated API for browser tests."""
from contextlib import ExitStack
from io import BytesIO
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from unittest.mock import patch

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
import uvicorn

from app.features.qualtrack.chat.analysis import classify_records
from app.features.qualtrack.chat.queries import AskQualtrack, ChatPlan
from app.main import create_app
from app.runtime.model_runtime import qualtrack_runtime
from test_system_boundaries import tracker


def main():
    build = Path(os.environ["QUALTRACK_TEST_BUILD"])
    artifacts = Path(os.environ["QUALTRACK_TEST_ARTIFACTS"])
    fixtures = Path(os.environ["QA_DATA_DIR"]) / "fixtures"
    fixtures.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    (fixtures / "tracker.xlsx").write_bytes(tracker(6))
    (fixtures / "load.xlsx").write_bytes(tracker(600))
    image = BytesIO()
    Image.new("RGB", (80, 60), "blue").save(image, format="PNG")
    (fixtures / "evidence.png").write_bytes(image.getvalue())

    # Only the model output is substituted. The API, database, query engine
    # and browser use the same code as the operational application.
    bot = AskQualtrack("test", None)

    def model_call(operation, *args, **kwargs):
        if operation == "ask":
            return bot.ask(*args)
        if operation == "review_attachment":
            return {}
        raise AssertionError(f"Unexpected model operation: {operation}")

    with ExitStack() as stack:
        for replacement in (
            patch.object(qualtrack_runtime, "request_start"),
            patch.object(qualtrack_runtime, "phase", "ready"),
            patch.object(qualtrack_runtime, "call", side_effect=model_call),
            patch.object(bot, "plan", return_value=ChatPlan(action="count")),
            patch("app.features.qualtrack.chat.queries.classify_with_model", side_effect=lambda rows, *_: classify_records(rows)),
            patch("app.features.qualtrack.chat.queries.complete", return_value='{"observation_ids":[0],"actions":[]}'),
        ):
            stack.enter_context(replacement)

        app = create_app()
        app.mount("/assets", StaticFiles(directory=build / "assets"))

        @app.get("/")
        @app.get("/qualtrack")
        @app.get("/qualtrack/{path:path}")
        def frontend(path=""):
            return FileResponse(build / "index.html")

        listener = stack.enter_context(socket.socket())
        listener.bind(("127.0.0.1", 0))
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()

        def stop_server():
            server.should_exit = True
            thread.join(15)
            if thread.is_alive():
                raise RuntimeError("Isolated test server did not shut down.")

        stack.callback(stop_server)
        deadline = time.monotonic() + 35
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.1)
        if not server.started:
            raise RuntimeError("Isolated Qualtrack API failed to start.")
        frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
        env = dict(os.environ, QUALTRACK_TEST_URL=base_url, QUALTRACK_TEST_FIXTURES=str(fixtures))
        return subprocess.run(["node", "--test", "tests/browser.spec.mjs"], cwd=frontend_dir, env=env, timeout=350).returncode


if __name__ == "__main__":
    sys.exit(main())
