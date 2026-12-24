"""Configuration driven orchestration through the Dataris CLI boundary."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.providers.standard.operators.python import BranchPythonOperator, PythonOperator
from airflow.sdk import DAG
from airflow.sdk.api.datamodels._generated import TriggerRule
from airflow.sdk.exceptions import AirflowException

from dataris.execution_owner import current_process_owner


class OperationCancellationSignal(AirflowException):
    """Durable cancellation intent observed for the current attempt."""


class OperationCancellationTerminated(OperationCancellationSignal):
    """Cancellation was observed and the owned process group is confirmed stopped."""


_CLI_OUTPUT_LIMIT = 1024 * 1024
_COOPERATIVE_CANCELLATION_SECONDS = 5
_FORCED_CANCELLATION_SECONDS = 5


def _linux_process_identity(pid: int) -> tuple[int, int, int, str, int] | None:
    """Return exact PID start-time, process group, session and state from procfs."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    except (FileNotFoundError, ProcessLookupError):
        return None
    except OSError as error:
        raise ValueError(f"Could not inspect procfs identity for PID {pid}") from error
    closing_parenthesis = stat.rfind(")")
    if closing_parenthesis < 0 or stat[closing_parenthesis + 1 : closing_parenthesis + 2] != " ":
        raise ValueError(f"Malformed procfs stat record for PID {pid}")
    fields = stat[closing_parenthesis + 2 :].split()
    if len(fields) < 20 or len(fields[0]) != 1:
        raise ValueError(f"Incomplete procfs stat record for PID {pid}")
    return pid, int(fields[19]), int(fields[2]), fields[0], int(fields[3])


def _owned_process_group_members(
    process_group: int, session_id: int
) -> list[tuple[int, int, int, str, int]]:
    """Find exact process identities in the dedicated session."""
    members: list[tuple[int, int, int, str, int]] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            identity = _linux_process_identity(int(entry.name))
        except (ValueError, IndexError):
            raise
        if identity is None:
            continue
        pid, start_time, group_id, state, session = identity
        if session == session_id:
            members.append((pid, start_time, group_id, state, session))
    return members


def _signal_owned_process_group(
    process: subprocess.Popen[bytes],
    start_time: int,
    process_group: int,
    signal_number: int,
) -> None:
    """Signal only while the original leader still pins the isolated group identity."""
    identity = _linux_process_identity(process.pid)
    if identity is None:
        return
    pid, started, group_id, state, session_id = identity
    if (
        pid != process.pid
        or started != start_time
        or group_id != process_group
        or session_id != process_group
    ):
        raise AirflowException("Bronze process identity changed before cancellation signal")
    if state in {"Z", "X"}:
        return
    os.killpg(process_group, signal_number)


def _signal_owned_session_members(
    process_group: int,
    session_id: int,
    signal_number: int,
) -> None:
    """Signal exact live session members after verifying their current procfs identity."""
    for pid, started, group_id, state, session in _owned_process_group_members(
        process_group, session_id
    ):
        if state in {"Z", "X"}:
            continue
        current = _linux_process_identity(pid)
        if current is None:
            continue
        if current is None:
            continue
        if (current[0], current[1], current[2], current[4]) != (
            pid,
            started,
            group_id,
            session,
        ):
            raise AirflowException("Bronze descendant identity changed during cancellation")
        if current[3] in {"Z", "X"}:
            continue
        os.kill(pid, signal_number)


def _wait_for_process_group_exit(
    process_group: int, session_id: int, timeout: int
) -> tuple[bool, list[tuple[int, int, int, str, int]]]:
    """Wait boundedly until no process capable of further work remains in the session."""
    deadline = time.monotonic() + timeout
    stable_empty_scans = 0
    last_members: list[tuple[int, int, int, str, int]] = []
    while time.monotonic() < deadline:
        try:
            members = _owned_process_group_members(process_group, session_id)
        except (OSError, ValueError, IndexError):
            return False, last_members
        last_members = members
        if not any(state not in {"Z", "X"} for _, _, _, state, _ in members):
            stable_empty_scans += 1
            if stable_empty_scans == 2:
                return True, members
        else:
            stable_empty_scans = 0
        time.sleep(0.1)
    return False, last_members


def _drain_bounded(stream, output: bytearray) -> None:
    """Drain a child pipe while retaining only a bounded diagnostic/result prefix."""
    while chunk := stream.read(8192):
        remaining = _CLI_OUTPUT_LIMIT - len(output)
        if remaining > 0:
            output.extend(chunk[:remaining])


