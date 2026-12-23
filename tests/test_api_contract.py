from __future__ import annotations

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
