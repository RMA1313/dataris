"""Process ownership identity and conservative liveness classification tests."""

import json
import subprocess
import sys
import time

import pytest

from dataris.execution_owner import (
    ProcessOwner,
    classify_execution,
    classify_process_owner,
    current_process_owner,
)


def test_current_process_is_active_and_changed_start_time_is_pid_reuse() -> None:
    owner = current_process_owner()
    assert classify_process_owner(owner) == "active"
    reused = ProcessOwner(owner.host_id, owner.boot_id, owner.pid, owner.process_started_at + 1)
    assert classify_process_owner(reused) == "terminated"
    assert classify_execution(owner, authoritative_attempt=False, running=True) == "superseded"
    assert (
        classify_execution(
            owner,
            authoritative_attempt=True,
            running=True,
            completed_evidence=True,
        )
        == "completed_unsettled"
    )
    assert (
        classify_execution(
            owner,
            authoritative_attempt=True,
            running=True,
            owner_authority_reachable=False,
        )
        == "unknown"
    )
    remote = ProcessOwner("elsewhere", owner.boot_id, owner.pid, owner.process_started_at)
    assert classify_process_owner(remote) == "unknown"
    prior_boot = ProcessOwner(owner.host_id, "prior-boot", owner.pid, owner.process_started_at)
    assert classify_process_owner(prior_boot) == "terminated"


def test_configured_process_host_identity_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATARIS_PROCESS_HOST_ID", "shared-verification-process-namespace")
    assert current_process_owner().host_id == "shared-verification-process-namespace"


def test_actual_terminated_process_is_detected() -> None:
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import json,time; from dataris.execution_owner import current_process_owner; "
                "print(json.dumps(current_process_owner().__dict__), flush=True); time.sleep(60)"
            ),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        owner = ProcessOwner(**json.loads(child.stdout.readline()))
        assert classify_process_owner(owner) == "active"
        child.terminate()
        child.wait(timeout=10)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and classify_process_owner(owner) == "active":
            time.sleep(0.02)
        assert classify_process_owner(owner) == "terminated"
        assert classify_execution(owner, authoritative_attempt=True, running=True) == (
            "confirmed_terminated"
        )
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=10)
