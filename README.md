# Dataris

<p align="center">
  <img src="assets/branding/logo.png" alt="Dataris" width="320">
</p>

<p align="center">Collect · Preserve · Refine · Deliver</p>

Dataris is a reusable, agent-assisted data engineering toolkit for acquiring and preparing data from independent sources for multiple projects. It favors established, interoperable tools and small, reusable components over a custom data platform.

The intended flow preserves source data in Bronze, supports progressively standardized and integrated Silver and Gold products, and delivers approved outputs independently of lifecycle stage to local storage or client-owned S3. See [ARCHITECTURE.md](ARCHITECTURE.md) for system boundaries and technology choices, [AGENTS.md](AGENTS.md) for contributor rules, and [ROADMAP.md](ROADMAP.md) for milestone status.

## Engineering foundation

The repository contains architecture, versioned JSON Schema contracts, synthetic fixtures, and offline verification. JSON Schema Draft 2020-12 is the authoritative structural contract; local references are resolved with `jsonschema` and `referencing`, with network retrieval disabled. Adopted interoperability standards and their scope are recorded in [ARCHITECTURE.md](ARCHITECTURE.md). There are no runtime services, collectors, or data processing implementations. Runtime selection, persistence, orchestration, production acquisition and delivery, and the supported production Python version remain deferred to M01 or later. The project license remains undecided pending owner authorization.

## Setup and verification

Install `uv` and Python 3.11–3.14, then run these commands from the repository root:

```sh
uv lock --check
uv sync --locked --group test
uv run --locked --group test pytest -q
uv run --locked --group test ruff check .
uv run --locked --group test ruff format --check .
uv run --locked --group test pyright
```

For cached offline contract verification, run `uv run --offline --locked --group test pytest -q` after installation. `uv --offline` prevents uv from accessing the network; it does not create operating-system network isolation. Tests use local schemas and synthetic data and do not retrieve schemas or call external services. Measure executable first-party helper coverage with `uv run --locked --group test coverage run -m pytest -q` followed by `uv run --locked --group test coverage report`; schemas, tests, and experiments are excluded. The current statement-and-branch result is 97%, with no coverage threshold. Run `uv run --script schemas/experiments/measurement_interoperability.py` for the optional PyArrow and Pint interoperability experiment. Run `uv audit --locked --only-group test` periodically to check the locked test dependencies for published vulnerabilities; `uv audit` is experimental in the installed uv version.

The synthetic SSSOM test currently emits upstream LinkML deprecation and Pandas 4 compatibility warnings. They are retained without suppression. Pint's optional typing limitations do not affect the configured Pyright scope and remain deferred.
