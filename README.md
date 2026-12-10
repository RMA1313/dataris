<p align="center">
  <img src="assets/branding/logo.png" alt="Dataris" width="320">
</p>

<p align="center">Collect · Preserve · Refine · Deliver</p>

Dataris is a reusable, agent-assisted data engineering toolkit for acquiring and preparing data from many independent sources for multiple projects. It favors established, interoperable tools and small, reusable components over a custom data platform.

The intended flow preserves source data in Bronze, supports progressively standardized and integrated Silver and Gold products, and delivers approved outputs independently of lifecycle stage to local storage or client-owned S3.

See [ARCHITECTURE.md](ARCHITECTURE.md) for system boundaries and technology choices, [AGENTS.md](AGENTS.md) for contributor and agent rules, and [ROADMAP.md](ROADMAP.md) for milestones and task status.

This repository currently contains architecture, versioned contract schemas, synthetic fixtures, and their offline verification suite. No runtime services, collectors, or data processing implementations have been introduced. Run `uv lock --check`, `uv run --locked --group test pytest -q`, `uv run --locked --group test ruff check schemas`, `uv run --locked --group test ruff format --check schemas`, and `uv run --script schemas/experiments/measurement_interoperability.py` from the repository root. The project license remains undecided pending owner authorization.
