import logging
import multiprocessing
import os
import threading
import time

import requests

from fastapi import HTTPException
from app.core.llm import CHAT_MODEL, LLAMA_URL, VISION_MODEL, tls_verify
from app.runtime.vision_worker import worker_main as vision_worker
from app.runtime.windows_process_job import WindowsProcessJob

START_TIMEOUT = 240
OPERATION_TIMEOUT = 360
LEASE_SECONDS = 30
STOP_GRACE_SECONDS = 6

log = logging.getLogger("uvicorn.error")
operation_slot = threading.Lock()


def check_llama(service):
    base_url = LLAMA_URL
    alias = VISION_MODEL if service == "vision" else CHAT_MODEL
    try:
        response = requests.get(base_url + "/models", timeout=5, verify=tls_verify())
        response.raise_for_status()
        models = response.json()["data"]
    except requests.exceptions.SSLError as exc:
        log.warning("LLM TLS verification failed at %s: %s", base_url, exc)
        raise HTTPException(503, f"The HTTPS certificate for llama.cpp at {base_url} could not be verified.") from exc
    except (requests.RequestException, ValueError, KeyError) as exc:
        log.warning("LLM model catalog request failed at %s: %s", base_url, exc)
        raise HTTPException(503, f"llama.cpp is unavailable at {base_url}. Check the server connection.") from exc
    if not any(model.get("id") == alias for model in models):
        raise HTTPException(503, f"llama.cpp at {base_url} does not list model '{alias}'. Check vision.ini.")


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
    def __init__(self, service, label, target):
        self.service = service
        self.label = label
        self.target = target
        self.condition = threading.Condition()
        self.io_lock = threading.Lock()
        self.phase = "stopped"
        self.error = None
        self.selected = False
        self.leases = {}
        self.stop_deadline = None
        self.temporary = 0
        self.active = False
        self.closed = False
        self.broken = False
        self.thread = None
        self.worker = None
        self.connection = None
        self.process_job = None

    def status(self):
        with self.condition:
            return {"service": self.service, "status": self.phase, "error": self.error}

    def select(self, selected):
        with self.condition:
            self.selected = selected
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
                # The session can start its backend worker on demand.
                status["status"] = "ready"
        if status["status"] == "ready" and self.worker is not None:
            try:
                check_llama(self.service)
            except HTTPException as exc:
                return {**status, "status": "failed", "error": exc.detail}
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
        return not self.closed and (self.selected or self.temporary > 0)

    def check_start(self, deadline):
        with self.condition:
            if not self.wanted():
                raise InterruptedError(f"{self.label} startup cancelled.")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"{self.label} models did not become ready in time.")

    def start_stack(self):
        deadline = time.monotonic() + START_TIMEOUT
        base_url = LLAMA_URL
        check_llama(self.service)
        log.info("%s connecting to llama.cpp at %s", self.label, base_url)
        if os.name == "nt":
            self.process_job = WindowsProcessJob()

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

    def supervise(self):
        while True:
            with self.condition:
                wanted = self.wanted()
                lost = self.phase == "ready" and (
                    self.broken or not self.worker.is_alive()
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
                    self.phase = "stopping" if self.worker is not None else "stopped"
                    if self.phase == "stopped":
                        if self.closed:
                            return
                        self.condition.notify_all()
                        self.condition.wait()
                        continue
                elif self.phase in {"loading", "stopped"}:
                    action = "start"
                    self.phase = "loading"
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
                    message = exc.detail if isinstance(exc, HTTPException) else str(exc)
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
        # Serialize inference operations across text and vision. The external
        # llama.cpp router owns model loading and eviction.
        with operation_slot:
            if lease is not None:
                self.check_lease(lease)
            check_llama(self.service)
            return self._call(operation, *args, temporary=True, lease=lease, **kwargs)

    def _call(self, operation, *args, temporary=False, lease=None, **kwargs):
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
                    permitted = self.selected or temporary or lease
                    if self.phase != "ready" or self.broken or self.closed or not permitted:
                        raise HTTPException(503, self.error or f"{self.label} models are not ready.")
                    self.active = True
                    connection = self.connection
                try:
                    connection.send((operation, args, kwargs))
                    if not connection.poll(OPERATION_TIMEOUT):
                        raise TimeoutError()
                    result, detail = connection.recv()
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


def open_chat_session(token):
    qualtrack_runtime.select(True)
    return qualtrack_runtime.lease(token, open_session=True)
