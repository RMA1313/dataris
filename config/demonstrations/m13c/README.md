# M13-C synthetic Gold publication demonstration

These original six-row CSV fixtures are synthetic values created for the Dataris engineering demonstration. They contain no NASA or other third-party source content. The demonstration records their data redistribution permission as CC0-1.0; this does not select a software license for Dataris.

`registry.json` registers the two related sources, datasets, releases, distributions, and project. The retained operational run used a temporary host HTTP server at `host.docker.internal:38091` so the existing Airflow containers could acquire the local files. The server is a run-time demonstration endpoint, not a service requirement.

Silver and Gold configurations preserve the two series as separate tagged contributions, check exact schemas, row coverage, uniqueness, lineage, semantic consistency, and record reconciliation, and use project-scoped acceptance. The destination policy authorizes only the owned synthetic Gold product for local publication with full SHA-256 verification.

This operational example records one execution against the retained Dataris single-host pilot registry and managed storage. Its identifiers and endpoint describe that run; it is not a production guarantee or a portable deployment configuration.
