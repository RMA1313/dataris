from __future__ import annotations

from uuid import uuid4

import pytest
from dataris_api.operations import _operation_dag_id
from dataris_api.products import PublishRequest, submit_publication
from fastapi import HTTPException


def test_managed_publication_submission_and_dispatch_are_gated() -> None:
    with pytest.raises(HTTPException) as submission:
        submit_publication(
            uuid4(),
            uuid4(),
            PublishRequest(package_id=uuid4(), destination_id=uuid4()),
            None,  # type: ignore[arg-type]
        )
    assert submission.value.status_code == 503
    assert submission.value.detail == {
        "code": "managed_publication_not_operationally_accepted",
        "message": "Managed publication is disabled until operational acceptance.",
    }

    with pytest.raises(ValueError, match="Unsupported application operation kind: publication"):
        _operation_dag_id("publication")


@pytest.mark.parametrize(
    ("kind", "dag_id"),
    [
        ("url", "dataris_application_url"),
        ("api", "dataris_application_api"),
        ("crawl", "dataris_application_crawl"),
    ],
)
def test_acquisition_operation_kinds_have_authoritative_airflow_dags(
    kind: str, dag_id: str
) -> None:
    assert _operation_dag_id(kind) == dag_id
