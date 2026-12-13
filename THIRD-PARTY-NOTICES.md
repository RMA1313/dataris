# Third-party notices

Dataris 0.1.0 source and wheel distributions contain Dataris source files,
schemas, documentation, and project notices. They do not contain third-party
Python packages or native dependency libraries. Runtime and optional packages
are declared in `pyproject.toml` as external dependencies; package installers
resolve and install those distributions separately.

The Apache-2.0 license and Dataris `NOTICE` are included in both artifacts.
This file describes the dependency boundary for transparency; it is not a
substitute for notices required when separately redistributing any dependency.
If a downstream distributor bundles dependencies into an installer, image, or
other combined distribution, it must retain the notices and license materials
required by each bundled component's own terms.

The optional `columnar` extra declares PyArrow and the `excel` extra declares
openpyxl. Neither package is embedded in the Dataris wheel or source archive.
Likewise, rclone, PostgreSQL, Airflow, and container base images are outside
these Python distributions.

Dataris-owned software is licensed under Apache-2.0, subject to the rights of
its respective contributors. Third-party components and data remain under
their own terms.
