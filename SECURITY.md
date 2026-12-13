# Security reporting

Dataris is intended for single-host use by trusted operators. It is not certified and does not provide multi-user authentication/RBAC or comprehensive SSRF/network-egress enforcement. See the deployment security section in [operations documentation](airflow/README.md).

Do not include credentials, private data, or exploitable payloads in public issues or routine logs. No dedicated security contact or private reporting channel is currently designated. Until the owner establishes one, do not publish sensitive vulnerability details; use an existing trusted private channel with the repository owner if one is available. Do not infer a response SLA or support commitment.

The owner should review a report, assess affected versions and operational exposure, and coordinate any fix and disclosure. Public CI configuration is not evidence of a security audit or certification.
