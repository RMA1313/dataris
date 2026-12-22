# Standards mapping

This maps evidence and gaps; it is not a conformance claim. Packaged JSON Schemas under `src/dataris/schemas/` are existing structural contracts. API fields and metadata are Dataris contracts unless explicitly identified otherwise.

| Standard | Evidence in repository | Assessment |
|---|---|---|
| DCAT 3 | Registry has publisher/dataset/distribution concepts; source onboarding docs and JSON schemas | Conceptual overlap; no evidence of DCAT 3 serialization/conformance |
| Dublin Core | Descriptive metadata fields and identifiers | Partial familiar terms only; no complete term mapping asserted |
| PROV-O | Acquisition/processing provenance and evidence | Provenance exists; no PROV-O RDF/JSON-LD export shown |
| OpenLineage | Execution and pipeline records | No OpenLineage event integration demonstrated |
| DQV | Quality evaluations/rules/results | Domain concepts overlap; no DQV export/conformance |
| Table Schema | Discovery schema/profile | No Frictionless Table Schema serialization evidenced |
| Data Package | Package descriptors and validation | Data Package-like package support; don't claim current spec conformance without validator/version evidence |
| ODCS / ODPS | Quality and product records | No contract/spec mapping evidenced |
| SKOS / SSSOM | No semantic vocabulary/mapping endpoints identified | Planned gap |
| ODRL | Rights and delivery authorization are explicit policy concerns | No ODRL policy representation/export evidenced |
| BagIt | Packaging/fixity evidence exists in engine | BagIt conformance not asserted by API contract |
| JSON Schema | Packaged schemas and Pydantic OpenAPI schemas | Structural validation is implemented; semantic and operational rules remain separate |

Propose standard exports only after an authoritative mapping, version, validator and round-trip limitations are documented. Do not label an internal field as a standard term solely because its meaning is similar.
