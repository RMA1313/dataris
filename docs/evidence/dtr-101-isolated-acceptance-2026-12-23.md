# DTR-101 isolated acceptance — 2026-12-23

## Diagnosed failures

- URL and paginated API HTTP 500 shared an API submission defect. `submit_acquisition_service` read nonexistent `projects.workspace_id`; API logs retained request IDs and the chained `AttributeError('workspace_id')` / `KeyError('workspace_id')` at `operations.py` in the workspace lookup. The correct active workspace relationship is `workspace_projects`.
- URL and API workers rejected the private synthetic endpoint because their DAG calls used the production public-only HTTP transport. The verifier fixture opt-in was configured in the API container but was not propagated to Airflow services.
- Crawl initially rejected its fixture seed through public DNS validation. After that was corrected, Python spawn re-executed the Airflow CLI as the child `__main__`; Airflow metadata initialization failed with `sqlalchemy.exc.ArgumentError: Could not parse SQLAlchemy URL from given URL string`. The test transport was also an unpicklable local lambda. A later handoff 422 came from the verifier source fixture omitting the discovered download URL.
- PublicHTTPTransport had `_resolve_host` indented into `verifier_fixture_http_enabled`, so default transport construction raised `AttributeError` in direct component use.

## Corrections and regression coverage

- Resolve workspace membership through the active `workspace_projects` row.
- Propagate the isolated fixed-host fixture opt-in to Airflow, pass the named fixture transport and verifier URL validator to managed DAG acquisition, and declare all fixture access URLs.
- Use `fork` for POSIX Airflow workers and `spawn` on Windows; pass a named, picklable transport into crawl workers and retain bootstrap tracebacks.
- Restore `_resolve_host` to `PublicHTTPTransport`. API boundary logs now include sanitized exception chains and source frames; DAG failures log tracebacks with operation and attempt identifiers. Failed verifier runs retain sanitized logs under `.cache/verify/`.
- Added spawned crawler transport regression. Focused web/network/API dispatch tests: 35 passed; latest web/network run: 20 passed. Changed-file Ruff checks passed.

## End-to-end result

The targeted isolated Compose run passed all three managed scenarios. URL completed its actual DAG and persisted 1 output asset. Paginated API completed its actual DAG and persisted 2 page assets. Crawl discovered and selected the fixture download, dispatched managed URL acquisition, and persisted 1 output asset. Each operation reported a committed quota reservation. Registry migration and LocalExecutor probe passed. Execution-owned services, volumes, network, and scratch were cleaned. The canonical deployment was not modified.

## Remaining acceptance

Checkpoint recovery, cancellation, retry, duplicate prevention, stale ownership fencing, and their quota-settlement transitions were not exercised in this final managed acquisition run. DTR-101 remains **IN_PROGRESS** until those official lifecycle criteria have targeted actual-workflow evidence. The three reported execution failures are repaired.
