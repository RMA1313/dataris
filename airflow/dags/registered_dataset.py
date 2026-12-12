"""Configuration driven orchestration through the Dataris CLI boundary."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import timedelta
from pathlib import Path
from typing import Any

from airflow.exceptions import AirflowException
from airflow.providers.standard.operators.python import BranchPythonOperator, PythonOperator
from airflow.sdk import DAG
from airflow.task.trigger_rule import TriggerRule


def _configuration() -> dict[str, Any]:
    path = Path(os.environ.get("DATARIS_WORKFLOW_CONFIG", "/opt/airflow/config/workflow.json"))
    document = json.loads(path.read_text(encoding="utf-8"))
    return document


def _run_cli(*arguments: str) -> dict[str, Any]:
    command = ["dataris", *arguments, "--json"]
    process = subprocess.run(command, check=False, capture_output=True, text=True, timeout=1800)  # noqa: S603
    if process.returncode:
        raise AirflowException(
            f"Dataris command failed ({process.returncode}): {process.stderr[-1000:]}"
        )
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError as error:
        raise AirflowException("Dataris returned invalid JSON") from error
    return result


def _delivery_only(context: dict[str, Any]) -> bool:
    run_configuration = context.get("dag_run").conf or {}
    return bool(
        run_configuration.get("delivery_only", _configuration().get("delivery_only", False))
    )


def choose_path(**context: Any) -> str:
    return "resolve_package" if _delivery_only(context) else "resolve_asset"


def verify_asset(**context: Any) -> dict[str, Any]:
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


def process_asset(**context: Any) -> dict[str, Any]:
    config = _configuration()
    if _delivery_only(context):
        package_id = context["ti"].xcom_pull(task_ids="resolve_package")["package_id"]
        return {"package_id": package_id, "delivery_only": True}
    asset_id = context["ti"].xcom_pull(task_ids="resolve_asset")["asset_id"]
    result = _run_cli(
        "bronze",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "run",
        asset_id,
        "--configuration",
        os.environ["DATARIS_BRONZE_CONFIG"],
        "--evidence-storage-id",
        config["evidence_storage_id"],
    )
    payload = result.get("result", {})
    assessments = payload.get("quality_assessments", [])
    if result.get("status") != "succeeded" or any(
        item.get("execution") != "succeeded" or item.get("result") != "pass" for item in assessments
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


def build_package(**context: Any) -> dict[str, Any]:
    config = _configuration()
    if _delivery_only(context):
        package = context["ti"].xcom_pull(task_ids="resolve_package")
        return package
    processed = context["ti"].xcom_pull(task_ids="process")
    if not processed or not processed.get("asset_id") or not processed.get("evidence_asset_ids"):
        raise AirflowException("Packaging requires the processed asset and registered evidence IDs")
    asset_ids = [processed["asset_id"], *processed["evidence_asset_ids"]]
    result = _run_cli(
        "package",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "build",
        "--project-id",
        config["project_id"],
        "--subject",
        os.environ["DATARIS_SUBJECT_CONFIG"],
        *[argument for asset_id in asset_ids for argument in ("--asset-id", asset_id)],
        "--destination-root",
        os.environ["DATARIS_PACKAGE_ROOT"],
    )
    return {"package_id": str(result["package_id"]), "fingerprint": result["fingerprint"]}


def resolve_package(**context: Any) -> dict[str, Any]:
    run_configuration = context.get("dag_run").conf or {}
    package_id = run_configuration.get("package_id") or os.environ.get("DATARIS_PACKAGE_ID")
    if not package_id:
        raise AirflowException("Delivery-only runs require DATARIS_PACKAGE_ID")
    result = _run_cli(
        "package", "--database-config", os.environ["DATARIS_DATABASE_CONFIG"], "inspect", package_id
    )
    if result.get("observed_validation", {}).get("valid") is not True:
        raise AirflowException("Registered package fixity validation failed")
    return {"package_id": package_id}


def resolve_asset(**_: Any) -> dict[str, Any]:
    config = _configuration()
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
        str(acquisition.get("max_bytes", os.environ.get("DATARIS_MAX_ACQUISITION_BYTES", "100000000"))),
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


def publish(**context: Any) -> dict[str, Any]:
    config = _configuration()
    package_id = context["ti"].xcom_pull(task_ids="package")["package_id"]
    result = _run_cli(
        "delivery",
        "--database-config",
        os.environ["DATARIS_DATABASE_CONFIG"],
        "publish",
        package_id,
        config["destination_id"],
        "--subject",
        os.environ["DATARIS_SUBJECT_CONFIG"],
    )
    if result.get("outcome") not in {"succeeded", "no_change"}:
        raise AirflowException("Dataris did not confirm publication")
    return {"publication_id": str(result["publication_id"]), "outcome": result["outcome"]}


def retrieve_publication(**context: Any) -> dict[str, Any]:
    publication_id = context["ti"].xcom_pull(task_ids="publish")["publication_id"]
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


settings = _configuration()
with DAG(
    dag_id=settings["dag_id"],
    description="Acquire or resolve, verify, process, package and authorize Dataris assets",
    schedule=settings.get("schedule"),
    start_date=__import__("datetime").datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args={
        "retries": settings.get("retry_limit", 2),
        "retry_delay": timedelta(seconds=settings.get("retry_delay_seconds", 60)),
        "execution_timeout": timedelta(seconds=settings.get("task_timeout_seconds", 1800)),
    },
    tags=["dataris"],
) as dag:
    verify = PythonOperator(
        task_id="verify_asset",
        python_callable=verify_asset,
        pool=settings.get("pool", "default_pool"),
        pool_slots=settings.get("pool_slots", 1),
    )
    resolve_asset_task = PythonOperator(
        task_id="resolve_asset",
        python_callable=resolve_asset,
        pool=settings.get("pool", "default_pool"),
        pool_slots=settings.get("pool_slots", 1),
    )
    process = PythonOperator(
        task_id="process",
        python_callable=process_asset,
        pool=settings.get("pool", "default_pool"),
        pool_slots=settings.get("pool_slots", 1),
    )
    resolve = PythonOperator(task_id="resolve_package", python_callable=resolve_package)
    package = PythonOperator(
        task_id="package",
        python_callable=build_package,
        pool=settings.get("pool", "default_pool"),
        pool_slots=settings.get("pool_slots", 1),
    )
    publication = PythonOperator(
        task_id="publish",
        python_callable=publish,
        pool=settings.get("pool", "default_pool"),
        pool_slots=settings.get("pool_slots", 1),
    )
    retrieve = PythonOperator(task_id="retrieve_publication", python_callable=retrieve_publication)
    branch = BranchPythonOperator(task_id="select_workflow", python_callable=choose_path)
    branch >> [resolve, resolve_asset_task]
    resolve >> package
    resolve_asset_task >> verify >> process >> package
    package.trigger_rule = TriggerRule.NONE_FAILED
    package >> publication >> retrieve
