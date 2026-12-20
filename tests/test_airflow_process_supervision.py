# ruff: noqa: B023, N818, PT009, PT011, PT027, S102
from __future__ import annotations

import ctypes
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase, main

DAG_PATH = Path(
    os.environ.get(
        "DATARIS_TEST_DAG_PATH",
        str(Path(__file__).parents[1] / "airflow" / "dags" / "registered_dataset.py"),
    )
)
source = DAG_PATH.read_text(encoding="utf-8")
helper_source = source[
    source.index("class OperationCancellationSignal") : source.index("def _configuration")
]


class AirflowException(Exception):
    pass


registered_dataset: dict[str, Any] = {
    "AirflowException": AirflowException,
    "Any": Any,
    "Path": Path,
    "json": json,
    "os": os,
    "shutil": shutil,
    "signal": signal,
    "subprocess": subprocess,
    "tempfile": __import__("tempfile"),
    "threading": threading,
    "time": time,
}
exec(
    compile("from __future__ import annotations\n" + helper_source, str(DAG_PATH), "exec"),
    registered_dataset,
)


def proc_identity(pid: int):
    return registered_dataset["_linux_process_identity"](pid)


def wait_for_state(pid: int, states: set[str], timeout: float = 3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        identity = proc_identity(pid)
        if identity is not None and identity[3] in states:
            return identity
        time.sleep(0.01)
    raise AssertionError(f"PID {pid} did not reach {states}")


LEADER_SCRIPT = """
import os, signal, subprocess, sys, time
mode = os.environ['SUPERVISION_MODE']
child_code = (
    "import os,signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
    "os.setpgid(0, 0) if os.environ.get('CHILD_SEPARATE_GROUP') else None; "
    "print(f'CHILD:{os.getpid()}', flush=True); time.sleep(60)"
)
child = subprocess.Popen([sys.executable, '-c', child_code])
print(f'CHILD:{child.pid}', flush=True)
if os.environ.get('CHILD_PID_FILE'):
    with open(os.environ['CHILD_PID_FILE'], 'w') as child_file: child_file.write(str(child.pid))
if mode == 'cooperative': signal.signal(signal.SIGTERM, lambda *_: (child.terminate(), sys.exit(0)))
elif mode in {'leader-first', 'zombie'}: signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
else: signal.signal(signal.SIGTERM, signal.SIG_IGN)
while True: time.sleep(0.05)
"""


def spawn_tree(mode: str):
    env = os.environ.copy()
    env["SUPERVISION_MODE"] = mode
    process = subprocess.Popen(
        [sys.executable, "-c", LEADER_SCRIPT],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        env=env,
    )
    assert process.stdout is not None
    import select

    readable, _, _ = select.select([process.stdout], [], [], 3)
    assert readable, "leader failed to publish child identity"
    child_pid = int(process.stdout.readline().decode().strip().split(":")[1])
    return process, child_pid, proc_identity(process.pid), wait_for_state(child_pid, {"R", "S"})


class ProcessSupervisionTests(TestCase):
    def setUp(self):
        self.children = []
        self.addCleanup(self.cleanup_children)

    def cleanup_children(self):
        for pid in self.children:
            with suppress(ProcessLookupError):
                os.kill(pid, 9)

    def linux_only(self):
        if sys.platform != "linux":
            self.skipTest("Linux procfs process supervision")

    def test_procfs_identity_parsing_and_malformed_record(self):
        self.linux_only()
        original = registered_dataset["Path"]

        class FakePath:
            def __init__(self, value):
                self.value = value

            def read_text(self, *, encoding):
                return (
                    "912 (worker (with ) parens)) S 1 77 77 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 12345 0"
                )

        registered_dataset["Path"] = FakePath
        try:
            self.assertEqual(proc_identity(912), (912, 12345, 77, "S", 77))
        finally:
            registered_dataset["Path"] = original

    def run_cancellation(self, tree_mode: str, repeat: int = 1):
        self.linux_only()
        original_which = shutil.which
        original_mode = os.environ.get("SUPERVISION_MODE")
        original_child_file = os.environ.get("CHILD_PID_FILE")
        original_separate_group = os.environ.get("CHILD_SEPARATE_GROUP")
        with TemporaryDirectory() as temporary:
            cli = Path(temporary) / "dataris"
            cli.write_text(f"#!{sys.executable}\n" + LEADER_SCRIPT, encoding="utf-8")
            cli.chmod(0o755)
            child_path = Path(temporary) / "child.pid"
            registered_dataset["shutil"].which = lambda _: str(cli)
            registered_dataset["_COOPERATIVE_CANCELLATION_SECONDS"] = 0.1
            registered_dataset["_FORCED_CANCELLATION_SECONDS"] = 0.5
            os.environ["SUPERVISION_MODE"] = tree_mode
            os.environ["CHILD_PID_FILE"] = str(child_path)
            if tree_mode == "session-separated":
                os.environ["CHILD_SEPARATE_GROUP"] = "1"
            else:
                os.environ.pop("CHILD_SEPARATE_GROUP", None)
            try:
                for _ in range(repeat):
                    child_path.unlink(missing_ok=True)
                    checks = 0
                    execution_record = {"signals": []}
                    original_kill = os.kill
                    original_killpg = os.killpg

                    def record_kill(pid, signum):
                        execution_record["signals"].append(("pid", pid, signum))
                        original_kill(pid, signum)

                    def record_killpg(group, signum):
                        execution_record["signals"].append(("pgrp", group, signum))
                        original_killpg(group, signum)

                    registered_dataset["os"].kill = record_kill
                    registered_dataset["os"].killpg = record_killpg

                    def cancellation_check():
                        nonlocal checks
                        checks += 1
                        if checks == 1:
                            child_pid = int(child_path.read_text(encoding="ascii"))
                            child_before = proc_identity(child_pid)
                            assert child_before is not None
                            execution_record["descendant_before"] = child_before
                            execution_record["leader_before"] = proc_identity(child_before[4])
                            raise registered_dataset["OperationCancellationSignal"]()

                    started = time.monotonic()
                    try:
                        with self.assertRaises(
                            registered_dataset["OperationCancellationTerminated"]
                        ):
                            registered_dataset["_run_cancellable_bronze_cli"](
                                [], cancellation_check
                            )
                    finally:
                        registered_dataset["os"].kill = original_kill
                        registered_dataset["os"].killpg = original_killpg
                    child = int(child_path.read_text(encoding="ascii"))
                    self.children.append(child)
                    identity = proc_identity(child)
                    print(
                        json.dumps(
                            {
                                "case": tree_mode,
                                **execution_record,
                                "descendant_after": identity,
                            }
                        ),
                        flush=True,
                    )
                    self.assertTrue(identity is None or identity[3] in {"Z", "X"}, identity)
                    self.assertLess(time.monotonic() - started, 5)
                    with suppress(ProcessLookupError):
                        os.kill(child, 9)
            finally:
                registered_dataset["shutil"].which = original_which
                for name, value in (
                    ("SUPERVISION_MODE", original_mode),
                    ("CHILD_PID_FILE", original_child_file),
                    ("CHILD_SEPARATE_GROUP", original_separate_group),
                ):
                    if value is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = value

    def test_cooperative_leader_and_child_termination(self):
        self.run_cancellation("cooperative")

    def test_cooperative_cancellation_preserves_cli_stderr_diagnostics(self):
        self.linux_only()
        original_which = shutil.which
        with TemporaryDirectory() as temporary:
            cli = Path(temporary) / "dataris"
            cli.write_text(
                f"#!{sys.executable}\nimport sys\n"
                "sys.stderr.write('synthetic CLI failure detail\\n')\n"
                "sys.exit(23)\n",
                encoding="utf-8",
            )
            cli.chmod(0o755)
            registered_dataset["shutil"].which = lambda _: str(cli)

            def cancellation_check():
                raise registered_dataset["OperationCancellationSignal"]()

            try:
                with self.assertRaises(
                    registered_dataset["OperationCancellationTerminated"]
                ) as raised:
                    registered_dataset["_run_cancellable_bronze_cli"]([], cancellation_check)
                self.assertIn("synthetic CLI failure detail", str(raised.exception))
                self.assertIn("exited 23", str(raised.exception))
            finally:
                registered_dataset["shutil"].which = original_which

    def test_leader_exits_first_resistant_child_escalates_repeatedly(self):
        self.run_cancellation("leader-first", 10)

    def test_descendant_in_separate_process_group_remains_in_session_boundary(self):
        self.run_cancellation("session-separated")

    def test_reparented_descendant_stays_in_owned_group_and_session(self):
        self.linux_only()
        process, child, leader_id, _ = spawn_tree("leader-first")
        self.children.append(child)
        os.kill(process.pid, signal.SIGTERM)
        process.wait(timeout=3)
        identity = wait_for_state(child, {"R", "S"})
        self.assertEqual((identity[2], identity[4]), (process.pid, process.pid))
        self.assertEqual(identity[1] > 0, True)

    def test_identity_mismatch_never_signals_process_group(self):
        self.linux_only()
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(10)"], start_new_session=True
        )
        identity = wait_for_state(process.pid, {"R", "S"})
        original_identity = registered_dataset["_linux_process_identity"]
        original_killpg = registered_dataset["os"].killpg
        calls = []
        registered_dataset["_linux_process_identity"] = lambda pid: (
            pid,
            identity[1] + 1,
            identity[2],
            identity[3],
            identity[4],
        )
        registered_dataset["os"].killpg = lambda *args: calls.append(args)
        try:
            with self.assertRaisesRegex(AirflowException, "identity changed"):
                registered_dataset["_signal_owned_process_group"](
                    process, identity[1], process.pid, signal.SIGTERM
                )
            self.assertFalse(calls)
        finally:
            registered_dataset["_linux_process_identity"] = original_identity
            registered_dataset["os"].killpg = original_killpg
            process.kill()
            process.wait(timeout=3)

    def test_zombies_are_not_live_members(self):
        self.linux_only()
        libc = ctypes.CDLL(None, use_errno=True)
        self.assertEqual(libc.prctl(36, 1, 0, 0, 0), 0)
        process = None
        child = None
        try:
            process, child, _, _ = spawn_tree("leader-first")
            os.kill(process.pid, signal.SIGTERM)
            process.wait(timeout=3)
            os.kill(child, 9)
            self.assertEqual(wait_for_state(child, {"Z", "X"})[3], "Z")
            stopped, members = registered_dataset["_wait_for_process_group_exit"](
                process.pid, process.pid, 1
            )
            self.assertTrue(stopped)
            self.assertTrue(all(member[3] in {"Z", "X"} for member in members))
        finally:
            if child is not None:
                with suppress(ChildProcessError):
                    os.waitpid(child, 0)
            libc.prctl(36, 0, 0, 0, 0)

    def test_uncertain_session_scan_keeps_cancellation_pending(self):
        self.linux_only()
        original_which = shutil.which
        original_mode = os.environ.get("SUPERVISION_MODE")
        original_child_file = os.environ.get("CHILD_PID_FILE")
        original = registered_dataset["_owned_process_group_members"]
        with TemporaryDirectory() as temporary:
            cli = Path(temporary) / "dataris"
            cli.write_text(f"#!{sys.executable}\n" + LEADER_SCRIPT, encoding="utf-8")
            cli.chmod(0o755)
            child_path = Path(temporary) / "child.pid"
            registered_dataset["shutil"].which = lambda _: str(cli)
            registered_dataset["_COOPERATIVE_CANCELLATION_SECONDS"] = 0.1
            registered_dataset["_FORCED_CANCELLATION_SECONDS"] = 0.2
            os.environ["SUPERVISION_MODE"] = "leader-first"
            os.environ["CHILD_PID_FILE"] = str(child_path)
            calls = 0

            def uncertain(group, session):
                nonlocal calls
                calls += 1
                if calls > 2:
                    raise OSError("procfs unavailable")
                return original(group, session)

            registered_dataset["_owned_process_group_members"] = uncertain
            checks = 0

            def cancel():
                nonlocal checks
                checks += 1
                if checks == 1:
                    raise registered_dataset["OperationCancellationSignal"]()

            try:
                with self.assertRaisesRegex(AirflowException, "SIGKILL|unconfirmed"):
                    registered_dataset["_run_cancellable_bronze_cli"]([], cancel)
                self.assertTrue(child_path.is_file())
            finally:
                child = int(child_path.read_text(encoding="ascii")) if child_path.exists() else None
                if child:
                    with suppress(ProcessLookupError):
                        os.kill(child, 9)
                registered_dataset["_owned_process_group_members"] = original
                registered_dataset["shutil"].which = original_which
                if original_mode is None:
                    os.environ.pop("SUPERVISION_MODE", None)
                else:
                    os.environ["SUPERVISION_MODE"] = original_mode
                if original_child_file is None:
                    os.environ.pop("CHILD_PID_FILE", None)
                else:
                    os.environ["CHILD_PID_FILE"] = original_child_file

    def test_output_draining_is_bounded(self):
        output = bytearray()
        registered_dataset["_CLI_OUTPUT_LIMIT"] = 1024
        reader = subprocess.Popen(
            [sys.executable, "-c", "print('x'*2000000)"], stdout=subprocess.PIPE
        )
        assert reader.stdout is not None
        registered_dataset["_drain_bounded"](reader.stdout, output)
        reader.wait(timeout=3)
        self.assertEqual(len(output), 1024)


if __name__ == "__main__":
    main(verbosity=2)
