# Silver standardization

The existing `dataris silver run` command accepts a versioned JSON or YAML configuration and writes an immutable Parquet derived asset. Install the `columnar` extra to use the command. `kind: silver_transformation` converts a registered finalized CSV; `kind: silver_semantic_transformation` identifies a semantic run; `kind: silver_reference_alignment` aligns that original CSV using an earlier registered Silver Parquet artifact and finalized, integrity-verified registered Parquet references. Set `alignment.structural_asset_id` to the output asset ID from the successful structural or semantic run. Dataris verifies the intermediate's media type, dataset, registered location and checksum, parent/input relationships, successful processing evidence, original-source checksum, effective configuration digest, and fingerprint before using it. Alignment reads only this registered artifact; it does not rerun structural conversion. The processing source remains the original CSV and the output records both the CSV and Silver artifact as parents and inputs.

Structural columns support explicit string, integer, float, decimal, date, and timezone-aware timestamp conversion. `skip_rows` handles documented preambles. `null_values` is evaluated before semantic rules. Decimal conversions require precision and scale. Exact duplicate tracking is limited by `duplicate_tracking_limit`; exceeding the limit fails the run rather than silently changing data. `drop_exact` records duplicate rows separately from rejected rows.

Semantic column rules are explicit and configuration-driven:

- `mappings` maps exact source values to configured target values or canonical `concept_id` values. Rule identity, version, authority, and provenance are required.
- A `boolean` output type accepts only explicit `true`/`false` values after any configured mapping, so source forms such as `Yes`, `0`, or localized labels need exact mappings.
- Approximate mapping entries are retained as evidence but are never applied automatically. Ambiguous source entries are rejected. Unmapped values can fail, be preserved as-is, or be rejected according to `unmapped` and `invalid_records`.
- `unicode_normalization` accepts an explicit Unicode normalization form.
- `source_unit` and `target_unit` use Pint for dimensional conversion. Incompatible units fail or reject the record according to `invalid_records`. Decimal results are rounded with Decimal `ROUND_HALF_EVEN` to the configured scale, then checked against declared precision.
- Date and timestamp representations use the structural `format` rule. Timestamps must include a timezone and are normalized to UTC.

Example exact code mapping:

```yaml
contract_version: '1.0'
kind: silver_semantic_transformation
invalid_records: reject
columns:
  - source: status
    name: canonical_status
    type: string
    semantic:
      rule_id: urn:reference:status/v2
      rule_version: '2'
      authority: https://example.org/code-list
      provenance: https://example.org/code-list/releases/2
      unmapped: reject
      mappings:
        - source: A
          target: active
          concept_id: urn:example:status:active
          match_type: exact
```

Processing evidence includes input/output hashes and identities, effective configuration, fingerprint, tool versions, structural counts, semantic converted/unmapped/ambiguous/approximate/rejected counts, elapsed time, and separate transformation, schema, quality, and acceptance outcomes. Original source bytes remain at the preserved asset location and are identified by the registered input asset and hash. Semantic rules and reference files must be versioned and preserved by the caller; Dataris does not infer equivalence or fetch mutable references implicitly.

Reference alignment supports exact identifier keys, scoped label keys (set `scope_column` on the reference and `scope` on a rule), alias keys, explicit crosswalk keys with an `exact` or `equivalent` mapping predicate, and composite keys. Identifier, crosswalk, and composite matches can establish exact identity; label and alias matches are candidates only, even when one candidate remains after scope filtering. Candidate, ambiguous, and unmatched results never populate a canonical identifier. Exact duplicate reference rows represent one fact; distinct rows sharing a lookup key remain ambiguous even when their canonical identifiers happen to agree. Namespace is isolated per configured reference. Enrichment is copied only from an exact match. `unmatched` supports `preserve`, `reject`, or `fail`; `ambiguous` supports `unresolved`, `reject`, or `fail`. Reject keeps the source row and records its unmatched/ambiguous outcome with a null canonical value. Aggregate outcome counts cover all records, while evidence rows for non-exact outcomes are capped by `max_evidence_rows`; evidence identifies a Parquet logical row ordinal, not a physical CSV line.

Structural Parquet outputs carry three reserved provenance columns: `__dataris_source_record_ordinal` is the 1-based logical CSV data-record ordinal (including later rejected or duplicate-dropped records), while `__dataris_source_line_start` and `__dataris_source_line_end` are inclusive physical CSV line numbers. They account for skipped preamble rows and the header; quoted multiline fields span multiple physical lines but remain one logical record. Alignment evidence uses these original CSV identities after structural filtering, and labels their record kind `csv_data_record`. These reserved names cannot be selected as transformation output names.

`max_index_bytes` bounds the Arrow reference-table buffers before indexes are built; its reported byte count does not estimate Python dictionary overhead. Reference loading currently materializes the verified reference Parquet table in memory.

The output file and PostgreSQL registration are separate durable writes. Recovery removes an unpublished output when database registration fails, but the system does not claim a transaction spanning PostgreSQL and the filesystem.

## Silver Parquet quality assessment

`dataris silver quality` assesses a finalized, registered Parquet asset after verifying a readable registered location against its SHA-256 and byte size. It uses PyArrow metadata and bounded Arrow column operations, writes a separate supporting-evidence asset under an authorized derived-output root, and returns `pass`, `fail`, or `unknown` independently of transformation execution. The versioned configuration contract is `silver-quality.schema.json`; rule identities and versions, policy reference/version, subject asset, exact/sampled scope, evaluated counts, violation counts, and evidence asset identity are persisted.

Implemented Parquet rules are `schema_conformity` (explicit expected fields, Arrow types including decimal precision/scale, nullability, and optional exact field set), `structural_validity` (footer/schema can be opened), `file_integrity`, `record_count`, `required`, `missing_threshold`, `type`, `unique`, `allowed_values`, `numeric_range`, and `temporal_range`. Evaluation limits bound uniqueness state and retained violation examples. `parsing_errors` is unknown because Parquet does not retain source parser diagnostics. Unsupported rule kinds and absent target fields are recorded as skipped, not applicable, and unknown. Unknown/inapplicable evidence never passes the Airflow Silver quality gate. Row reconciliation is emitted when the quality configuration provides input, rejected, and duplicate counts.

Quality evidence is a before/after record link, not an improvement claim. Measurements are comparable only when rule identity/version, policy identity/version, subject population, evaluation coverage, and measurement method align; the retained SCB Bronze `Region` rule is not comparable to the Silver schema and value rules. The current generic platform has a layer-acceptance decision schema but no policy evaluator or persisted acceptance operation. Therefore a quality pass does not create acceptance, and it cannot authorize delivery. The retained SCB policy authorizes Bronze only.

The configuration-driven Airflow DAG accepts `silver_config` and `silver_quality_config`. It resolves and verifies the source, runs Silver through the CLI, assesses the registered output, and requires complete explicit passing results before a Silver run can complete or reach a configured downstream step. It transports identifiers and evidence references through XCom. Delivery-only and Bronze execution paths remain separate. A Silver workflow without an explicit acceptance integration has no packaging/publication route.
