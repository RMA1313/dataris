# Silver standardization

The existing `dataris silver run` command accepts a versioned JSON or YAML configuration and writes an immutable Parquet derived asset. Install the `columnar` extra to use the command. `kind: silver_transformation` identifies structural conversion; `kind: silver_semantic_transformation` identifies a semantic run and its processing fingerprint.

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

The output file and PostgreSQL registration are separate durable writes. Recovery removes an unpublished output when database registration fails, but the system does not claim a transaction spanning PostgreSQL and the filesystem.
