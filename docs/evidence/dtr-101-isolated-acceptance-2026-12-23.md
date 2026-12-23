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

## Accepted managed lifecycle

The original URL, paginated API, and crawl handoff scenarios remain accepted. Lifecycle evidence covers managed retry, active cancellation, terminal replay, durable URL transfer recovery, and stale-owner fencing with valid-owner retry. Duplicate replay returned 409 and left authoritative output and reservation unchanged. DTR-101 acceptance is complete; see the retained run records below.

DTR-114 is also complete from the accepted isolated URL and paginated API DAG scenarios above. Focused API collector PostgreSQL regressions passed 2 tests, including byte-exact persisted pages, provenance/checkpoint behavior, and checkpoint state fencing.

DTR-115 is complete from the accepted isolated crawl candidate-to-URL handoff above and maintained crawler/network regression coverage for DNS pinning, redirects, request budgets, and resource limits. The selected fixture download produced one verified managed asset.

## Lifecycle verifier follow-up

Verifier execution streams Compose startup output, retains complete stdout/stderr and status, records requested/executed/passed/failed/missing scenario accounting under permanent sanitized evidence, and keeps cleanup from deleting the only diagnostics. The fixture control token is read from the injected container environment and authenticated reset/readiness is checked before use. The CLI preserves `--scenario` when it follows the mode.

## Managed lifecycle evidence

- `dtr-101-fa1abba81733.json`: attempt 1 received three controlled HTTP 503 responses; application retry ran attempt 2; one finalized 38-byte asset matched SHA-256 `3c09540e10a4fee28def7085e687ce4d44d775cdac121616e318bcdbea34e3b4`; the single quota reservation committed 38 bytes.
- `dtr-101-ef5ece7d01fd.json`: fixture held an active URL response; authenticated cancellation reached terminal `cancelled`; no output asset was registered; the single reservation was released.
- `dtr-101-47f9934ff825.json`: replaying retry on a succeeded operation returned HTTP 409; the original single output and committed reservation remained authoritative.
- `test_direct_acquisition_streams_retries_reuses_and_records_failures` passed against owned PostgreSQL and proves collector-level durable partial progress, Range/If-Range with ETag, final integrity, and idempotent finalization. It is not managed Airflow recovery evidence.

The managed URL worker now persists and checks the process owner on claim, cancellation checks, success settlement, and failure settlement. Stale-owner replacement and valid-owner recovery have not yet been exercised in runtime. Focused verifier/fixture/API tests passed (58); Ruff checks and `git diff --check` passed. Full configured Pyright still reports existing errors in test stubs and `network_security.py`; `scripts/verify.py` Pyright passed. DTR-101 remains **IN_PROGRESS**.

## Resumed execution — TASK04 through TASK08

- TASK04: fixed checkpoint promotion so in-process retry can advance only to an fsynced checkpoint whose database transaction committed. Retry truncates uncommitted tail bytes before Range continuation. Managed runtime evidence `dtr-101-0b089365793b.json` records a 1,048,576-byte checkpoint and Range continuation from that exact offset; the final request transferred 3,670,016 bytes of the 4,718,592-byte resource, with one published asset and committed quota.
- TASK05: terminal retry replay returned HTTP 409; output asset ID remained the same and exactly one committed reservation existed in `dtr-101-7ac299647d75.json` / `dtr-101-47f9934ff825.json`.
- TASK06: `dtr-101-bdcc1394450d.json` records active transfer ownership replacement, stale-owner rejection without publication, authoritative reconciliation of terminal Airflow attempt 1, then valid-owner attempt 2 success with one asset and committed reservation. The earlier HTTP 503 was an Airflow 404 caused by reconciliation querying the Bronze DAG for URL operations; reconciliation now selects the persisted operation kind's DAG.
- TASK07: retained retry evidence proves release then exactly one commitment; cancellation evidence proves release with no asset; recovery evidence proves one committed reservation; stale-owner evidence proves one committed reservation after fenced retry; duplicate evidence proves no additional reservation or output. Failed dispatch/attempts remained released with no authoritative output. Unknown Airflow state remains fail-closed and does not settle or release reservations.
- TASK08: focused pytest passed 47 tests; the direct acquisition PostgreSQL regression passed (`1 passed` through `scripts/verify.py integration`). Focused Ruff check and format passed. Isolated managed URL and stale-owner scenarios passed; verifier-owned resources were cleaned. The canonical `dataris-public-pilot` services were healthy and untouched. DTR-101 is **DONE**.
