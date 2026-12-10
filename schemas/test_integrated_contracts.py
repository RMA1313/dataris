"""Focused cross-record checks for the synthetic acquisition-to-delivery chain."""

import hashlib
import json
import shutil
from copy import deepcopy

import bagit
import pytest
from frictionless import Package
from jsonschema import Draft7Validator


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _assert_chain_references(chain):
    assert chain["source"]["collector"]["id"] == chain["collector"]["id"]
    assert chain["source"]["datasets"][0]["id"] == chain["dataset_id"]
    assert chain["dataset"]["id"] == chain["dataset_id"]
    assert chain["snapshot"]["id"] == chain["snapshot_id"]
    assert chain["snapshot"]["kind"] == "snapshot"
    assert chain["snapshot"]["dataset_ref"] == chain["dataset"]["id"]
    assert chain["acquisition"]["source_ref"] == chain["source"]["id"]
    assert chain["acquisition"]["dataset_ref"] == chain["dataset_id"]
    assert chain["acquisition"]["collector"]["id"] == chain["collector"]["id"]
    assert chain["asset"]["dataset_ref"] == chain["acquisition"]["dataset_ref"]
    assert chain["asset"]["snapshot_ref"] == chain["snapshot_id"]
    assert chain["asset"]["acquisition_ref"] == chain["acquisition"]["acquisition_id"]
    assert chain["acquisition"]["produced_asset_refs"] == [chain["asset"]["asset_id"]]
    assert chain["asset"]["byte_size"] == chain["payload"].stat().st_size
    assert chain["asset"]["integrity"]["observed_sha256"] == _sha256(chain["payload"])
    assert chain["quality"]["subject"] == chain["lifecycle"]["subject"]
    assert f"quality://{chain['quality']['assessment_id']}" in chain["lifecycle"]["evidence_refs"]
    assert chain["lifecycle"]["assessment_id"] in chain["acceptance"]["assessment_refs"]
    assert chain["acceptance"]["subject"]["id"] == chain["snapshot_id"]
    assert chain["acceptance"]["subject"]["version"] == chain["snapshot_version"]
    assert chain["project_fitness"][0]["project_ref"] == chain["projects"][0]["id"]
    assert chain["project_fitness"][1]["project_ref"] == chain["projects"][1]["id"]
    assert [item["result"] for item in chain["project_fitness"]] == ["pass", "fail"]
    assert all(
        {reference["id"] for reference in project.get("datasets", [])} == {chain["dataset_id"]}
        for project in chain["projects"]
    )
    assert chain["policy"]["project_ref"] == chain["publication"]["project_ref"]
    assert chain["projects"][1].get("delivery_destinations", []) == []
    assert chain["attempt"]["project_ref"] == chain["publication"]["project_ref"]
    assert chain["attempt"]["subject"] == chain["publication"]["subject"]
    assert chain["attempt"]["subject"]["version"] == chain["acceptance"]["subject"]["version"]
    assert chain["attempt"]["subject"]["id"] == chain["acceptance"]["subject"]["id"]
    assert chain["publication"]["subject"]["acceptance_ref"] == chain["acceptance"]["acceptance_id"]
    assert chain["publication"]["destination_ref"] == chain["policy"]["destination_ref"]
    assert chain["attempt"]["destination_ref"] == chain["publication"]["destination_ref"]
    assert chain["receipt"]["publication_ref"] == chain["publication"]["publication_id"]
    assert chain["receipt"]["attempt_ref"] == chain["attempt"]["attempt_id"]
    assert chain["descriptor"]["dataris:metadata"]["dataset_ref"] == chain["dataset_id"]
    assert chain["descriptor"]["dataris:metadata"]["snapshot_ref"] == chain["snapshot_id"]
    assert (
        chain["descriptor"]["dataris:metadata"]["acquisition_evidence_ref"]
        == chain["acquisition"]["acquisition_id"]
    )
    assert (
        chain["descriptor"]["dataris:metadata"]["quality_acceptance_ref"]
        == chain["acceptance"]["acceptance_id"]
    )
    assert chain["attempt"]["attempt_id"] != chain["publication"]["publication_id"]
    completion = json.loads((chain["package"] / "COMPLETE.json").read_text(encoding="utf-8"))
    actual_manifest = _sha256(chain["manifest_path"])
    assert completion["manifest_sha256"] == actual_manifest
    assert chain["publication"]["manifest_sha256"] == actual_manifest
    assert chain["publication"]["completion_marker_sha256"] == _sha256(
        chain["package"] / "COMPLETE.json"
    )
    assert chain["publication"]["package_fingerprint"] == actual_manifest
    assert chain["attempt"]["publication_evidence_ref"] == f"manifest-sha256:{actual_manifest}"


