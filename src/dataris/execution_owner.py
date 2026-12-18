"""Portable process identity and conservative local liveness classification."""

from __future__ import annotations

import os
import socket
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class ProcessOwner:
    host_id: str
    boot_id: str
    pid: int
    process_started_at: float


OwnerState = Literal["active", "terminated", "unknown"]
ExecutionState = Literal[
    "active", "confirmed_terminated", "completed_unsettled", "unknown", "superseded"
]


def current_process_owner() -> ProcessOwner:
    """Return this host and process identity; boot identity is required for safe PID checks."""
    host_id = _host_identity()
    if sys.platform == "linux":
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    elif sys.platform == "win32":
        import ctypes
        import time

        # Wall clock and uptime sampling can differ by a second; minute buckets are stable
        # during a boot. PID creation time still protects against reuse across boot boundaries.
        boot_minute = int((time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000) / 60)
        boot_id = f"windows:{boot_minute}"
    else:
        raise OSError("Reliable host boot identity is unavailable on this platform")
    if not host_id or not boot_id:
        raise OSError("Reliable host identity is unavailable")
    if sys.platform == "win32":
        started = _windows_process_started_at(os.getpid())
    else:
        fields = _linux_process_fields(os.getpid())
        started = float(fields[19]) / os.sysconf("SC_CLK_TCK")
    return ProcessOwner(host_id, boot_id, os.getpid(), started)


def _host_identity() -> str:
    configured_identity = os.environ.get("DATARIS_PROCESS_HOST_ID")
    if configured_identity:
        return configured_identity
    hostname = socket.gethostname()
    if sys.platform == "linux":
        machine_id = Path("/etc/machine-id").read_text(encoding="ascii").strip()
    elif sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            machine_id, _ = winreg.QueryValueEx(key, "MachineGuid")
    else:
        raise OSError("Reliable machine identity is unavailable on this platform")
    if not hostname or not machine_id:
        raise OSError("Reliable machine identity is unavailable")
    return f"{machine_id}:{hostname}"


def classify_process_owner(owner: ProcessOwner) -> OwnerState:
    """Only classify a local, same-boot exact process identity; all ambiguity is unknown."""
    try:
        current = current_process_owner()
    except (OSError, PermissionError, IndexError, ValueError):
        return "unknown"
    if current.host_id != owner.host_id:
        return "unknown"
    if current.boot_id != owner.boot_id:
        return "terminated"
    try:
        if sys.platform == "win32":
            actual_start = _windows_process_started_at(owner.pid)
        else:
            fields = _linux_process_fields(owner.pid)
            if fields[0] in {"Z", "X"}:
                return "terminated"
            actual_start = float(fields[19]) / os.sysconf("SC_CLK_TCK")
    except FileNotFoundError:
        return "terminated"
    except (OSError, PermissionError, IndexError, ValueError):
        return "unknown"
    return "active" if actual_start == owner.process_started_at else "terminated"


def classify_execution(
    owner: ProcessOwner | None,
    *,
    authoritative_attempt: bool,
    running: bool,
    completed_evidence: bool = False,
    owner_authority_reachable: bool = True,
) -> ExecutionState:
    """Classify without turning a missed heartbeat or unreachable host into process death."""
    if not authoritative_attempt:
        return "superseded"
    if completed_evidence and running:
        return "completed_unsettled"
    if not owner_authority_reachable or owner is None:
        return "unknown"
    state = classify_process_owner(owner)
    if state == "unknown":
        return "unknown"
    if state == "active":
        return "active"
    return "confirmed_terminated"


def _linux_process_fields(pid: int) -> list[str]:
    stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    return stat[stat.rfind(")") + 2 :].split()


def _windows_process_started_at(pid: int) -> float:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.GetProcessTimes.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    )
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x101000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:
            raise FileNotFoundError(pid)
        raise PermissionError(error)
    try:
        if kernel32.WaitForSingleObject(handle, 0) == 0:
            raise FileNotFoundError(pid)
        created = wintypes.FILETIME()
        exited = wintypes.FILETIME()
        kernel = wintypes.FILETIME()
        user = wintypes.FILETIME()
        if not kernel32.GetProcessTimes(
            handle,
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            raise OSError(ctypes.get_last_error())
        ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
        return ticks / 10_000_000
    finally:
        kernel32.CloseHandle(handle)