def _run_cancellable_bronze_cli(arguments: list[str], cancellation_check) -> dict[str, Any]:
    """Poll durable intent and stop the isolated CLI process group before returning."""
    executable = shutil.which("dataris")
    if executable is None:
        raise AirflowException("Dataris runtime CLI is unavailable")
    process = subprocess.Popen(  # noqa: S603
        [executable, *arguments, "--json"],  # noqa: S603
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    leader_identity = _linux_process_identity(process.pid)
    if (
        leader_identity is None
        or leader_identity[2] != process.pid
        or leader_identity[4] != process.pid
    ):
        process.kill()
        raise AirflowException("Could not establish isolated Bronze process identity")
    leader_start_time = leader_identity[1]
    process_group = process.pid
    session_id = process.pid
    if process.stdout is None or process.stderr is None:
        process.kill()
        raise AirflowException("Could not capture Dataris CLI output")
    stdout_bytes = bytearray()
    stderr_bytes = bytearray()
    stdout_thread = threading.Thread(
        target=_drain_bounded, args=(process.stdout, stdout_bytes), daemon=True
    )
    stderr_thread = threading.Thread(
        target=_drain_bounded, args=(process.stderr, stderr_bytes), daemon=True
    )
    stdout_thread.start()
    stderr_thread.start()
    cancellation_sent = False
    while True:
        try:
            process.wait(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            pass
        try:
            cancellation_check()
        except OperationCancellationSignal:
            cancellation_sent = True
            _signal_owned_process_group(process, leader_start_time, process_group, signal.SIGTERM)
            cooperative_deadline = time.monotonic() + _COOPERATIVE_CANCELLATION_SECONDS
            cancellation_members = [
                (process.pid, leader_start_time, process_group, "?", session_id)
            ]
            while time.monotonic() < cooperative_deadline:
                try:
                    cancellation_members = _owned_process_group_members(process_group, session_id)
                except (OSError, ValueError, IndexError):
                    cancellation_members = [
                        (process.pid, leader_start_time, process_group, "?", session_id)
                    ]
                if not any(state not in {"Z", "X"} for _, _, _, state, _ in cancellation_members):
                    break
                process.poll()
                time.sleep(0.1)
            else:
                try:
                    _signal_owned_session_members(process_group, session_id, signal.SIGKILL)
                except (OSError, ValueError, IndexError) as error:
                    raise AirflowException(
                        "Bronze process session identity is unconfirmed during escalation"
                    ) from error
                escalation_deadline = time.monotonic() + _FORCED_CANCELLATION_SECONDS
                escalation_members = cancellation_members
                while time.monotonic() < escalation_deadline:
                    try:
                        escalation_members = _owned_process_group_members(process_group, session_id)
                    except (OSError, ValueError, IndexError):
                        escalation_members = [
                            (process.pid, leader_start_time, process_group, "?", session_id)
                        ]
                    if not any(state not in {"Z", "X"} for _, _, _, state, _ in escalation_members):
                        break
                    process.poll()
                    time.sleep(0.1)
                else:
                    raise AirflowException(
                        "Owned Bronze process session did not exit after SIGKILL: "
                        f"{escalation_members}"
                    )
            try:
                process.wait(timeout=_FORCED_CANCELLATION_SECONDS)
            except subprocess.TimeoutExpired as error:
                raise AirflowException("Owned Bronze CLI did not exit after termination") from error
            group_stopped, group_members = _wait_for_process_group_exit(
                process_group, session_id, 5
            )
            if not group_stopped:
                raise AirflowException(
                    "Bronze process group has a live or unconfirmed member after cancellation: "
                    f"{group_members}"
                ) from None
            break
    if not cancellation_sent and process.returncode:
        try:
            cancellation_check()
        except OperationCancellationSignal as error:
            group_stopped, group_members = _wait_for_process_group_exit(
                process_group, session_id, _FORCED_CANCELLATION_SECONDS
            )
            if not group_stopped:
                raise AirflowException(
                    "Bronze CLI exited during pending cancellation but its process group "
                    f"did not stop: {group_members}"
                ) from error
            cancellation_sent = True
    stdout_thread.join(timeout=5)
    stderr_thread.join(timeout=5)
    if stdout_thread.is_alive() or stderr_thread.is_alive():
        raise AirflowException("Could not finish draining the owned Bronze CLI output")
    process.stdout.close()
    process.stderr.close()
    stdout = stdout_bytes.decode("utf-8", errors="replace")
    stderr = stderr_bytes.decode("utf-8", errors="replace")
    del stderr_bytes
    if len(stdout_bytes) == _CLI_OUTPUT_LIMIT:
        raise AirflowException("Dataris command output exceeded the 1 MiB verification bound")
    if cancellation_sent:
        detail = stderr.strip()
        if len(detail) > 4000:
            detail = detail[-4000:]
        message = (
            "Application operation cancellation was confirmed; owned process group is empty; "
            f"CLI exit code {process.returncode}"
        )
        if process.returncode not in (0, -signal.SIGTERM, -signal.SIGKILL):
            message += f"; Dataris CLI exited {process.returncode}"
        if detail:
            message += f"; CLI stderr: {detail}"
        raise OperationCancellationTerminated(message)
    if process.returncode:
        detail = stderr.strip()
        if len(detail) > 4000:
            detail = detail[-4000:]
        message = f"Dataris command failed ({process.returncode})."
        if detail:
            message += f" CLI stderr: {detail}"
        raise AirflowException(message)
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as error:
        raise AirflowException("Dataris returned invalid JSON") from error


def _configuration() -> dict[str, Any]:
    path = Path(os.environ.get("DATARIS_WORKFLOW_CONFIG", "/opt/airflow/config/workflow.json"))
    document = json.loads(path.read_text(encoding="utf-8"))
    return document


def _run_cli(*arguments: str) -> dict[str, Any]:
    command = ["dataris", *arguments, "--json"]
    process = subprocess.run(command, check=False, capture_output=True, text=True, timeout=1800)  # noqa: S603
    if process.returncode:
        raise AirflowException(f"Dataris command failed ({process.returncode}).")
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError as error:
        raise AirflowException("Dataris returned invalid JSON") from error
    return result


def _run_quality_cli(*arguments: str) -> dict[str, Any]:
    command = ["dataris", *arguments, "--json"]
    process = subprocess.run(command, check=False, capture_output=True, text=True, timeout=1800)  # noqa: S603
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError as error:
        raise AirflowException("Dataris quality command returned invalid JSON") from error
    if process.returncode not in {0, 2}:
        raise AirflowException("Dataris quality assessment could not be persisted")
    return result


def _run_acceptance_cli(*arguments: str) -> dict[str, Any]:
    command = ["dataris", *arguments, "--json"]
    process = subprocess.run(command, check=False, capture_output=True, text=True, timeout=1800)  # noqa: S603
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError as error:
        raise AirflowException("Dataris acceptance command returned invalid JSON") from error
    if process.returncode not in {0, 2}:
        raise AirflowException("Dataris acceptance decision could not be persisted")
    return result


def _workflow_configuration(context: dict[str, Any]) -> dict[str, Any]:
    return context.get("workflow_settings", settings)


def run_gold_integration(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    config = _workflow_configuration({**context, "workflow_settings": workflow_settings})
    result = _run_cli(
        "gold",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "integrate",
        "--configuration",
        config["gold_config"],
        "--output-storage-id",
        config["output_storage_id"],
    )
    if result.get("status") != "succeeded" or not result.get("asset_id"):
        raise AirflowException("Gold integration did not produce a registered output")
    return result


def assess_gold_quality(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    config = workflow_settings
    integrated = context["ti"].xcom_pull(task_ids="gold_integration")
    result = _run_quality_cli(
        "gold",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "quality",
        integrated["asset_id"],
        "--configuration",
        config["gold_quality_config"],
        "--evidence-storage-id",
        config["evidence_storage_id"],
        "--integration-execution-id",
        integrated["execution_id"],
        "--integration-configuration",
        config["gold_config"],
    )
    required = {
        item["rule_ref"] for item in _read_json(config["gold_quality_config"]).get("rules", [])
    }
    actual = {item.get("rule_ref") for item in result.get("assessments", [])}
    if not required.issubset(actual):
        raise AirflowException("Gold quality evidence does not cover every configured requirement")
    if result.get("result") != "pass":
        raise AirflowException("Gold quality requirements are not all passing")
    return result


def accept_gold(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    config = workflow_settings
    integrated = context["ti"].xcom_pull(task_ids="gold_integration")
    quality = context["ti"].xcom_pull(task_ids="gold_quality")
    result = _run_acceptance_cli(
        "acceptance",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "evaluate",
        integrated["asset_id"],
        integrated["execution_id"],
        "--quality-evidence-id",
        quality["assessment_asset_id"],
        "--policy",
        config["gold_acceptance_policy"],
    )
    if result.get("decision") != "accepted":
        raise AirflowException("Gold acceptance decision is blocked or rejected")
    return result


def register_gold_product(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    integrated = context["ti"].xcom_pull(task_ids="gold_integration")
    acceptance = context["ti"].xcom_pull(task_ids="gold_acceptance")
    product = _read_json(workflow_settings["product_config"])
    if workflow_settings.get("delivery_restriction"):
        product["delivery_policy"] = {
            "status": "restricted",
            "reason": workflow_settings["delivery_restriction"],
        }
        temporary_directory = tempfile.TemporaryDirectory(prefix="dataris-gold-product-")
        product_path = Path(temporary_directory.name) / "product.json"
        product_path.write_text(json.dumps(product), encoding="utf-8")
    else:
        temporary_directory = None
        product_path = Path(workflow_settings["product_config"])
    try:
        result = _run_cli(
            "product",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "register",
            "--configuration",
            str(product_path),
            "--asset-id",
            integrated["asset_id"],
            "--acceptance-id",
            acceptance["acceptance_id"],
        )
    finally:
        if temporary_directory:
            temporary_directory.cleanup()
    return result


def package_gold_product(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    integrated = context["ti"].xcom_pull(task_ids="gold_integration")
    product = context["ti"].xcom_pull(task_ids="register_product")
    subject = {
        "kind": "data_product",
        "id": product["product_ref"],
        "version": product["version"],
        "layer": "Gold",
        "acceptance_ref": product["acceptance_id"],
    }
    with tempfile.TemporaryDirectory(prefix="dataris-gold-package-") as directory:
        subject_path = Path(directory) / "subject.json"
        subject_path.write_text(json.dumps(subject), encoding="utf-8")
        result = _run_cli(
            "package",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "build",
            "--project-id",
            workflow_settings["project_id"],
            "--subject",
            str(subject_path),
            "--asset-id",
            integrated["asset_id"],
            "--destination-root",
            workflow_settings.get("package_root", "/var/lib/dataris/packages"),
        )
    if result.get("validation", {}).get("valid") is not True:
        raise AirflowException("Registered Gold product package did not validate")
    return {"package_id": result["package_id"], "validation": result["validation"]}


def publish_gold_product(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    product = context["ti"].xcom_pull(task_ids="register_product")
    package = context["ti"].xcom_pull(task_ids="package_product")
    policy = product.get("delivery_policy") or {}
    destination_id = workflow_settings.get("destination_id")
    if policy.get("status") != "permitted" or not destination_id:
        return {
            "status": "restricted",
            "destination_id": destination_id,
            "reason": policy.get("reason") or workflow_settings.get("delivery_restriction"),
        }
    subject = {
        "kind": "data_product",
        "id": product["product_ref"],
        "version": product["version"],
        "layer": "Gold",
        "acceptance_ref": product["acceptance_id"],
    }
    with tempfile.TemporaryDirectory(prefix="dataris-gold-delivery-") as directory:
        subject_path = Path(directory) / "subject.json"
        subject_path.write_text(json.dumps(subject), encoding="utf-8")
        result = _run_cli(
            "delivery",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "publish",
            package["package_id"],
            destination_id,
            "--subject",
            str(subject_path),
        )
    if result.get("outcome") not in {"succeeded", "no_change"}:
        raise AirflowException("Dataris did not confirm Gold product publication")
    return {"publication_id": result["publication_id"], "status": result["outcome"]}


def retrieve_gold_product(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    product = _read_json(workflow_settings["product_config"])
    versions = _run_cli(
        "product",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "show",
        product["product_ref"],
    )
    if not versions:
        raise AirflowException("Registered Gold product has no retrievable versions")
    registered = context["ti"].xcom_pull(task_ids="register_product")
    package = context["ti"].xcom_pull(task_ids="package_product")
    package_record = _run_cli(
        "package",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "inspect",
        package["package_id"],
    )
    delivery = context["ti"].xcom_pull(task_ids="publish_product")
    publication = {"status": "restricted", "reason": delivery.get("reason")}
    if delivery.get("publication_id"):
        publication = _run_cli(
            "delivery",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "show",
            delivery["publication_id"],
        ).get("publication", {})
        if publication.get("status") != "complete":
            raise AirflowException("Gold publication retrieval is not complete")
    return {
        "product_ref": product["product_ref"],
        "version": registered["version"],
        "versions": versions,
        "package": package_record,
        "publication": publication,
    }


def _read_json(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _delivery_only(context: dict[str, Any]) -> bool:
    run_configuration = context["dag_run"].conf or {}
    workflow = _workflow_configuration(context)
    return bool(run_configuration.get("delivery_only", workflow.get("delivery_only", False)))


def choose_path(workflow_settings: dict[str, Any], **context: Any) -> str:
    context["workflow_settings"] = workflow_settings
    if _delivery_only(context):
        return "resolve_package"
    return "resolve_asset"


def verify_asset(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    resolved = context["ti"].xcom_pull(task_ids="resolve_asset")
    asset_id = resolved["asset_id"]
    location_id = resolved["location_id"]
    asset = _run_cli(
        "storage", "--database-config", os.environ["DATARIS_DATABASE_CONFIG"], "show", asset_id
    )
    locations = asset.get("locations", [])
    selected = next((item for item in locations if str(item.get("id")) == location_id), None)
    if selected is None:
        raise AirflowException("Configured location is not registered for the selected asset")
    result = _run_cli(
        "storage",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "verify",
        location_id,
    )
    if result.get("integrity_status") != "verified":
        raise AirflowException("Registered source integrity verification failed")
    return {"location_id": location_id, "status": result["integrity_status"]}


def process_asset(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    config = _workflow_configuration(context)
    if _delivery_only(context):
        package_id = context["ti"].xcom_pull(task_ids="resolve_package")["package_id"]
        return {"package_id": package_id, "delivery_only": True}
    asset_id = context["ti"].xcom_pull(task_ids="resolve_asset")["asset_id"]
    silver_configuration = config.get("silver_config")
    if silver_configuration:
        silver = _read_json(silver_configuration)
        result = _run_cli(
            "silver",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "run",
            asset_id,
            "--configuration",
            silver_configuration,
            "--output-storage-id",
            config["evidence_storage_id"],
        )
        payload = result.get("result", {})
        if result.get("status") != "succeeded" or not result.get("output_asset_id"):
            raise AirflowException("Silver transformation did not produce a registered asset")
        evidence = result.get("evidence_artifacts", [])
        return {
            "execution_id": str(result["execution_id"]),
            "asset_id": str(result["output_asset_id"]),
            "source_asset_id": asset_id,
            "evidence_asset_ids": [str(item["asset_id"]) for item in evidence],
            "configuration_kind": silver["kind"],
        }
    bronze_config_path = config.get("bronze_config", os.environ["DATARIS_BRONZE_CONFIG"])
    result = _run_cli(
        "bronze",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "run",
        asset_id,
        "--configuration",
        bronze_config_path,
        "--evidence-storage-id",
        config["evidence_storage_id"],
    )
    payload = result.get("result", {})
    bronze_configuration = _read_json(bronze_config_path)
    expected_rules = {rule["rule_ref"] for rule in bronze_configuration.get("rules", [])}
    assessments = payload.get("quality_assessments", [])
    if (
        result.get("status") != "succeeded"
        or any(
            item.get("execution") != "succeeded" or item.get("result") != "pass"
            for item in assessments
        )
        or {item.get("rule_ref") for item in assessments} != expected_rules
    ):
        raise AirflowException("Processing succeeded without explicit passing quality evidence")
    evidence = result.get("evidence_artifacts", [])
    if not evidence:
        raise AirflowException("Processing succeeded without a registered evidence asset")
    return {
        "execution_id": str(result["execution_id"]),
        "asset_id": asset_id,
        "evidence_asset_ids": [str(item["asset_id"]) for item in evidence],
    }


def assess_silver_quality(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    config = _workflow_configuration(context)
    if not config.get("silver_config"):
        return {"result": "not_applicable"}
    processed = context["ti"].xcom_pull(task_ids="process")
    quality_config = config.get("silver_quality_config")
    if not quality_config:
        raise AirflowException("Silver workflow requires explicit quality configuration")
    quality = _read_json(quality_config)
    result = _run_quality_cli(
        "silver",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "quality",
        processed["asset_id"],
        "--configuration",
        quality_config,
        "--evidence-storage-id",
        config["evidence_storage_id"],
    )
    expected = {rule["rule_ref"] for rule in quality.get("rules", [])}
    if quality.get("input_record_count") is not None:
        expected.add("dataris:record-reconciliation")
    assessments = result.get("assessments", [])
    actual = {item.get("rule_ref") for item in assessments}
    if not expected.issubset(actual):
        raise AirflowException("Silver quality result is failing or unknown")
    if any(not isinstance(item, dict) for item in assessments):
        raise AirflowException("Silver quality evidence contains malformed assessments")
    result["evidence_asset_ids"] = [result["assessment_asset_id"]]
    result["input_asset_id"] = processed.get("source_asset_id")
    result["transformation_execution_id"] = processed.get("execution_id")
    result["transformation_evidence_asset_ids"] = processed.get("evidence_asset_ids", [])
    return result


def build_package(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    config = _workflow_configuration(context)
    if not config.get("destination_id"):
        return {"package_id": None, "publication": "not_configured"}
    if _delivery_only(context):
        package = context["ti"].xcom_pull(task_ids="resolve_package")
        return package
    processed = context["ti"].xcom_pull(task_ids="process")
    if not processed or not processed.get("asset_id") or not processed.get("evidence_asset_ids"):
        raise AirflowException("Packaging requires the processed asset and registered evidence IDs")
    quality = context["ti"].xcom_pull(task_ids="assess_silver_quality")
    acceptance = (
        context["ti"].xcom_pull(task_ids="accept_silver") if config.get("silver_config") else None
    )
    if config.get("silver_config") and (not acceptance or acceptance.get("decision") != "accepted"):
        raise AirflowException("Accepted Silver packaging requires an accepted persisted decision")
    quality_evidence = quality.get("evidence_asset_ids", []) if quality else []
    asset_ids = list(
        dict.fromkeys([processed["asset_id"], *processed["evidence_asset_ids"], *quality_evidence])
    )
    subject_path = config.get("subject_config", os.environ["DATARIS_SUBJECT_CONFIG"])
    temporary_directory = None
    if acceptance:
        subject = _read_json(subject_path)
        subject.update(
            {
                "id": config["dataset_id"],
                "version": f"sha256:{acceptance['subject']['version'].removeprefix('sha256:')}",
                "layer": "Silver",
                "acceptance_ref": acceptance["acceptance_id"],
            }
        )
        temporary_directory = tempfile.TemporaryDirectory(prefix="dataris-silver-package-")
        subject_path = str(Path(temporary_directory.name) / "subject.json")
        Path(subject_path).write_text(json.dumps(subject), encoding="utf-8")
    try:
        result = _run_cli(
            "package",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "build",
            "--project-id",
            config["project_id"],
            "--subject",
            subject_path,
            *[argument for asset_id in asset_ids for argument in ("--asset-id", asset_id)],
            "--destination-root",
            os.environ["DATARIS_PACKAGE_ROOT"],
        )
    finally:
        if temporary_directory:
            temporary_directory.cleanup()
    return {"package_id": str(result["package_id"]), "fingerprint": result["fingerprint"]}


def accept_silver(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    config = _workflow_configuration(context)
    processed = context["ti"].xcom_pull(task_ids="process")
    quality = context["ti"].xcom_pull(task_ids="assess_silver_quality")
    policy_path = config.get("silver_acceptance_policy")
    if not policy_path or not quality or not quality.get("assessment_asset_id"):
        raise AirflowException(
            "Silver acceptance requires explicit policy and persisted quality evidence"
        )
    result = _run_acceptance_cli(
        "acceptance",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "evaluate",
        processed["asset_id"],
        processed["execution_id"],
        "--quality-evidence-id",
        quality["assessment_asset_id"],
        "--policy",
        policy_path,
    )
    if result.get("decision") != "accepted":
        raise AirflowException("Silver acceptance decision is blocked or rejected")
    return result


def resolve_package(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    run_configuration = context["dag_run"].conf or {}
    config = _workflow_configuration(context)
    package_id = (
        run_configuration.get("package_id")
        or config.get("package_id")
        or os.environ.get("DATARIS_PACKAGE_ID")
    )
    if not package_id:
        raise AirflowException("Delivery-only runs require DATARIS_PACKAGE_ID")
    result = _run_cli(
        "package", "--database-config", os.environ["DATARIS_DATABASE_CONFIG"], "inspect", package_id
    )
    if result.get("observed_validation", {}).get("valid") is not True:
        raise AirflowException("Registered package fixity validation failed")
    return {"package_id": package_id}


def resolve_asset(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    config = _workflow_configuration(context)
    acquisition = config.get("acquisition")
    if not acquisition:
        return {"asset_id": config["asset_id"], "location_id": config["location_id"]}
    result = _run_cli(
        "storage",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "acquire",
        acquisition["distribution_id"],
        "--storage-id",
        acquisition["storage_id"],
        "--max-bytes",
        str(
            acquisition.get(
                "max_bytes", os.environ.get("DATARIS_MAX_ACQUISITION_BYTES", "100000000")
            )
        ),
    )
    if not all(result.get(key) for key in ("asset_id", "location_id", "acquisition_id")):
        raise AirflowException("Acquisition returned incomplete asset identifiers")
    if str(result.get("dataset_id")) != str(config["dataset_id"]):
        raise AirflowException("Acquired dataset does not match the configured pilot dataset")
    return {
        "asset_id": str(result["asset_id"]),
        "location_id": str(result["location_id"]),
        "acquisition_id": str(result["acquisition_id"]),
        "dataset_id": str(result["dataset_id"]),
    }


def publish(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    config = _workflow_configuration(context)
    package_id = context["ti"].xcom_pull(task_ids="package")["package_id"]
    acceptance = (
        context["ti"].xcom_pull(task_ids="accept_silver") if config.get("silver_config") else None
    )
    subject_path = config.get("subject_config", os.environ["DATARIS_SUBJECT_CONFIG"])
    temporary_directory = None
    if acceptance:
        subject = _read_json(subject_path)
        subject.update(
            {
                "id": config["dataset_id"],
                "version": f"sha256:{acceptance['subject']['version'].removeprefix('sha256:')}",
                "layer": "Silver",
                "acceptance_ref": acceptance["acceptance_id"],
            }
        )
        temporary_directory = tempfile.TemporaryDirectory(prefix="dataris-silver-publish-")
        subject_path = str(Path(temporary_directory.name) / "subject.json")
        Path(subject_path).write_text(json.dumps(subject), encoding="utf-8")
    try:
        result = _run_cli(
            "delivery",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "publish",
            package_id,
            config["destination_id"],
            "--subject",
            subject_path,
        )
    finally:
        if temporary_directory:
            temporary_directory.cleanup()
    if result.get("outcome") not in {"succeeded", "no_change"}:
        raise AirflowException("Dataris did not confirm publication")
    return {"publication_id": str(result["publication_id"]), "outcome": result["outcome"]}


def retrieve_publication(workflow_settings: dict[str, Any], **context: Any) -> dict[str, Any]:
    context["workflow_settings"] = workflow_settings
    published = context["ti"].xcom_pull(task_ids="publish")
    publication_id = published["publication_id"]
    result = _run_cli(
        "delivery",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "show",
        publication_id,
    )
    publication = result.get("publication", {})
    if publication.get("status") != "complete":
        raise AirflowException("Publication retrieval is not complete")
    return {"publication_id": publication_id, "status": publication["status"]}


def execute_application_bronze(**context: Any) -> dict[str, Any]:
    """Resolve a persisted submission and execute only its validated Bronze request."""
    import shutil
    import sys
    from pathlib import Path

    cli = shutil.which("dataris")
    if cli is None:
        raise AirflowException("Dataris runtime CLI is unavailable")
    runtime_packages = Path(cli).resolve().parents[1] / "lib" / "python3.12" / "site-packages"
    if not runtime_packages.is_dir():
        raise AirflowException("Dataris runtime package directory is unavailable")
    sys.path.insert(0, str(runtime_packages))
    from sqlalchemy import or_, select, update

    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.registry import (
        application_operation_checkpoints,
        application_operations,
        assets,
        processing_executions,
        project_storage_locations,
        project_storage_policies,
        project_storage_reservations,
        storage_roots,
    )

    dag_run = context["dag_run"]
    operation_id = dag_run.conf.get("operation_id")
    if not isinstance(operation_id, str) or len(operation_id) != 36:
        raise AirflowException("Application operation identity is invalid")
    attempt = dag_run.conf.get("attempt")
    if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 1:
        raise AirflowException("Application attempt identity is invalid")
    expected_run_id = f"dataris_{UUID(operation_id).hex}_attempt_{attempt}"
    if dag_run.run_id != expected_run_id:
        raise AirflowException("Airflow run identity does not match the application attempt")
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )

    def check_cancellation() -> None:
        with database.connect() as connection:
            state = connection.execute(
                select(
                    application_operations.c.status,
                    application_operations.c.attempt,
                    application_operations.c.cancellation_requested_at,
                ).where(application_operations.c.id == operation_id)
            ).one_or_none()
        if state is None or state.status != "running" or state.attempt != attempt:
            raise AirflowException("Application operation cancellation or ownership change")
        if state.cancellation_requested_at is not None:
            raise OperationCancellationSignal("Application operation cancellation was requested")

    execution_claimed = False
    output_ids: list[str] = []
    try:
        with database.begin() as connection:
            operation = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if (
                operation is None
                or operation["kind"] != "bronze"
                or operation["status"] not in {"queued", "running"}
                or not (
                    int(operation["attempt"]) + 1 == attempt
                    or (operation["status"] == "running" and int(operation["attempt"]) == attempt)
                )
            ):
                raise AirflowException("Application operation is unavailable")
            output = connection.execute(
                select(project_storage_policies.c.storage_id)
                .join(storage_roots, storage_roots.c.id == project_storage_policies.c.storage_id)
                .join(
                    project_storage_locations,
                    (
                        project_storage_locations.c.project_id
                        == project_storage_policies.c.project_id
                    )
                    & (
                        project_storage_locations.c.storage_id
                        == project_storage_policies.c.storage_id
                    ),
                )
                .where(
                    project_storage_policies.c.project_id == operation["project_id"],
                    project_storage_policies.c.purpose == "bronze_outputs",
                    storage_roots.c.role == "derived_outputs",
                    storage_roots.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            if output != operation["output_storage_id"]:
                raise AirflowException("Application storage policy changed")
            authorized = connection.execute(
                select(application_operations.c.id)
                .select_from(
                    application_operations.join(
                        __import__("dataris.registry", fromlist=["assets"]).assets,
                        application_operations.c.input_asset_id
                        == __import__("dataris.registry", fromlist=["assets"]).assets.c.id,
                    )
                )
                .where(
                    application_operations.c.id == operation["id"],
                    __import__("dataris.registry", fromlist=["assets"]).assets.c.state
                    == "finalized",
                    __import__("dataris.registry", fromlist=["assets"]).assets.c.role == "original",
                )
            ).scalar_one_or_none()
            if authorized is None:
                raise AirflowException(
                    "Application input is no longer a registered finalized asset"
                )
            process_owner = current_process_owner()
            if operation["status"] == "queued":
                connection.execute(
                    update(application_operations)
                    .where(
                        application_operations.c.id == operation["id"],
                        application_operations.c.status == "queued",
                        application_operations.c.attempt == int(operation["attempt"]),
                    )
                    .values(
                        status="running",
                        owner_host=process_owner.host_id,
                        owner_boot_id=process_owner.boot_id,
                        owner_pid=process_owner.pid,
                        owner_started_at=process_owner.process_started_at,
                        attempt=attempt,
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
            else:
                from dataris.execution_owner import ProcessOwner, classify_process_owner

                previous_owner = ProcessOwner(
                    operation["owner_host"],
                    operation["owner_boot_id"],
                    operation["owner_pid"],
                    operation["owner_started_at"],
                )
                if classify_process_owner(previous_owner) != "terminated":
                    raise AirflowException("Previous Bronze owner is still active or unknown")
                claimed = connection.execute(
                    update(application_operations)
                    .where(
                        application_operations.c.id == operation["id"],
                        application_operations.c.status == "running",
                        application_operations.c.attempt == attempt,
                        application_operations.c.owner_pid == operation["owner_pid"],
                        application_operations.c.owner_started_at == operation["owner_started_at"],
                    )
                    .values(
                        owner_host=process_owner.host_id,
                        owner_boot_id=process_owner.boot_id,
                        owner_pid=process_owner.pid,
                        owner_started_at=process_owner.process_started_at,
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
                if claimed.rowcount != 1:
                    raise AirflowException("Previous Bronze owner changed during recovery claim")
            asset_id = operation["input_asset_id"]
            output_id = operation["output_storage_id"]
            previous_checkpoint = (
                connection.execute(
                    select(application_operation_checkpoints)
                    .where(application_operation_checkpoints.c.operation_id == operation_id)
                    .order_by(
                        application_operation_checkpoints.c.attempt.desc(),
                        application_operation_checkpoints.c.checkpointed_at.desc(),
                    )
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            checkpoint_execution_id = (
                previous_checkpoint["execution_id"]
                if previous_checkpoint is not None
                and previous_checkpoint["resume_eligible"]
                and previous_checkpoint["input_asset_id"] == asset_id
                else None
            )
        execution_claimed = True
        check_cancellation()
        cli_arguments = [
            "bronze",
            "--database-config",
            os.environ["DATARIS_DATABASE_CONFIG"],
            "run",
            str(asset_id),
            "--configuration",
            os.environ["DATARIS_BRONZE_CONFIG"],
            "--evidence-storage-id",
            str(output_id),
            "--operation-id",
            str(operation_id),
            "--operation-attempt",
            str(attempt),
        ]
        if checkpoint_execution_id is not None:
            cli_arguments.extend(["--checkpoint-execution-id", str(checkpoint_execution_id)])
        result = _run_cancellable_bronze_cli(cli_arguments, check_cancellation)
        if result.get("status") != "succeeded":
            raise AirflowException("Bronze processing did not succeed")
        evidence = result.get("evidence_artifacts", [])
        output_ids = [str(item["asset_id"]) for item in evidence if item.get("asset_id")]
        if not output_ids:
            raise AirflowException("Bronze processing produced no registered output evidence")
        with database.begin() as connection:
            owner = (
                connection.execute(
                    select(
                        application_operations.c.status,
                        application_operations.c.attempt,
                        application_operations.c.cancellation_requested_at,
                    )
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if owner is None or owner["status"] != "running" or owner["attempt"] != attempt:
                raise AirflowException("Application attempt ownership was transferred")
            if owner["cancellation_requested_at"] is not None:
                raise AirflowException("Application operation cancellation was requested")
            attempt_number = int(owner["attempt"])
            execution = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.id == result["execution_id"],
                        processing_executions.c.asset_id == asset_id,
                        processing_executions.c.status == "succeeded",
                    )
                )
                .mappings()
                .one_or_none()
            )
            input_record = (
                connection.execute(
                    select(assets.c.integrity, assets.c.byte_size, assets.c.state).where(
                        assets.c.id == asset_id
                    )
                )
                .mappings()
                .one_or_none()
            )
            if (
                execution is None
                or input_record is None
                or input_record["integrity"].get("observed_sha256") is None
                or input_record["integrity"].get("status") != "verified"
                or input_record["state"] != "finalized"
                or execution["evidence_refs"] != evidence
            ):
                raise AirflowException("Bronze checkpoint evidence could not be verified")
            output_rows = (
                connection.execute(
                    select(assets.c.id, assets.c.state, assets.c.integrity).where(
                        assets.c.id.in_(output_ids)
                    )
                )
                .mappings()
                .all()
            )
            outputs_by_id = {str(item["id"]): item for item in output_rows}
            if len(outputs_by_id) != len(output_ids) or any(
                outputs_by_id.get(item["asset_id"]) is None
                or outputs_by_id[item["asset_id"]]["state"] != "finalized"
                or outputs_by_id[item["asset_id"]]["integrity"].get("status") != "verified"
                or outputs_by_id[item["asset_id"]]["integrity"].get("observed_sha256")
                != item.get("sha256")
                for item in evidence
            ):
                raise AirflowException("Bronze checkpoint output integrity could not be verified")
            verified_stage = "verified_processing_execution"
            checkpoint_values = {
                "id": __import__("uuid").uuid4(),
                "operation_id": operation_id,
                "attempt": attempt_number,
                "execution_id": result["execution_id"],
                "stage": verified_stage,
                "input_asset_id": asset_id,
                "input_sha256": input_record["integrity"]["observed_sha256"],
                "configuration_identity": execution["configuration_identity"],
                "fingerprint": execution["fingerprint"],
                "committed_progress": {
                    "stages": execution["stage_outcomes"],
                    "status": execution["status"],
                    "processing_reused": bool(result.get("reused", False)),
                },
                "verified_outputs": evidence,
                "resume_eligible": bool(evidence),
                "diagnostics": {},
                "version": 1,
            }
            connection.execute(
                update(application_operation_checkpoints)
                .where(
                    application_operation_checkpoints.c.operation_id == operation_id,
                    or_(
                        application_operation_checkpoints.c.input_asset_id
                        != checkpoint_values["input_asset_id"],
                        application_operation_checkpoints.c.input_sha256
                        != checkpoint_values["input_sha256"],
                        application_operation_checkpoints.c.configuration_identity
                        != checkpoint_values["configuration_identity"],
                        application_operation_checkpoints.c.fingerprint
                        != checkpoint_values["fingerprint"],
                        application_operation_checkpoints.c.execution_id
                        != checkpoint_values["execution_id"],
                    ),
                )
                .values(
                    resume_eligible=False,
                    diagnostics={"reason": "previous_checkpoint_not_reused_or_identity_changed"},
                )
            )
            connection.execute(
                application_operation_checkpoints.insert().values(**checkpoint_values)
            )
        if (
            os.environ.get("DATARIS_TEST_FAILURE_INJECTION_ENABLED") == "1"
            and os.environ.get("DATARIS_TEST_FAIL_AFTER_CHECKPOINT_OPERATION_ID") == operation_id
        ):
            raise AirflowException("Test-only interruption after verified checkpoint persistence")
        from dataris.bronze_operations import settle_bronze_operation

        with database.begin() as connection:
            settled = settle_bronze_operation(
                connection,
                operation_id=UUID(operation_id),
                attempt=attempt_number,
                execution_id=UUID(str(result["execution_id"])),
                output_ids=output_ids,
                evidence=evidence,
            )
        return {
            "operation_id": operation_id,
            "execution_id": str(result["execution_id"]),
            "output_asset_ids": output_ids,
            "already_settled": not settled,
        }
    except Exception as error:
        termination_confirmed = isinstance(error, OperationCancellationTerminated)
        with database.begin() as connection:
            current = (
                connection.execute(
                    select(
                        application_operations.c.status,
                        application_operations.c.attempt,
                        application_operations.c.cancellation_requested_at,
                    )
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            eligible_failure = current is not None and (
                (
                    execution_claimed
                    and current["status"] == "running"
                    and current["attempt"] == attempt
                )
                or (
                    not execution_claimed
                    and current["status"] == "queued"
                    and current["attempt"] + 1 == attempt
                )
            )
            cancellation = (
                eligible_failure
                and termination_confirmed
                and current is not None
                and current["cancellation_requested_at"] is not None
            )
            if eligible_failure:
                if cancellation:
                    cancelled_execution = connection.execute(
                        update(processing_executions)
                        .where(
                            processing_executions.c.application_operation_id == operation_id,
                            processing_executions.c.application_attempt == attempt,
                            processing_executions.c.status == "running",
                        )
                        .values(
                            status="cancelled",
                            stage_outcomes={"cancellation": {"outcome": "confirmed"}},
                            result={
                                "outcome": "cancelled",
                                "termination": "SIGTERM_then_SIGKILL",
                                "boundary": "supervised_process_session",
                            },
                            completed_at=__import__("sqlalchemy").func.now(),
                        )
                    )
                    if cancelled_execution.rowcount != 1:
                        raise AirflowException(
                            "Confirmed cancellation could not terminalize its processing execution"
                        ) from error
                    connection.execute(
                        update(project_storage_reservations)
                        .where(
                            project_storage_reservations.c.operation_id == str(operation_id),
                            project_storage_reservations.c.purpose == "bronze_outputs",
                            project_storage_reservations.c.state == "active",
                        )
                        .values(
                            state="released",
                            actual_bytes=None,
                            asset_id=None,
                            updated_at=__import__("sqlalchemy").func.now(),
                        )
                    )
                    connection.execute(
                        update(application_operations)
                        .where(
                            application_operations.c.id == operation_id,
                            application_operations.c.status == "running",
                            application_operations.c.attempt == attempt,
                            application_operations.c.cancellation_requested_at.is_not(None),
                        )
                        .values(status="cancelled", updated_at=__import__("sqlalchemy").func.now())
                    )
                elif current is not None and current["cancellation_requested_at"] is None:
                    checkpoint_exists = connection.execute(
                        select(application_operation_checkpoints.c.id)
                        .where(application_operation_checkpoints.c.operation_id == operation_id)
                        .limit(1)
                    ).scalar_one_or_none()
                    if checkpoint_exists is None:
                        connection.execute(
                            update(project_storage_reservations)
                            .where(
                                project_storage_reservations.c.operation_id == str(operation_id),
                                project_storage_reservations.c.purpose == "bronze_outputs",
                                project_storage_reservations.c.state == "active",
                            )
                            .values(
                                state="released",
                                actual_bytes=None,
                                asset_id=None,
                                updated_at=__import__("sqlalchemy").func.now(),
                            )
                        )
                    connection.execute(
                        update(application_operations)
                        .where(
                            application_operations.c.id == operation_id,
                            application_operations.c.status == "running",
                            application_operations.c.attempt == attempt,
                            application_operations.c.cancellation_requested_at.is_(None),
                        )
                        .values(
                            status="failed",
                            failure={"category": "bronze_execution_failed"},
                            updated_at=__import__("sqlalchemy").func.now(),
                        )
                    )
        raise AirflowException("Application Bronze operation failed") from error
    finally:
        database.dispose()


settings = _configuration()

with DAG(
    dag_id="dataris_application_bronze",
    description="Execute persisted application submitted Bronze operations",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application"],
) as application_bronze_dag:
    PythonOperator(
        task_id="execute_registered_bronze",
        python_callable=execute_application_bronze,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_bronze"] = application_bronze_dag


def execute_application_silver(**context: Any) -> dict[str, Any]:
    """Adapt an Airflow run to the application Silver worker."""

    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.silver_worker import execute_managed_silver

    conf = context["dag_run"].conf
    operation_id, attempt = UUID(conf["operation_id"]), int(conf["attempt"])
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    try:
        return execute_managed_silver(database.connect, operation_id=operation_id, attempt=attempt)
    except Exception as error:
        raise AirflowException("Application Silver operation failed") from error
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_silver",
    description="Execute persisted project Silver recipe operations",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "silver"],
) as application_silver_dag:
    PythonOperator(
        task_id="execute_registered_silver",
        python_callable=execute_application_silver,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_silver"] = application_silver_dag


def execute_application_gold(**context: Any) -> dict[str, Any]:
    """Adapt an Airflow run to the application Gold worker."""
    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.gold_worker import execute_managed_gold

    conf = context["dag_run"].conf
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    try:
        return execute_managed_gold(
            database.connect, operation_id=UUID(conf["operation_id"]), attempt=int(conf["attempt"])
        )
    except Exception as error:
        raise AirflowException("Application Gold operation failed") from error
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_gold",
    description="Execute persisted project Gold recipe operations",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "gold"],
) as application_gold_dag:
    PythonOperator(
        task_id="execute_registered_gold",
        python_callable=execute_application_gold,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_gold"] = application_gold_dag


def execute_application_pipeline(**context: Any) -> dict[str, Any]:
    """Drive persisted ready nodes for one application pipeline run."""
    from dataris_api.pipelines import execute_node, refresh_readiness

    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine

    run_id = UUID(context["dag_run"].conf["pipeline_run_id"])
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    try:
        while True:
            state = refresh_readiness(database.connect, run_id)
            if state["status"] in {"succeeded", "failed", "cancelled"}:
                if state["status"] != "succeeded":
                    raise AirflowException(
                        "Application pipeline reached a non-success terminal state"
                    )
                return {"pipeline_run_id": str(run_id), "status": state["status"]}
            with database.connect() as connection:
                from dataris_api.identity import pipeline_run_nodes
                from sqlalchemy import select

                ready = (
                    connection.execute(
                        select(pipeline_run_nodes.c.node_id)
                        .where(
                            pipeline_run_nodes.c.run_id == run_id,
                            pipeline_run_nodes.c.status == "queued",
                        )
                        .order_by(pipeline_run_nodes.c.node_id)
                    )
                    .scalars()
                    .all()
                )
            if not ready:
                raise AirflowException("Application pipeline has no ready node and is not terminal")
            for node_id in ready:
                execute_node(database.connect, run_id, node_id)
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_pipeline",
    description="Execute persisted project pipeline nodes through managed processing workers",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=8,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=7200)},
    tags=["dataris", "application", "pipeline"],
) as application_pipeline_dag:
    PythonOperator(
        task_id="execute_registered_pipeline",
        python_callable=execute_application_pipeline,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_pipeline"] = application_pipeline_dag


def _execute_product_operation(kind: str, **context: Any) -> dict[str, Any]:
    """Adapt an explicit Airflow product run to the fenced application worker."""
    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.product_worker import execute_managed_package, execute_managed_publication

    conf = context["dag_run"].conf
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    worker = execute_managed_package if kind == "package" else execute_managed_publication
    try:
        return worker(
            database.connect, operation_id=UUID(conf["operation_id"]), attempt=int(conf["attempt"])
        )
    except Exception as error:
        raise AirflowException(f"Application {kind} operation failed") from error
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_package",
    description="Execute persisted product packaging operations",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "package"],
) as application_package_dag:
    PythonOperator(
        task_id="execute_registered_package",
        python_callable=lambda **context: _execute_product_operation("package", **context),
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_package"] = application_package_dag

with DAG(
    dag_id="dataris_application_publication",
    description="Execute persisted local publication operations",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "publication"],
) as application_publication_dag:
    PythonOperator(
        task_id="execute_registered_publication",
        python_callable=lambda **context: _execute_product_operation("publication", **context),
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_publication"] = application_publication_dag


def execute_application_url(**context: Any) -> dict[str, Any]:
    """Run one persisted project URL operation through the registered acquisition engine."""
    import shutil
    import sys
    from pathlib import Path
    from uuid import uuid4

    from sqlalchemy import select, update
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from dataris.acquisition import acquire_distribution
    from dataris.asset_registry import AssetRegistry
    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.registry import (
        Registry,
        application_operations,
        distributions,
        project_sources,
        project_storage_reservations,
        source_datasets,
    )

    cli = shutil.which("dataris")
    if cli is None:
        raise AirflowException("Dataris runtime CLI is unavailable")
    runtime_packages = Path(cli).resolve().parents[1] / "lib" / "python3.12" / "site-packages"
    sys.path.insert(0, str(runtime_packages))
    conf = context["dag_run"].conf
    operation_id = UUID(conf["operation_id"])
    attempt = int(conf["attempt"])
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    process_owner = current_process_owner()
    try:
        with database.begin() as connection:
            operation = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if operation["kind"] != "url" or operation["status"] != "queued":
                raise AirflowException("URL operation is unavailable")
            if not operation["dataset_id"] or not operation["source_id"]:
                raise AirflowException("URL operation lineage is incomplete")
            claimed = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.attempt == operation["attempt"],
                )
                .values(
                    status="running",
                    owner_host=process_owner.host_id,
                    owner_boot_id=process_owner.boot_id,
                    owner_pid=process_owner.pid,
                    owner_started_at=process_owner.process_started_at,
                    attempt=attempt,
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            if claimed.rowcount != 1:
                raise AirflowException("URL operation ownership changed before worker claim")
            source_id = connection.execute(
                select(project_sources.c.source_id).where(
                    project_sources.c.project_id == operation["project_id"],
                    project_sources.c.source_id == operation["source_id"],
                    project_sources.c.enabled.is_(True),
                )
            ).scalar_one()
        registry = AssetRegistry()

        def cancellation_check() -> None:
            with database.connect() as connection:
                current = connection.execute(
                    select(
                        application_operations.c.status,
                        application_operations.c.attempt,
                        application_operations.c.cancellation_requested_at,
                        application_operations.c.owner_host,
                        application_operations.c.owner_boot_id,
                        application_operations.c.owner_pid,
                        application_operations.c.owner_started_at,
                    ).where(application_operations.c.id == operation_id)
                ).one_or_none()
            if (
                current is None
                or current.status != "running"
                or current.attempt != attempt
                or current.owner_host != process_owner.host_id
                or current.owner_boot_id != process_owner.boot_id
                or current.owner_pid != process_owner.pid
                or current.owner_started_at != process_owner.process_started_at
            ):
                raise AirflowException("URL operation ownership changed")
            if current.cancellation_requested_at is not None:
                raise AirflowException("URL operation cancellation was requested")

        cancellation_check()
        canonical_url = operation["requested_url"]
        with database.begin() as connection:
            connection.execute(
                pg_insert(source_datasets)
                .values(source_id=source_id, dataset_id=operation["dataset_id"])
                .on_conflict_do_nothing()
            )
            distribution = (
                connection.execute(
                    select(distributions).where(
                        distributions.c.dataset_id == operation["dataset_id"],
                        distributions.c.source_id == source_id,
                        distributions.c.access_url == canonical_url,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if distribution is None:
                distribution_id = uuid4()
                Registry().register_distribution(
                    connection,
                    {
                        "id": str(distribution_id),
                        "dataset_id": str(operation["dataset_id"]),
                        "source_id": str(source_id),
                        "access_url": canonical_url,
                        "metadata": {"managed_operation_id": str(operation_id)},
                    },
                )
            else:
                distribution_id = distribution["id"]

        def verify_owner() -> None:
            cancellation_check()

        result = acquire_distribution(
            registry,
            database.connect,
            distribution_id=distribution_id,
            storage_id=operation["output_storage_id"],
            max_bytes=100_000_000,
            retries=2,
            execution_timeout=1500,
            cancellation_check=verify_owner,
            resume_failed=True,
            ownership_check=verify_owner,
            transport_factory=__import__(
                "dataris.network_security", fromlist=["verifier_http_transport"]
            ).verifier_http_transport,
        )
        with database.begin() as connection:
            owner = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if (
                owner["status"] != "running"
                or owner["attempt"] != attempt
                or owner["owner_host"] != process_owner.host_id
                or owner["owner_boot_id"] != process_owner.boot_id
                or owner["owner_pid"] != process_owner.pid
                or owner["owner_started_at"] != process_owner.process_started_at
                or owner["cancellation_requested_at"] is not None
            ):
                raise AirflowException("URL operation ownership changed before settlement")
            changed = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                    application_operations.c.owner_host == process_owner.host_id,
                    application_operations.c.owner_boot_id == process_owner.boot_id,
                    application_operations.c.owner_pid == process_owner.pid,
                    application_operations.c.owner_started_at == process_owner.process_started_at,
                    application_operations.c.cancellation_requested_at.is_(None),
                )
                .values(
                    status="succeeded",
                    output_asset_ids=[str(result["asset_id"])],
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            if changed.rowcount != 1:
                raise AirflowException("URL operation ownership changed before settlement")
            reservation_id = connection.execute(
                select(project_storage_reservations.c.id).where(
                    project_storage_reservations.c.operation_id == str(operation_id),
                    project_storage_reservations.c.purpose == "bronze_outputs",
                )
            ).scalar_one()
            reservation = (
                connection.execute(
                    select(project_storage_reservations)
                    .where(project_storage_reservations.c.id == reservation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if (
                reservation["state"] != "active"
                or result["byte_size"] > reservation["reserved_bytes"]
            ):
                raise AirflowException("URL acquisition quota reservation is unavailable")
            connection.execute(
                update(project_storage_reservations)
                .where(
                    project_storage_reservations.c.id == reservation_id,
                    project_storage_reservations.c.state == "active",
                )
                .values(
                    state="committed",
                    actual_bytes=result["byte_size"],
                    asset_id=result["asset_id"],
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
        return {"status": "succeeded", "asset_id": str(result["asset_id"])}
    except Exception as error:
        import logging

        logging.getLogger("dataris.application.url").exception(
            "URL acquisition failed operation_id=%s attempt=%s", operation_id, attempt
        )
        with database.begin() as connection:
            failed = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                    application_operations.c.owner_host == process_owner.host_id,
                    application_operations.c.owner_boot_id == process_owner.boot_id,
                    application_operations.c.owner_pid == process_owner.pid,
                    application_operations.c.owner_started_at == process_owner.process_started_at,
                )
                .values(
                    status=(
                        "cancelled"
                        if connection.execute(
                            select(application_operations.c.cancellation_requested_at).where(
                                application_operations.c.id == operation_id
                            )
                        ).scalar_one_or_none()
                        is not None
                        else "failed"
                    ),
                    failure={"category": "url_acquisition_failed"},
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            if failed.rowcount == 1:
                connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.state == "active",
                    )
                    .values(
                        state="released",
                        actual_bytes=None,
                        asset_id=None,
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
        raise AirflowException(
            f"Application URL acquisition failed operation_id={operation_id} attempt={attempt}"
        ) from error
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_url",
    description="Acquire a registered source URL for an application operation",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "acquisition"],
) as application_url_dag:
    PythonOperator(
        task_id="execute_registered_url",
        python_callable=execute_application_url,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_url"] = application_url_dag


def execute_application_api(**context: Any) -> dict[str, Any]:
    """Run one persisted API operation through the existing DNS-pinned engine."""
    import os
    import shutil
    import sys
    from pathlib import Path

    from sqlalchemy import select, update

    from dataris.api_acquisition import acquire_api
    from dataris.asset_registry import AssetRegistry
    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.registry import application_operations, project_storage_reservations

    cli = shutil.which("dataris")
    if cli is None:
        raise AirflowException("Dataris runtime CLI is unavailable")
    sys.path.insert(0, str(Path(cli).resolve().parents[1] / "lib" / "python3.12" / "site-packages"))
    conf = context["dag_run"].conf
    operation_id, attempt = UUID(conf["operation_id"]), int(conf["attempt"])
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    try:
        with database.begin() as connection:
            operation = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if operation["kind"] != "api" or operation["status"] != "queued":
                raise AirflowException("API operation is unavailable")
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(
                    status="running",
                    attempt=attempt,
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
        config = dict(operation["request_configuration"])
        reference = config.pop("credential_reference", None)
        kind = config.pop("credential_kind", "bearer")
        credential_header = config.pop("credential_header", "X-API-Key")
        secret_headers = {}
        if reference:
            name = reference.removeprefix("env://")
            if not name or reference == name or not os.environ.get(name):
                raise AirflowException("API credential reference is unavailable")
            if kind == "bearer":
                secret_headers["Authorization"] = f"Bearer {os.environ[name]}"
            else:
                secret_headers[credential_header] = os.environ[name]
        config["secret_headers"] = secret_headers
        query = {
            key: config.pop(key)
            for key in ("endpoint", "params", "pagination", "record_path")
            if key in config
        }
        query["secret_headers"] = secret_headers
        query["require_json"] = True
        result = acquire_api(
            AssetRegistry(),
            database.connect,
            source_id=operation["source_id"],
            dataset_id=operation["dataset_id"],
            storage_id=operation["output_storage_id"],
            query=query,
            max_pages=config.get("max_pages", 100),
            retries=config.get("retries", 2),
            max_bytes=config.get("max_bytes", 10_000_000),
            timeout_seconds=config.get("timeout_seconds", 30),
            transport_factory=__import__(
                "dataris.network_security", fromlist=["verifier_http_transport"]
            ).verifier_http_transport,
            url_validator=__import__(
                "dataris.network_security", fromlist=["verifier_fixture_url_validator"]
            ).verifier_fixture_url_validator,
        )
        with database.begin() as connection:
            output_ids = [str(item["asset_id"]) for item in result.get("pages", [])]
            owner = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if (
                owner["status"] != "running"
                or owner["attempt"] != attempt
                or owner["cancellation_requested_at"] is not None
            ):
                raise AirflowException("API operation ownership changed before settlement")
            changed = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                    application_operations.c.cancellation_requested_at.is_(None),
                )
                .values(
                    status="succeeded",
                    output_asset_ids=output_ids,
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            if changed.rowcount != 1:
                raise AirflowException("API operation ownership changed before settlement")
            reservation_id = connection.execute(
                select(project_storage_reservations.c.id).where(
                    project_storage_reservations.c.operation_id == str(operation_id),
                )
            ).scalar_one()
            actual_bytes = sum(item["byte_size"] for item in result.get("pages", []))
            reservation = (
                connection.execute(
                    select(project_storage_reservations)
                    .where(project_storage_reservations.c.id == reservation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if reservation["state"] != "active" or actual_bytes > reservation["reserved_bytes"]:
                raise AirflowException("API acquisition quota reservation is unavailable")
            connection.execute(
                update(project_storage_reservations)
                .where(
                    project_storage_reservations.c.id == reservation_id,
                    project_storage_reservations.c.state == "active",
                )
                .values(
                    state="committed",
                    actual_bytes=actual_bytes,
                    asset_id=result.get("pages", [{}])[0].get("asset_id"),
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
        return {"status": "succeeded", "pages": result.get("page_count", 0)}
    except Exception as error:
        import logging

        logging.getLogger("dataris.application.api").exception(
            "API acquisition failed operation_id=%s attempt=%s", operation_id, attempt
        )
        with database.begin() as connection:
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                )
                .values(
                    status="failed",
                    failure={"category": "api_acquisition_failed"},
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            connection.execute(
                update(project_storage_reservations)
                .where(
                    project_storage_reservations.c.operation_id == str(operation_id),
                    project_storage_reservations.c.state == "active",
                )
                .values(
                    state="released",
                    actual_bytes=None,
                    asset_id=None,
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
        raise AirflowException(
            f"Application API acquisition failed operation_id={operation_id} attempt={attempt}"
        ) from error
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_api",
    description="Acquire authenticated API pages for an application operation",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "acquisition"],
) as application_api_dag:
    PythonOperator(
        task_id="execute_registered_api",
        python_callable=execute_application_api,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_api"] = application_api_dag


def execute_application_crawl(**context: Any) -> dict[str, Any]:
    """Run one persisted controlled crawl and persist its discovered resources."""
    import shutil
    import sys
    from pathlib import Path

    from sqlalchemy import select, update
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from dataris.configuration import load_yaml
    from dataris.database import DatabaseSettings, create_postgres_engine
    from dataris.registry import application_operations, web_crawl_candidates, web_crawl_runs
    from dataris.web_acquisition import discover_web_resources

    cli = shutil.which("dataris")
    if cli is None:
        raise AirflowException("Dataris runtime CLI is unavailable")
    sys.path.insert(0, str(Path(cli).resolve().parents[1] / "lib" / "python3.12" / "site-packages"))
    conf = context["dag_run"].conf
    operation_id, attempt = UUID(conf["operation_id"]), int(conf["attempt"])
    database_configuration = load_yaml(os.environ["DATARIS_DATABASE_CONFIG"])
    database = create_postgres_engine(
        DatabaseSettings.from_mapping(database_configuration["database"])
    )
    try:
        with database.begin() as connection:
            operation = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if operation["kind"] != "crawl" or operation["status"] != "queued":
                raise AirflowException("Crawl operation is unavailable")
            configuration = dict(operation["request_configuration"])
            run = (
                connection.execute(
                    select(web_crawl_runs)
                    .where(web_crawl_runs.c.operation_id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(
                    status="running",
                    attempt=attempt,
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            connection.execute(
                update(web_crawl_runs)
                .where(web_crawl_runs.c.id == run["id"])
                .values(status="running", started_at=__import__("sqlalchemy").func.now())
            )

        def cancellation_check() -> None:
            with database.connect() as connection:
                current = connection.execute(
                    select(
                        application_operations.c.status,
                        application_operations.c.attempt,
                        application_operations.c.cancellation_requested_at,
                    ).where(application_operations.c.id == operation_id)
                ).one_or_none()
            if current is None or current.status != "running" or current.attempt != attempt:
                raise AirflowException("Crawl operation ownership changed")
            if current.cancellation_requested_at is not None:
                raise AirflowException("Crawl cancellation was requested")

        cancellation_check()
        from dataris.web_acquisition import WebCrawlLimits

        result = discover_web_resources(
            tuple(configuration["seed_urls"]),
            limits=WebCrawlLimits(
                allowed_domains=tuple(configuration["allowed_domains"]),
                max_depth=configuration["max_depth"],
                max_requests=configuration["max_requests"],
                obey_robots_txt=configuration["obey_robots_txt"],
                allow_private_destinations=__import__(
                    "dataris.network_security",
                    fromlist=["verifier_fixture_http_enabled"],
                ).verifier_fixture_http_enabled(),
            ),
            _test_transport_factory=(
                __import__(
                    "dataris.network_security", fromlist=["verifier_http_transport"]
                ).verifier_http_transport
                if __import__(
                    "dataris.network_security",
                    fromlist=["verifier_fixture_http_enabled"],
                ).verifier_fixture_http_enabled()
                else None
            ),
        )
        cancellation_check()
        with database.begin() as connection:
            for candidate in result.get("resources", []):
                url = candidate.get("url")
                if not isinstance(url, str):
                    continue
                import hashlib

                connection.execute(
                    pg_insert(web_crawl_candidates)
                    .values(
                        id=__import__("uuid").uuid4(),
                        run_id=run["id"],
                        url=url,
                        url_sha256=hashlib.sha256(url.encode()).hexdigest(),
                        resource_type=candidate.get("resource_type", "unknown"),
                        title=None,
                        content_type=candidate.get("content_type"),
                        status_code=candidate.get("status"),
                        depth=candidate.get("depth", 0),
                        provenance={
                            "operation_id": str(operation_id),
                            "attempt": attempt,
                            "source_id": str(operation["source_id"]),
                        },
                    )
                    .on_conflict_do_nothing(index_elements=["run_id", "url_sha256"])
                )
            count = len(result.get("resources", []))
            connection.execute(
                update(web_crawl_runs)
                .where(web_crawl_runs.c.id == run["id"])
                .values(
                    status="succeeded",
                    completed_at=__import__("sqlalchemy").func.now(),
                    progress={"discovered": count},
                )
            )
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                )
                .values(status="succeeded", updated_at=__import__("sqlalchemy").func.now())
            )
        return {"status": "succeeded", "discovered": len(result.get("resources", []))}
    except Exception as error:
        import logging

        logging.getLogger("dataris.application.crawl").exception(
            "Crawl failed operation_id=%s attempt=%s", operation_id, attempt
        )
        with database.begin() as connection:
            connection.execute(
                update(web_crawl_runs)
                .where(web_crawl_runs.c.operation_id == operation_id)
                .values(
                    status="failed",
                    completed_at=__import__("sqlalchemy").func.now(),
                    failure={"category": "crawl_failed"},
                )
            )
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(
                    status="failed",
                    failure={"category": "crawl_failed"},
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
        raise AirflowException(
            f"Application crawl failed operation_id={operation_id} attempt={attempt}"
        ) from error
    finally:
        database.dispose()


with DAG(
    dag_id="dataris_application_crawl",
    description="Discover resources for an application crawl operation",
    schedule=None,
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=4,
    default_args={"retries": 0, "execution_timeout": timedelta(seconds=1800)},
    tags=["dataris", "application", "discovery"],
) as application_crawl_dag:
    PythonOperator(
        task_id="execute_registered_crawl",
        python_callable=execute_application_crawl,
        pool="dataris_application",
        pool_slots=1,
    )
globals()["dataris_application_crawl"] = application_crawl_dag


def _build_dag(settings: dict[str, Any]) -> DAG:
    with DAG(
        dag_id=settings["dag_id"],
        description="Acquire or resolve, verify, process, package and authorize Dataris assets",
        schedule=settings.get("schedule"),
        start_date=__import__("datetime").datetime(2026, 1, 1),
        catchup=False,
        max_active_runs=settings.get("max_active_runs", 1),
        default_args={
            "retries": settings.get("retry_limit", 2),
            "retry_delay": timedelta(seconds=settings.get("retry_delay_seconds", 60)),
            "execution_timeout": timedelta(seconds=settings.get("task_timeout_seconds", 1800)),
        },
        tags=["dataris"],
    ) as workflow:
        if settings.get("workflow_kind") == "gold":
            integrate = PythonOperator(
                task_id="gold_integration",
                python_callable=run_gold_integration,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            quality = PythonOperator(
                task_id="gold_quality",
                python_callable=assess_gold_quality,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            acceptance = PythonOperator(
                task_id="gold_acceptance",
                python_callable=accept_gold,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            product = PythonOperator(
                task_id="register_product",
                python_callable=register_gold_product,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            package = PythonOperator(
                task_id="package_product",
                python_callable=package_gold_product,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            gold_publish_task = PythonOperator(
                task_id="publish_product",
                python_callable=publish_gold_product,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            retrieve_product = PythonOperator(
                task_id="retrieve_product",
                python_callable=retrieve_gold_product,
                op_kwargs={"workflow_settings": settings},
            )
            (
                integrate
                >> quality
                >> acceptance
                >> product
                >> package
                >> gold_publish_task
                >> retrieve_product
            )
            return workflow
        verify = PythonOperator(
            task_id="verify_asset",
            python_callable=verify_asset,
            op_kwargs={"workflow_settings": settings},
            pool=settings.get("pool", "default_pool"),
            pool_slots=settings.get("pool_slots", 1),
        )
        resolve_asset_task = PythonOperator(
            task_id="resolve_asset",
            python_callable=resolve_asset,
            op_kwargs={"workflow_settings": settings},
            pool=settings.get("pool", "default_pool"),
            pool_slots=settings.get("pool_slots", 1),
        )
        process = PythonOperator(
            task_id="process",
            python_callable=process_asset,
            op_kwargs={"workflow_settings": settings},
            pool=settings.get("pool", "default_pool"),
            pool_slots=settings.get("pool_slots", 1),
        )
        quality_task = PythonOperator(
            task_id="assess_silver_quality",
            python_callable=assess_silver_quality,
            op_kwargs={"workflow_settings": settings},
            pool=settings.get("pool", "default_pool"),
            pool_slots=settings.get("pool_slots", 1),
        )
        acceptance_task = PythonOperator(
            task_id="accept_silver",
            python_callable=accept_silver,
            op_kwargs={"workflow_settings": settings},
            pool=settings.get("pool", "default_pool"),
            pool_slots=settings.get("pool_slots", 1),
        )
        resolve = PythonOperator(
            task_id="resolve_package",
            python_callable=resolve_package,
            op_kwargs={"workflow_settings": settings},
        )
        process_terminal: PythonOperator | EmptyOperator
        if settings.get("destination_id") and (
            settings.get("silver_config") or not settings.get("silver_quality_config")
        ):
            process_terminal = PythonOperator(
                task_id="package",
                python_callable=build_package,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
        else:
            process_terminal = EmptyOperator(task_id="processing_complete")
        package: PythonOperator | EmptyOperator
        if settings.get("destination_id") and (
            settings.get("silver_config") or not settings.get("silver_quality_config")
        ):
            package = process_terminal
        else:
            package = EmptyOperator(task_id="package_skipped")
        branch = BranchPythonOperator(
            task_id="select_workflow",
            python_callable=choose_path,
            op_kwargs={"workflow_settings": settings},
        )
        if settings.get("destination_id") and (
            not settings.get("silver_quality_config") or settings.get("silver_config")
        ):
            publication = PythonOperator(
                task_id="publish",
                python_callable=publish,
                op_kwargs={"workflow_settings": settings},
                pool=settings.get("pool", "default_pool"),
                pool_slots=settings.get("pool_slots", 1),
            )
            retrieve = PythonOperator(
                task_id="retrieve_publication",
                python_callable=retrieve_publication,
                op_kwargs={"workflow_settings": settings},
            )
        else:
            publication = EmptyOperator(
                task_id="publish_skipped", trigger_rule=TriggerRule.ALL_SUCCESS
            )
            retrieve = EmptyOperator(
                task_id="retrieve_skipped", trigger_rule=TriggerRule.ALL_SUCCESS
            )
        branch >> [resolve, resolve_asset_task]
        resolve >> package
        resolve_asset_task >> verify >> process
        if not settings.get("silver_config"):
            process >> process_terminal
        if settings.get("destination_id") and (
            not settings.get("silver_quality_config") or settings.get("silver_config")
        ):
            package.trigger_rule = TriggerRule("none_failed")
            package >> publication >> retrieve
        else:
            process_terminal >> publication >> retrieve
        if settings.get("silver_config"):
            process >> quality_task >> acceptance_task >> process_terminal
    return workflow


dag = _build_dag(settings)
for workflow_settings in settings.get("workflows", []):
    workflow_dag = _build_dag(workflow_settings)
    globals()[workflow_settings["dag_id"]] = workflow_dag
gold_workflow_path = Path(
    os.environ.get("DATARIS_GOLD_WORKFLOW_CONFIG", "/opt/airflow/gold-workflow.json")
)
if gold_workflow_path.exists():
    gold_workflow_document = json.loads(gold_workflow_path.read_text(encoding="utf-8"))
    for workflow_settings in gold_workflow_document.get("workflows", [gold_workflow_document]):
        workflow_dag = _build_dag(workflow_settings)
        globals()[workflow_settings["dag_id"]] = workflow_dag