@pytest.fixture
def contract_chain(tmp_path, examples, validator_factory, metadata_fixture_directory):
    contracts = examples["contracts"]["valid"]
    source = deepcopy(contracts["sources"][0])
    collector = deepcopy(contracts["collectors"][0])
    projects = [deepcopy(contracts["projects"][0]), deepcopy(contracts["projects"][0])]
    projects[1]["id"] = "01890f3e-7b2c-7abc-8def-0123456789c3"
    projects[1]["name"] = "Independent population review"
    projects[1]["delivery_destinations"] = []

    dataset_id = "01890f3e-7b2c-7abc-8def-0123456789d1"
    snapshot_id = "01890f3e-7b2c-7abc-8def-0123456789e1"
    snapshot_version = "observed:2026-01-01"
    dataset = {
        "contract_version": "1.0",
        "id": dataset_id,
        "kind": "dataset",
    }
    snapshot = {
        "contract_version": "1.0",
        "id": snapshot_id,
        "kind": "snapshot",
        "dataset_ref": dataset_id,
    }
    acquisition = deepcopy(examples["acquisition"]["valid"][0])
    acquisition.update(
        acquisition_id="01890f3e-7b2c-7abc-8def-0123456789e3",
        dataset_ref=dataset_id,
        collector={"id": collector["id"], "version": collector["version"]},
        produced_asset_refs=["01890f3e-7b2c-7abc-8def-0123456789a5"],
    )
    asset_id = acquisition["produced_asset_refs"][0]

    preserved = tmp_path / "preserved"
    preserved.mkdir()
    payload = preserved / "observations.csv"
    payload.write_bytes(b"region,population\nNorth,42\n")
    asset = deepcopy(examples["storage-assets"]["asset_valid"][0])
    asset.update(
        asset_id=asset_id,
        dataset_ref=dataset_id,
        release_ref=None,
        snapshot_ref=snapshot_id,
        acquisition_ref=acquisition["acquisition_id"],
        original_filename=payload.name,
        media_type="text/csv",
        byte_size=payload.stat().st_size,
        provenance_refs=[f"acquisition://{acquisition['acquisition_id']}"],
    )
    asset.pop("release_ref")
    digest = _sha256(payload)
    asset["integrity"].update(
        expected_sha256=digest,
        observed_sha256=digest,
        expected_byte_size=payload.stat().st_size,
        observed_byte_size=payload.stat().st_size,
    )

    subject = {"kind": "snapshot", "id": snapshot_id, "version": snapshot_version}
    quality = {
        "contract_version": "1.0",
        "assessment_id": "01890f3e-7b2c-7abc-8def-0123456789a1",
        "subject": subject,
        "rule_ref": "rule://synthetic/nonempty",
        "rule_version": "1",
        "policy_ref": "policy://synthetic-quality",
        "policy_version": "1",
        "evaluated_at": "2026-01-01T00:10:00Z",
        "execution": "succeeded",
        "applicability": "applicable",
        "result": "pass",
        "scope": {
            "unit": "rows",
            "population": "full",
            "measurement_method": "CSV row count",
            "evaluated_count": 1,
            "violation_count": 0,
        },
        "evidence_refs": ["evidence://synthetic/quality"],
    }
    lifecycle = deepcopy(examples["lifecycle-assessment"]["valid"][0])
    lifecycle.update(
        assessment_id="01890f3e-7b2c-7abc-8def-0123456789a1",
        subject=subject,
        evidence_refs=[f"quality://{quality['assessment_id']}"],
    )
    acceptance = deepcopy(examples["layer-acceptance"]["valid"][0])
    acceptance.update(
        acceptance_id="01890f3e-7b2c-7abc-8def-0123456789b1",
        subject=subject,
        assessment_refs=[lifecycle["assessment_id"]],
    )
    project_fitness = []
    for project, result, assessment_suffix in zip(
        projects, ("pass", "fail"), ("a2", "a3"), strict=True
    ):
        project_fitness.append(
            {
                **lifecycle,
                "assessment_id": f"01890f3e-7b2c-7abc-8def-0123456789{assessment_suffix}",
                "scope": "project_fitness",
                "project_ref": project["id"],
                "result": result,
                "reason": "Independent project requirements were evaluated.",
            }
        )

    package = tmp_path / "package"
    package.mkdir()
    shutil.copyfile(payload, package / payload.name)
    bag = bagit.make_bag(str(package), checksums=["sha256"])
    descriptor = {
        "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
        "name": "synthetic-population-snapshot",
        "id": f"urn:dataris:dataset:{dataset_id}",
        "version": snapshot_version,
        "licenses": [
            {
                "name": "CC0-1.0",
                "path": "https://creativecommons.org/publicdomain/zero/1.0/",
            }
        ],
        "resources": [
            {
                "name": "observations",
                "path": "data/observations.csv",
                "format": "csv",
                "mediatype": "text/csv",
                "bytes": payload.stat().st_size,
            }
        ],
        "dataris:metadata": {
            "dataset_ref": dataset_id,
            "snapshot_ref": snapshot_id,
            "acquisition_evidence_ref": acquisition["acquisition_id"],
            "quality_acceptance_ref": acceptance["acceptance_id"],
            "assertions": [
                {
                    "property": "title",
                    "authority": "publisher-declared",
                    "value": "Synthetic population observations",
                    "evidence_ref": "evidence://publisher/title",
                }
            ],
        },
    }
    _write_json(package / "datapackage.json", descriptor)
    manifest_path = package / "manifest-sha256.txt"
    manifest_digest = _sha256(manifest_path)
    descriptor_profile = json.loads(
        (metadata_fixture_directory / "datapackage-profile-2.0.json").read_text(encoding="utf-8")
    )
    Draft7Validator(descriptor_profile).validate(descriptor)
    validator_factory("dataris-metadata-extension.schema.json").validate(
        descriptor["dataris:metadata"]
    )

    delivery_templates = examples["delivery"]
    policy = deepcopy(delivery_templates["policy"])
    policy.update(
        project_ref=projects[0]["id"],
        scope={
            "datasets": [dataset_id],
            "versions": [snapshot_version],
            "layers": ["Bronze"],
            "resources": [],
        },
    )
    publication = deepcopy(delivery_templates["publication"])
    publication.update(
        project_ref=projects[0]["id"],
        subject={**subject, "layer": "Bronze", "acceptance_ref": acceptance["acceptance_id"]},
        package_fingerprint=manifest_digest,
        manifest_path="manifest-sha256.txt",
        manifest_sha256=manifest_digest,
        completion_marker_path="COMPLETE.json",
        completion_marker_sha256="0" * 64,
    )
    completion = {
        "publication_id": publication["publication_id"],
        "manifest_path": publication["manifest_path"],
        "manifest_sha256": manifest_digest,
        "package_fingerprint": manifest_digest,
    }
    _write_json(package / publication["completion_marker_path"], completion)
    bag.save(manifests=True)
    publication["completion_marker_sha256"] = _sha256(package / "COMPLETE.json")
    attempt = deepcopy(delivery_templates["attempt"])
    attempt.update(
        publication_ref=publication["publication_id"],
        project_ref=projects[0]["id"],
        subject=publication["subject"],
        package_fingerprint=manifest_digest,
        verification={
            **attempt["verification"],
            "expected": [
                {
                    "path": "data/observations.csv",
                    "byte_size": payload.stat().st_size,
                    "sha256": digest,
                    "asset_ref": asset_id,
                }
            ],
            "observed": [
                {
                    "path": "data/observations.csv",
                    "byte_size": payload.stat().st_size,
                    "sha256": digest,
                    "asset_ref": asset_id,
                }
            ],
        },
        transferred=[
            {
                "path": "data/observations.csv",
                "byte_size": payload.stat().st_size,
                "sha256": digest,
                "asset_ref": asset_id,
            }
        ],
        bytes={"produced": 0, "transferred": payload.stat().st_size, "reused": 0},
        publication_evidence_ref=f"manifest-sha256:{manifest_digest}",
    )
    receipt = deepcopy(delivery_templates["receipt"])
    receipt.update(publication_ref=publication["publication_id"], attempt_ref=attempt["attempt_id"])

    records = {
        "identity.schema.json": [
            dataset,
            {key: snapshot[key] for key in ("contract_version", "id", "kind")},
        ],
        "source.schema.json": [source],
        "collector.schema.json": [collector],
        "project.schema.json": projects,
        "acquisition.schema.json": [acquisition],
        "asset.schema.json": [asset],
        "quality-assessment.schema.json": [quality],
        "lifecycle-assessment.schema.json": [lifecycle, *project_fitness],
        "layer-acceptance.schema.json": [acceptance],
        "delivery.schema.json": [policy, publication, attempt, receipt],
    }
    for schema_name, instances in records.items():
        validator = validator_factory(schema_name)
        for instance in instances:
            validator.validate(instance)

    return {
        "source": source,
        "collector": collector,
        "dataset": dataset,
        "snapshot": snapshot,
        "dataset_id": dataset_id,
        "snapshot_id": snapshot_id,
        "snapshot_version": snapshot_version,
        "acquisition": acquisition,
        "asset": asset,
        "quality": quality,
        "lifecycle": lifecycle,
        "acceptance": acceptance,
        "project_fitness": project_fitness,
        "projects": projects,
        "policy": policy,
        "publication": publication,
        "attempt": attempt,
        "receipt": receipt,
        "package": package,
        "payload": package / "data" / payload.name,
        "descriptor": descriptor,
        "manifest_sha256": manifest_digest,
        "manifest_path": manifest_path,
        "validator_factory": validator_factory,
        "descriptor_profile": descriptor_profile,
    }


