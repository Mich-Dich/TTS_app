"""Qt bridge to the synthesis worker process."""
from __future__ import annotations

import multiprocessing as mp
import queue

from PySide6.QtCore import QObject, QTimer, Signal

from ..worker.process import worker_main


class WorkerClient(QObject):
    ready = Signal(str, str)                 # device, info
    status = Signal(str)
    progress = Signal(str, int, int, float, object)   # job_id, done, total, rtf, eta
    finished = Signal(str, list)             # job_id, files
    cancelled = Signal(str)
    failed = Signal(str, str, str)           # job_id ("" if none), message, detail
    preview_ready = Signal(str)
    preview_failed = Signal(str)
    died = Signal()

    def __init__(self, app_settings: dict, parent=None):
        super().__init__(parent)
        self._ctx = mp.get_context("spawn")
        self._settings = app_settings
        self._proc = None
        self._req = self._ev = None
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._poll)
        self.active: list[str] = []         # job ids in submission order
        self.start()

    def start(self) -> None:
        self._req, self._ev = self._ctx.Queue(), self._ctx.Queue()
        self._proc = self._ctx.Process(target=worker_main, args=(self._req, self._ev, self._settings),
                                       daemon=True, name="voxdesk-worker")
        self._proc.start()
        self._timer.start()

    def restart(self, app_settings: dict | None = None) -> None:
        if app_settings is not None:
            self._settings = app_settings
        self.stop(timeout=1.0)
        for jid in self.active:
            self.cancelled.emit(jid)
        self.active.clear()
        self.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._timer.stop()
        if self._proc and self._proc.is_alive():
            try:
                self._req.put({"cmd": "quit"})
            except Exception:
                pass
            self._proc.join(timeout)
            if self._proc.is_alive():
                self._proc.terminate()
                self._proc.join(1.0)
        self._proc = None

    # ------------------------------------------------------------------ requests
    def submit(self, job: dict) -> None:
        self.active.append(job["job_id"])
        self._req.put({"cmd": "synth", "job": job})

    def cancel(self, job_id: str) -> None:
        self._req.put({"cmd": "cancel", "job_id": job_id})

    def preview(self, **kw) -> None:
        self._req.put({"cmd": "preview", **kw})

    def unload(self) -> None:
        self._req.put({"cmd": "unload"})

    def update_settings(self, s: dict) -> None:
        self._settings = s
        self._req.put({"cmd": "settings", "settings": s})

    # ------------------------------------------------------------------ events
    def _poll(self) -> None:
        for _ in range(200):
            try:
                ev = self._ev.get_nowait()
            except queue.Empty:
                break
            except (EOFError, OSError):
                break
            self._dispatch(ev)
        if self._proc is not None and not self._proc.is_alive():
            self._timer.stop()
            for jid in self.active:
                self.failed.emit(jid, "The synthesis process stopped unexpectedly "
                                      "(out of memory?). Click Resume to continue.", "")
            self.active.clear()
            self.died.emit()
            self.start()

    def _dispatch(self, ev: dict) -> None:
        kind = ev.get("ev")
        jid = ev.get("job_id") or ""
        if kind == "ready":
            self.ready.emit(ev["device"], ev["device_info"])
        elif kind == "status":
            self.status.emit(ev["text"])
        elif kind == "progress":
            self.progress.emit(jid, ev["done"], ev["total"], float(ev.get("rtf") or 0), ev.get("eta"))
        elif kind == "done":
            self._drop(jid)
            self.finished.emit(jid, ev["files"])
        elif kind == "cancelled":
            self._drop(jid)
            self.cancelled.emit(jid)
        elif kind == "preview":
            self.preview_ready.emit(ev["path"])
        elif kind == "error":
            if ev.get("preview"):
                self.preview_failed.emit(ev["message"])
            else:
                self._drop(jid)
                self.failed.emit(jid, ev["message"], ev.get("detail", ""))

    def _drop(self, jid: str) -> None:
        if jid in self.active:
            self.active.remove(jid)
