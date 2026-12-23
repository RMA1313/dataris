# Canonical metadata profile and standards crosswalk

Profile `dataris-catalog/1.0` is the bounded interoperability profile for the existing PostgreSQL registry. It maps records without replacing their identities or relationships. The profile is a semantic crosswalk, not a claim that the registry or exports conform to every cited specification.

## Standards baseline

| Standard | Baseline used | Terms/profile covered | Status and limits |
|---|---|---|---|
| W3C DCAT | DCAT 3, W3C Recommendation, 22 August 2024 | `Catalog`, `Dataset`, `Distribution`, `DataService`; `title`, `description`, `identifier`, `publisher`, `issued`, `modified`, `release`, `distribution`, `accessURL`, `downloadURL`, `mediaType`, `format`, `license`, `accessRights`, `temporal`, `spatial`, `accrualPeriodicity`, `language` | Semantic mapping only. No DCAT RDF serialization or conformance claim. |
| DCMI Metadata Terms | DCMI term set, maintained namespace | `title`, `description`, `identifier`, `publisher`, `creator`, `issued`, `modified`, `license`, `accessRights`, `language`, `format`, `spatial`, `temporal`, `provenance`, `source`, `isVersionOf`, `hasVersion`, `replaces`, `isReplacedBy` | Term URIs identify meanings; fields remain optional unless current registry evidence supplies them. |
| W3C PROV-O | PROV-O, W3C Recommendation, 30 April 2013 | `Entity`, `Activity`, `Agent`, `wasDerivedFrom`, `wasGeneratedBy`, `wasAssociatedWith`, `hadPrimarySource`, `wasRevisionOf` | Existing recorded lineage and acquisition/processing evidence are referenced. No complete PROV graph serialization. |
| Frictionless Table Schema | Table Schema specification v1.0.0 | `fields`, `name`, `type`, `format`, `description`, `constraints`, `missingValues`, `primaryKey`, `foreignKeys` | Applies to a tabular resource/schema descriptor when recorded. It is not a dataset-level metadata schema. No full resource validation is implied. |

## Entity and field mapping

| Canonical record | Standard mapping | Source and interpretation |
|---|---|---|
| Publisher | `dct:Agent` / `dcat:publisher` | `publishers.id`, `name`, `description`; exposed only through an evidenced source-to-publisher relation. Not inferred from source names. |
| Source | `prov:Agent` or `prov:Entity` depending on recorded role; `dct:source` | `sources` plus explicit `source_datasets`; source is not the dataset or publisher. |
| Dataset | `dcat:Dataset`, `dct:title`, `dct:description`, `dct:identifier` | `datasets.id`, `name`, `description`, `metadata`, verified external identifiers. UUID is the stable internal identifier; external identifiers retain scheme and value. |
| Dataset release/version | `dcat:Dataset` release and `dct:hasVersion` / `dct:isVersionOf`; `prov:wasRevisionOf` only when the recorded relation supports it | `dataset_releases.version`, `version_known`, `published_at`, `supersedes_id`; unknown version remains explicitly unknown. |
| Snapshot | `prov:Entity` observation | `dataset_snapshots.observed_at` and optional recorded release relation. It is not automatically a publisher release. |
| Distribution | `dcat:Distribution`, `dcat:accessURL`, `dcat:mediaType`, `dct:format` | `distributions` records are distinct from dataset versions and physical assets. URL presence does not assert availability or authorization. |
| Physical asset | `prov:Entity` | Registered `assets` and their integrity/lineage evidence represent stored bytes; asset is not a distribution URL. |
| Storage location | Dataris extension; optionally a distribution download target only when explicitly published as such | `asset_locations` / registered storage roots. Internal storage URI is not exposed as public access URL by implication. |
| Data service | `dcat:DataService` | No canonical data-service entity currently exists. Excluded from profile output rather than inferred from API routes or source endpoints. |
| Provenance | `prov:Entity`, `prov:Activity`, `prov:Agent` and PROV relations | Reuse recorded acquisition and processing executions, evidence references, and lineage edges. Missing edges remain absent. |
| Table structure | Frictionless Table Schema v1.0.0 | Existing discovery/processing schema descriptors map field-by-field only where the descriptor records equivalent values. No coercion of unknown types or constraints. |

## Metadata coverage and unknowns

Descriptive metadata and identifiers map from the fields above. Format and media type map from distributions or registered assets. Licensing, access rights, temporal/spatial coverage, update frequency, and language may be carried in dataset `metadata` only when explicitly recorded with evidence; there is no dedicated canonical column for these terms. Their absence means **unknown**, never “none”, public domain, global coverage, current, or a guessed language. Publisher ownership and provenance likewise require explicit registry relations/evidence. Empty, absent, and explicitly asserted values must remain distinguishable in consumers.

The profile permits namespaced extension properties in `metadata` and preserves unrecognized JSON values without assigning standard semantics. Standard term URIs should be used as keys when their meaning is asserted. External identifiers are a `(scheme, value)` pair; values are not normalized across schemes and a candidate match is not identity evidence. Dataris UUIDs remain canonical internal identities. No extension may override canonical identity, project authorization, or recorded relationships.

The project catalog exposes `metadata-completeness` for datasets. It reports recorded non-empty values, profile terms whose values remain unknown, and unsupported profile capabilities separately; a complete result means only that the reported dataset fields are present, not that their values are valid or externally verified. `release-comparison` compares only two known releases of the same visible dataset. Missing release IDs, unknown version state, or absent metadata on either side produce an explicit incomparable result. It does not normalize version strings, resolve identifiers, or claim semantic equivalence of arbitrary extension values.

## Validation and compatibility

Structural validation is performed by existing registry/API contracts. Semantic checks must distinguish a missing/unknown value from an invalid asserted value and must not invent evidence. Dataset version relations remain within the same dataset; distributions remain attached to their dataset and optional release; project exports include only records visible through enabled project associations. Table Schema validation is limited to descriptors actually present. Profile changes use a new profile version when they alter interpretation; additive optional metadata does not change existing identifiers or records.

This profile does not validate RDF, JSON-LD, DCAT application profiles, controlled vocabularies, external identifier resolution, license validity, rights authorization, spatial geometry, temporal completeness, or data-resource conformance. The existing APIs do not expose a dedicated standards export/validation operation. Those capabilities require separate scoped work and evidence; DTR-136 acceptance is the documented mapping and compatibility baseline, not full standards conformance.

## Synthetic evidence

`fixtures/metadata-profile-v1.json` is a synthetic mapping example. It includes a dataset, a known release, a distribution, a physical asset, explicit unknown values, and recorded provenance references. It demonstrates distinctions and representation only; it is not a validator result or conformance certificate.