def test_integrated_acquisition_acceptance_publication_and_delivery(contract_chain):
    chain = contract_chain
    _assert_chain_references(chain)
    assert chain["receipt"]["acknowledgment"]["status"] == "not_requested"

    payload_bytes = chain["payload"].read_bytes()
    digest = hashlib.sha256(payload_bytes).hexdigest()
    assert chain["asset"]["byte_size"] == len(payload_bytes)
    assert chain["asset"]["integrity"]["observed_sha256"] == digest
    assert chain["descriptor"]["resources"][0]["bytes"] == len(payload_bytes)
    assert Package(chain["descriptor"], basepath=str(chain["package"])).validate().valid
    bag = bagit.Bag(str(chain["package"]))
    assert bag.is_valid()
    assert bagit.Bag(str(chain["package"])).is_valid()


@pytest.mark.parametrize(
    "broken_link",
    [
        "missing_entity",
        "wrong_reference_kind",
        "dataset_mismatch",
        "snapshot_mismatch",
        "quality_subject_mismatch",
        "delivery_version_mismatch",
        "asset_fingerprint_mismatch",
    ],
)
def test_integrated_record_relationships_reject_broken_links(contract_chain, broken_link):
    chain = deepcopy(contract_chain)
    if broken_link == "missing_entity":
        chain["acquisition"]["source_ref"] = "01890f3e-7b2c-7abc-8def-999999999999"
    elif broken_link == "wrong_reference_kind":
        chain["acquisition"]["source_ref"] = chain["collector"]["id"]
    elif broken_link == "dataset_mismatch":
        chain["acquisition"]["dataset_ref"] = "01890f3e-7b2c-7abc-8def-999999999998"
    elif broken_link == "snapshot_mismatch":
        chain["asset"]["snapshot_ref"] = "01890f3e-7b2c-7abc-8def-999999999997"
    elif broken_link == "quality_subject_mismatch":
        chain["quality"]["subject"]["id"] = chain["dataset_id"]
    elif broken_link == "delivery_version_mismatch":
        chain["attempt"]["subject"]["version"] = "observed:older"
    else:
        chain["asset"]["integrity"]["observed_sha256"] = "0" * 64
    with pytest.raises(AssertionError):
        _assert_chain_references(chain)


