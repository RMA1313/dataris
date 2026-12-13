# Contributing

Contributions are welcome as reviewable changes that fit the implemented scope. Before proposing a change, read [AGENTS.md](AGENTS.md), the relevant architecture and operational documents, and existing contracts. Keep changes focused, preserve source data and evidence, and avoid adding speculative capabilities or dependencies.

## Development

Use CPython 3.12 and `uv`. Install the locked test group with `uv sync --locked --group test`. Select checks by impact; the repository's authoritative commands and PostgreSQL requirements are in [AGENTS.md](AGENTS.md) and [README](README.md). Persistence, migration, registry, or transaction changes require actual PostgreSQL integration verification. Use synthetic or explicitly approved data only.

## Review and submission

Submit a focused change with a clear description of behavior, relevant verification results, and any operational or documentation impact. Keep credentials and protected data out of commits and logs. Do not claim CI success unless a CI run actually completed. A maintainer reviews changes before integration; no additional governance or response-time commitment is defined here. The project's software license is pending owner authorization, so contribution and redistribution terms have not yet been selected.
