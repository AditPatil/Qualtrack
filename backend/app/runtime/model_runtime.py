import multiprocessing
import os
import signal
import socket
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from fastapi import HTTPException

from app.core.paths import MODELS_DIR
from app.runtime.vision_worker import worker_main as vision_worker
from app.shared.vision.models import managed_vision_preset
from app.runtime.windows_process_job import WindowsProcessJob

START_TIMEOUT = 240
OPERATION_TIMEOUT = 360
LEASE_SECONDS = 30
STOP_GRACE_SECONDS = 6


gpu_slot = threading.Lock()
runtime_selection = threading.Lock()
operation_slot = threading.Lock()


def qualtrack_worker(connection, base_url):
    from app.features.qualtrack.chat.worker import worker_main

    worker_main(connection, base_url)


def start_model_worker(connection, target, base_url):
    # The parent registers this process for cleanup before any model is loaded.
    with connection:
        try:
            connection.recv()
        except EOFError:
            return
        target(connection, base_url)


class ServiceModelRuntime:
    def __init__(self, service, label, target, *, prepare_operation=None):
        self.service = service
        self.label = label
        self.target = target
        self.prepare_operation = prepare_operation
        self.prepared = False
        self.owns_slot = False
        self.condition = threading.Condition()
        self.io_lock = threading.Lock()
        self.phase = "stopped"
        self.error = None
        self.selected = False
        self.prepare_selected = False
        self.leases = {}
        self.stop_deadline = None
        self.temporary = 0
        self.suspensions = 0
        self.active = False
        self.closed = False
        self.broken = False
        self.thread = None
        self.worker = None
        self.connection = None
        self.llama = None
        self.process_job = None
        self.preset_directory = None

    def status(self):
        with self.condition:
            phase = self.phase
            if phase == "ready" and self.selected and self.prepare_selected and not self.prepared:
                phase = "loading"
            return {"service": self.service, "status": phase, "error": self.error}

    def select(self, selected, *, prepare=True):
        with self.condition:
            self.selected = selected
            self.prepare_selected = bool(selected and prepare and self.prepare_operation)
            if selected:
                self.request_start()
            self.condition.notify_all()
            return self.status()

    def expire_leases(self):
        now = time.monotonic()
        for token, deadline in tuple(self.leases.items()):
            if deadline <= now:
                del self.leases[token]

    def lease(self, token, *, open_session=False):
        with self.condition:
            self.expire_leases()
            if self.closed or (not open_session and token not in self.leases):
                raise HTTPException(409, "The chat session ended. Reopen Ask QualTrack to continue.")
            self.leases[token] = time.monotonic() + LEASE_SECONDS
            if open_session:
                self.request_start()
            self.condition.notify_all()
            status = self.status()
            if not self.selected and status["status"] in {"stopped", "stopping", "loading"}:
                # The session can still submit an operation; the runtime will
                # acquire the GPU on demand without invalidating its lease.
                status["status"] = "ready"
            return status

    def check_lease(self, token):
        with self.condition:
            self.expire_leases()
            if self.closed or token not in self.leases:
                raise HTTPException(409, "The chat session ended. Reopen Ask QualTrack to continue.")

    def release_lease(self, token):
        with self.condition:
            self.leases.pop(token, None)
            self.condition.notify_all()


    def request_start(self):
        if self.phase in {"stopped", "failed"}:
            self.phase = "loading"
            self.error = None
        if self.thread is None:
            self.thread = threading.Thread(target=self.supervise, name=f"{self.service}-runtime", daemon=True)
            self.thread.start()

    def wanted(self):
        self.expire_leases()
        return not self.closed and not self.suspensions and (self.selected or self.temporary > 0)

    def check_start(self, deadline):
        with self.condition:
            if not self.wanted():
                raise InterruptedError(f"{self.label} startup cancelled.")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"{self.label} models did not become ready in time.")

    def start_stack(self):
        deadline = time.monotonic() + START_TIMEOUT
        while not self.owns_slot:
            self.check_start(deadline)
            self.owns_slot = gpu_slot.acquire(timeout=0.25)
        if os.name == "nt":
            self.process_job = WindowsProcessJob()
        if self.service == "vision" and os.getenv("QA_VISION_EXTERNAL_LLM") == "1":
            base_url = os.getenv("QA_LLM_BASE_URL", "http://127.0.0.1:8082/v1").rstrip("/")
        else:
            directory = os.getenv("LLM_DIR")
            executable = Path(directory or "") / "llama-server.exe"
            if not directory or not executable.is_file():
                raise RuntimeError(f"Configure LLM_DIR in launcher.local.cmd to start {self.label}.")
            if self.service == "vision":
                preset = os.getenv("MODEL_PRESET")
                if not preset or not Path(preset).is_file():
                    raise RuntimeError("Configure MODEL_PRESET in launcher.local.cmd to start attachment vision.")
                self.preset_directory = TemporaryDirectory(prefix="qa-vision-models-")
                preset_path = managed_vision_preset(Path(preset).resolve(), Path(self.preset_directory.name))
                model_args = ["--models-preset", str(preset_path), "--models-max", "1"]
            else:
                default = MODELS_DIR / "Llama" / "Qwen3.5-9B-Q4_K_M.gguf"
                model = Path(os.getenv("QA_QUALTRACK_MODEL_PATH", str(default)))
                if not model.is_file():
                    raise RuntimeError("Set QA_QUALTRACK_MODEL_PATH to the Qwen GGUF file.")
                model_args = ["--model", str(model.resolve()), "--alias", "qualtrack-qwen",
                              "--ctx-size", "4096", "--parallel", "1", "--n-gpu-layers", "999",
                              "--flash-attn", "on", "--jinja", "--batch-size", "256"]
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]

            self.llama = subprocess.Popen(
                [str(executable.resolve()), *model_args,
                 "--host", "127.0.0.1", "--port", str(port)],
                cwd=executable.resolve().parent,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                start_new_session=os.name != "nt",
            )
            if self.process_job is not None:
                self.process_job.add(self.llama.pid)
            base_url = f"http://127.0.0.1:{port}/v1"

        while True:
            self.check_start(deadline)
            if self.llama is not None and self.llama.poll() is not None:
                raise RuntimeError(f"{self.label} llama-server exited during startup. Check the backend console.")
            try:
                with urlopen(base_url + "/models", timeout=1):
                    break
            except (URLError, TimeoutError):
                time.sleep(0.25)

        context = multiprocessing.get_context("spawn")
        self.connection, child = context.Pipe()
        self.worker = context.Process(target=start_model_worker, args=(child, self.target, base_url),
                                      name=f"{self.service}-models", daemon=True)
        try:
            self.worker.start()
            if self.process_job is not None:
                self.process_job.add(self.worker.pid)
            self.connection.send(True)
        finally:
            child.close()
        while not self.connection.poll(0.2):
            self.check_start(deadline)
            if not self.worker.is_alive():
                raise RuntimeError(f"{self.label} model process exited during startup.")
        result, detail = self.connection.recv()
        if result != "ready":
            raise RuntimeError(detail or f"{self.label} models could not be loaded.")

    def stop_stack(self):
        self.prepared = False
        if self.process_job is not None:
            self.process_job.close()
            self.process_job = None
        if self.connection is not None:
            self.connection.close()
            self.connection = None
        if self.worker is not None:
            if self.worker.pid is not None:
                self.worker.join(timeout=2)
                if self.worker.is_alive():
                    self.worker.terminate()
                    self.worker.join(timeout=5)
                    if self.worker.is_alive():
                        self.worker.kill()
                        self.worker.join()
            self.worker.close()
            self.worker = None
        if self.llama is not None:
            if os.name != "nt":
                try:
                    os.killpg(self.llama.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            elif self.llama.poll() is None:
                self.llama.terminate()
            try:
                self.llama.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if os.name != "nt":
                    os.killpg(self.llama.pid, signal.SIGKILL)
                else:
                    self.llama.kill()
                self.llama.wait()
            self.llama = None

        if self.preset_directory is not None:
            self.preset_directory.cleanup()
            self.preset_directory = None

        if self.owns_slot:
            gpu_slot.release()
            self.owns_slot = False

    def supervise(self):
        while True:
            with self.condition:
                wanted = self.wanted()
                lost = self.phase == "ready" and (
                    self.broken or not self.worker.is_alive() or (self.llama is not None and self.llama.poll() is not None)
                )
                if self.active:
                    if wanted and not lost:
                        self.stop_deadline = None
                        self.condition.wait(timeout=1)
                        continue
                    if self.stop_deadline is None:
                        self.stop_deadline = time.monotonic() + STOP_GRACE_SECONDS
                    remaining = self.stop_deadline - time.monotonic()
                    if remaining > 0:
                        self.condition.wait(timeout=min(remaining, 1))
                        continue
                self.stop_deadline = None
                if not wanted or lost:
                    action = "stop"
                    self.phase = "stopping" if self.worker is not None or self.llama is not None else "stopped"
                    if self.phase == "stopped":
                        if self.closed:
                            return
                        self.condition.notify_all()
                        self.condition.wait()
                        continue
                elif self.phase in {"loading", "stopped"}:
                    action = "start"
                    self.phase = "loading"
                elif self.phase == "ready" and self.selected and self.prepare_selected and not self.prepared:
                    action = "prepare"
                else:
                    self.condition.wait(timeout=1)
                    continue

            message = None
            if action == "start":
                try:
                    self.start_stack()
                except InterruptedError:
                    self.stop_stack()
                except Exception as exc:
                    self.stop_stack()
                    message = str(exc)
            elif action == "prepare":
                try:
                    self._call(self.prepare_operation, preparing=True)
                except Exception as exc:
                    with self.condition:
                        self.phase = "stopping"
                    with self.io_lock:
                        self.stop_stack()
                    if not isinstance(exc, InterruptedError):
                        message = str(exc) or f"{self.label} models could not be loaded."
                else:
                    with self.condition:
                        self.prepared = True
            else:
                self.stop_stack()
                if lost:
                    message = f"The {self.label} model process stopped. Try opening the service again."

            with self.condition:
                self.broken = False
                self.error = message
                self.phase = "failed" if message else "ready" if self.worker is not None else "stopped"
                self.condition.notify_all()

    def call(self, operation, *args, lease=None, **kwargs):
        # Every application operation holds the GPU for its duration. Serialize
        # requests across stacks so neither can suspend the other while running.
        # Page selection is only a warm-runtime preference.
        with operation_slot:
            if lease is not None:
                self.check_lease(lease)
            other = qualtrack_runtime if self.service == "vision" else vision_runtime
            with other.condition:
                other.suspensions += 1
                other.condition.notify_all()
            try:
                return self._call(operation, *args, temporary=True, lease=lease, **kwargs)
            finally:
                with other.condition:
                    other.suspensions -= 1
                    other.condition.notify_all()

    def _call(self, operation, *args, temporary=False, lease=None, preparing=False, **kwargs):
        if temporary:
            with self.condition:
                if self.closed:
                    raise HTTPException(503, f"{self.label} runtime is shutting down.")
                self.temporary += 1
                if self.phase != "loading":
                    self.request_start()
                self.condition.notify_all()
        try:
            if temporary:
                with self.condition:
                    self.condition.wait_for(lambda: self.phase in {"ready", "failed"} or self.closed,
                                            timeout=START_TIMEOUT + 10)
            with self.io_lock:
                with self.condition:
                    self.expire_leases()
                    if lease is not None and lease not in self.leases:
                        raise HTTPException(409, "The chat session ended. Reopen Ask QualTrack to continue.")
                    permitted = self.selected or temporary or lease or preparing
                    if self.phase != "ready" or self.broken or self.closed or not permitted:
                        raise HTTPException(503, self.error or f"{self.label} models are not ready.")
                    self.active = True
                    connection = self.connection
                try:
                    connection.send((operation, args, kwargs))
                    if preparing:
                        deadline = time.monotonic() + START_TIMEOUT
                        while not connection.poll(0.2):
                            self.check_start(deadline)
                    elif not connection.poll(OPERATION_TIMEOUT):
                        raise TimeoutError()
                    result, detail = connection.recv()
                except InterruptedError:
                    raise
                except (EOFError, OSError) as exc:
                    with self.condition:
                        if self.connection is connection:
                            self.broken = True
                    raise HTTPException(503, f"The {self.label} model operation stopped or timed out.") from exc
                finally:
                    with self.condition:
                        self.active = False
                        self.condition.notify_all()
            if result == "ok":
                return detail
            if result == "FileExistsError":
                raise FileExistsError(detail)
            if result == "FileNotFoundError":
                raise FileNotFoundError(detail)
            if result == "ValueError":
                raise ValueError(detail)
            raise RuntimeError(detail)
        finally:
            if temporary:
                with self.condition:
                    self.temporary -= 1
                    self.condition.notify_all()

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        if self.thread is not None:
            self.thread.join()


vision_runtime = ServiceModelRuntime("vision", "Attachment vision", vision_worker)
qualtrack_runtime = ServiceModelRuntime("qualtrack", "Ask QualTrack", qualtrack_worker)


def select_service():
    with runtime_selection:
        from app.features.qualtrack.tasks import enabled
        if not enabled():
            return {"service": "qualtrack", "status": "failed", "error": "QualTrack tasks are disabled."}
        vision_runtime.select(False)
        return qualtrack_runtime.select(True)


def open_chat_session(token):
    with runtime_selection:
        vision_runtime.select(False)
        qualtrack_runtime.select(True)
        # The selected service owns the model lifetime. Chat leases only
        # control the session, so a page refresh cannot unload the stack.
        return qualtrack_runtime.lease(token, open_session=True)
