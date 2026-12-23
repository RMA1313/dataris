from __future__ import annotations

import json
from pathlib import Path

from scripts.api_contract import check_compatibility, document


def test_identity_and_catalog_identity_have_typed_openapi_responses() -> None:
    schema = document()
    paths = schema["paths"]
    components = schema["components"]["schemas"]

    identity = paths["/api/v1/auth/me"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert identity["$ref"].endswith("/IdentityResponse")
    assert components["IdentityResponse"]["required"] == [
        "id",
        "display_name",
        "email",
        "email_verified",
    ]

    resolve = paths[
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/resolve/{kind}"
    ]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert resolve["$ref"].endswith("/CatalogIdentityResponse")


def test_compatibility_rejects_removed_operation_and_response_schema_change() -> None:
    old = {
        "paths": {
            "/item": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {"application/json": {"schema": {"type": "string"}}}
                        }
                    }
                }
            }
        }
    }
    changed = {
        "paths": {
            "/item": {
                "get": {
                    "responses": {
                        "200": {
                            "content": {"application/json": {"schema": {"type": "object"}}}
                        }
                    }
                }
            }
        }
    }
    assert check_compatibility(old, changed) == ["changed response schema 200 GET /item"]
    assert check_compatibility(old, {"paths": {}}) == ["removed operation GET /item"]


def test_metadata_profile_is_versioned_and_example_preserves_unknowns() -> None:
    schema = document()
    profile = schema["info"]["x-dataris-metadata-profile"]
    assert profile["id"] == "dataris-catalog/1.0"
    assert "not claimed" in profile["status"]
    assert set(profile["standards"]) == {"dcat", "dcterms", "prov", "table_schema"}

    fixture = json.loads(
        Path("docs/frontend-handoff/fixtures/metadata-profile-v1.json").read_text(
            encoding="utf-8"
        )
    )
    dataset = fixture["dataset"]
    assert dataset["release"]["id"] != dataset["id"]
    assert dataset["distribution"]["id"] != dataset["physical_asset"]["id"]
    assert dataset["distribution"]["id"] == dataset["physical_asset"]["distribution_id"]
    assert dataset["publisher"] is None
    assert dataset["license"]["state"] == "unknown"
    assert dataset["provenance"]["recorded_refs"]
    assert fixture["validation"]["ownership_or_license_inferred"] is False
