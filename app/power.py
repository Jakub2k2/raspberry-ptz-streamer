from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import threading
from typing import Any

from . import state

# Windows SetThreadExecutionState flags
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_AWAYMODE_REQUIRED = 0x00000040


class KeepAwakeManager:
    """Cross-platform sleep inhibitor for laptops (Windows, macOS, Linux)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active = False
        self._reason = ""
        self._backend = "none"
        self._note = ""
        self._proc: subprocess.Popen[bytes] | None = None
        self._win_stop = threading.Event()
        self._win_thread: threading.Thread | None = None

    def _start_windows(self) -> tuple[bool, str, str]:
        self._win_stop.clear()
        ready = threading.Event()
        result: dict[str, Any] = {"ok": False, "note": ""}

        def _worker() -> None:
            try:
                kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
                flags = _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED | _ES_AWAYMODE_REQUIRED
                res = kernel32.SetThreadExecutionState(flags)
                if res == 0:
                    # Fallback without Away Mode on systems that don't support it
                    flags = _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED
                    res = kernel32.SetThreadExecutionState(flags)
                result["ok"] = res != 0
                result["note"] = "Windows SetThreadExecutionState aktywne (pamiętaj o ustawieniu akcji zamknięcia pokrywy na 'Nic nie rób')"
            except Exception as exc:
                result["ok"] = False
                result["note"] = f"Błąd WinAPI: {exc}"
            finally:
                ready.set()

            while not self._win_stop.wait(timeout=30.0):
                try:
                    ctypes.windll.kernel32.SetThreadExecutionState(  # type: ignore[attr-defined]
                        _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED
                    )
                except Exception:
                    break

            try:
                ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)  # type: ignore[attr-defined]
            except Exception:
                pass

        self._win_thread = threading.Thread(target=_worker, name="win-keep-awake", daemon=True)
        self._win_thread.start()
        ready.wait(timeout=2.0)
        return bool(result["ok"]), "windows_execution_state", str(result["note"])

    def _start_macos(self) -> tuple[bool, str, str]:
        caffeinate = shutil.which("caffeinate") or ("/usr/bin/caffeinate" if os.path.isfile("/usr/bin/caffeinate") else None)
        if not caffeinate:
            return False, "macos_caffeinate", "Nie znaleziono narzędzia caffeinate"
        try:
            self._proc = subprocess.Popen(
                [caffeinate, "-i", "-s", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, "macos_caffeinate", "macOS caffeinate (-i -s) aktywne (podłącz zasilacz; zamknięcie klapy bez monitora może uśpić MacBooka)"
        except OSError as exc:
            return False, "macos_caffeinate", f"Błąd uruchomienia caffeinate: {exc}"

    def _start_linux(self) -> tuple[bool, str, str]:
        inhibit = shutil.which("systemd-inhibit")
        if not inhibit:
            return False, "linux_unavailable", "Brak systemd-inhibit (np. kontener Docker lub Raspberry Pi bez systemd-logind)"
        try:
            self._proc = subprocess.Popen(
                [
                    inhibit,
                    "--what=idle:sleep",
                    "--who=Raspberry PTZ Streamer",
                    "--why=Scheduled/active livestream controller",
                    "sleep",
                    "infinity",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Check immediately if systemd-inhibit exited (e.g. no D-Bus inside container)
            if self._proc.poll() is not None:
                self._proc = None
                return False, "linux_systemd_inhibit", "systemd-inhibit niedostępny w tym środowisku (brak D-Bus/logind)"
            return True, "linux_systemd_inhibit", "Linux systemd-inhibit (--what=idle:sleep) aktywne"
        except OSError as exc:
            return False, "linux_systemd_inhibit", f"Błąd systemd-inhibit: {exc}"

    def enable(self, reason: str = "controller") -> dict[str, Any]:
        with self._lock:
            if self._active:
                if self._proc is None or self._proc.poll() is None:
                    self._reason = reason
                    return self.status()
                # Process died unexpectedly, restart it
                self._proc = None
                self._active = False

            sys_name = platform.system().lower()
            if sys_name == "windows":
                ok, backend, note = self._start_windows()
            elif sys_name == "darwin":
                ok, backend, note = self._start_macos()
            elif sys_name == "linux":
                ok, backend, note = self._start_linux()
            else:
                ok, backend, note = False, sys_name, f"Nieobsługiwany system: {sys_name}"

            self._active = ok
            self._backend = backend
            self._note = note
            self._reason = reason if ok else ""

            if ok:
                state.add_log("info", "power", f"Włączono blokadę usypiania ({backend}, powód: {reason})")
            else:
                state.add_log("warning", "power", f"Blokada usypiania niedostępna ({backend}): {note}")
            return self.status()

    def disable(self) -> dict[str, Any]:
        with self._lock:
            was_active = self._active
            self._active = False
            self._reason = ""

            if self._win_thread and self._win_thread.is_alive():
                self._win_stop.set()
                self._win_thread.join(timeout=2.0)
                self._win_thread = None

            if self._proc is not None:
                try:
                    if self._proc.poll() is None:
                        self._proc.terminate()
                        try:
                            self._proc.wait(timeout=2.0)
                        except subprocess.TimeoutExpired:
                            self._proc.kill()
                except OSError:
                    pass
                self._proc = None

            if was_active:
                state.add_log("info", "power", "Wyłączono blokadę usypiania laptopa")
            return self.status()

    def reconcile(self, mode: str, stream_desired: bool) -> dict[str, Any]:
        mode_norm = str(mode or "always").strip().lower()
        if mode_norm == "always":
            return self.enable("tryb zawsze aktywny (harmonogram)")
        if mode_norm == "streaming":
            if stream_desired:
                return self.enable("aktywna transmisja")
            return self.disable()
        return self.disable()

    def status(self) -> dict[str, Any]:
        with self._lock:
            proc_alive = self._proc is None or self._proc.poll() is None
            active = self._active and proc_alive
            return {
                "active": active,
                "backend": self._backend,
                "reason": self._reason,
                "note": self._note,
                "os": platform.system(),
            }


manager = KeepAwakeManager()
