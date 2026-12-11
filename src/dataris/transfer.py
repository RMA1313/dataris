"""Reusable, non-destructive rclone transfer boundary."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit


class TransferError(RuntimeError):
    """A transfer could not be performed safely."""


@dataclass(frozen=True)
# ruff: noqa: S603 -- executable and argument list are explicit trusted operator configuration.
class RcloneTransfer:
    executable: str = "rclone"
    timeout_seconds: int = 3600
    retries: int = 2

    def copy(self, source: Path, destination: str, *, config_file: Path | None = None) -> None:
        """Copy a directory without deletion; rclone output is never exposed."""
        if not source.is_dir() or source.is_symlink():
            raise TransferError("Transfer source must be a real directory")
        if self.timeout_seconds <= 0 or not 0 <= self.retries <= 5:
            raise TransferError("Transfer retry and timeout bounds are invalid")
        if not destination or "\n" in destination or "\r" in destination:
            raise TransferError("Destination is invalid")
        command = [
            self.executable,
            "copy",
            str(source),
            destination,
            "--retries",
            str(self.retries + 1),
            "--retries-sleep",
            "1s",
            "--stats",
            "0",
            "--log-level",
            "ERROR",
        ]
        if config_file is not None:
            command.extend(["--config", str(config_file)])
        environment = os.environ.copy()
        environment["RCLONE_ASK_PASSWORD"] = os.environ.get("RCLONE_ASK_PASSWORD", "false")
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
                env=environment,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise TransferError(
                "rclone transfer could not complete within its configured bounds"
            ) from error
        if result.returncode:
            # Do not include stderr: remote errors can contain endpoints or credentials.
            raise TransferError(f"rclone transfer failed (exit {result.returncode})")

    def copy_file(self, source: Path, destination: str, *, config_file: Path | None = None) -> None:
        """Copy a single file without emitting remote diagnostics."""
        if not source.is_file() or source.is_symlink():
            raise TransferError("Transfer source must be a real file")
        self._run_copy(source, destination, config_file=config_file)

    def _run_copy(self, source: Path, destination: str, *, config_file: Path | None) -> None:
        if self.timeout_seconds <= 0 or not 0 <= self.retries <= 5:
            raise TransferError("Transfer retry and timeout bounds are invalid")
        command = [
            self.executable,
            "copyto",
            str(source),
            destination,
            "--retries",
            str(self.retries + 1),
            "--retries-sleep",
            "1s",
            "--stats",
            "0",
            "--log-level",
            "ERROR",
        ]
        if config_file is not None:
            command.extend(["--config", str(config_file)])
        environment = os.environ.copy()
        environment["RCLONE_ASK_PASSWORD"] = "false"  # noqa: S105
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
                env=environment,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise TransferError(
                "rclone transfer could not complete within its configured bounds"
            ) from error
        if result.returncode:
            raise TransferError(f"rclone transfer failed (exit {result.returncode})")

    def list_files(self, destination: str, *, config_file: Path | None = None) -> list[str]:
        """List remote file paths, returning no backend diagnostics."""
        command = [
            self.executable,
            "lsf",
            destination,
            "--recursive",
            "--files-only",
            "--format",
            "p",
            "--log-level",
            "ERROR",
        ]
        if config_file is not None:
            command.extend(["--config", str(config_file)])
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
                env={**os.environ, "RCLONE_ASK_PASSWORD": "false"},
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise TransferError("rclone listing failed") from error
        if result.returncode:
            raise TransferError(f"rclone listing failed (exit {result.returncode})")
        return [line for line in result.stdout.splitlines() if line]

    def check(self, source: Path, destination: str, *, config_file: Path | None = None) -> None:
        command = [
            self.executable,
            "check",
            str(source),
            destination,
            "--download",
            "--one-way",
            "--log-level",
            "ERROR",
        ]
        if config_file is not None:
            command.extend(["--config", str(config_file)])
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=self.timeout_seconds,
                env={**os.environ, "RCLONE_ASK_PASSWORD": "false"},
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise TransferError("rclone integrity check failed") from error
        if result.returncode:
            raise TransferError(f"rclone integrity check failed (exit {result.returncode})")

    def cat(self, source: str, *, config_file: Path | None = None) -> bytes:
        command = [self.executable, "cat", source, "--log-level", "ERROR"]
        if config_file is not None:
            command.extend(["--config", str(config_file)])
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                check=False,
                timeout=self.timeout_seconds,
                env={**os.environ, "RCLONE_ASK_PASSWORD": "false"},
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise TransferError("rclone readback failed") from error
        if result.returncode:
            raise TransferError(f"rclone readback failed (exit {result.returncode})")
        return result.stdout

    def version(self) -> str:
        try:
            result = subprocess.run(
                [self.executable, "version"], capture_output=True, text=True, check=True, timeout=10
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise TransferError("rclone executable is unavailable") from error
        return result.stdout.splitlines()[0].removeprefix("rclone ") if result.stdout else "unknown"


def local_destination_path(uri: str) -> Path:
    """Resolve an explicitly configured local archive URI or path."""
    if uri.startswith("file:"):
        parsed = urlsplit(uri)
        if parsed.netloc not in ("", "localhost"):
            raise TransferError("Local destination URI must not name a remote host")
        uri_path = unquote(parsed.path)
        if os.name == "nt" and len(uri_path) >= 3 and uri_path[0] == "/" and uri_path[2] == ":":
            uri_path = uri_path[1:]
        path = Path(uri_path)
    else:
        path = Path(uri)
    return path.expanduser().resolve()