@pytest.mark.parametrize(
    "mutation", ["modify_payload", "remove_payload", "modify_metadata", "wrong_manifest"]
)
def test_package_and_publication_verification_rejects_mutations(contract_chain, mutation):
    chain = contract_chain
    bag = bagit.Bag(str(chain["package"]))
    if mutation == "modify_payload":
        chain["payload"].write_bytes(chain["payload"].read_bytes() + b"corrupt\n")
        assert not bagit.Bag(str(chain["package"])).is_valid()
    elif mutation == "remove_payload":
        chain["payload"].unlink()
        assert not bag.is_valid()
    elif mutation == "modify_metadata":
        descriptor_path = chain["package"] / "datapackage.json"
        descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
        descriptor["title"] = "Changed after publication"
        _write_json(descriptor_path, descriptor)
        assert not bagit.Bag(str(chain["package"])).is_valid()
    else:
        wrong_manifest = "0" * 64
        completion = json.loads((chain["package"] / "COMPLETE.json").read_text(encoding="utf-8"))
        completion["manifest_sha256"] = wrong_manifest
        _write_json(chain["package"] / "COMPLETE.json", completion)
        with pytest.raises(AssertionError):
            _assert_chain_references(chain)


def test_second_project_cannot_use_another_projects_delivery_policy(contract_chain):
    chain = deepcopy(contract_chain)
    chain["attempt"]["project_ref"] = chain["projects"][1]["id"]
    with pytest.raises(AssertionError):
        _assert_chain_references(chain)
