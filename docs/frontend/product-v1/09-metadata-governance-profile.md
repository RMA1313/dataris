# 09 — Dataris Metadata & Governance Profile (Initial)

Conceptual inspiration (no formal certification or compliance claim implied; no invented standard clause IDs):
- **DAMA-DMBOK**, **DCAM**, **ISO 8000**, **ISO/IEC 25012**, **ISO/IEC 25024**, **ISO/IEC 11179**, **W3C DCAT 3**, **Dublin Core**, **W3C PROV-O**, **W3C SKOS**, **W3C DQV**, **OpenLineage**, **ISO 19115**, **ISO 19157**, **ISO/IEC 27001**, **FAIR Principles**, **Open Data Contract Standard**, **OpenAPI**, **JSON Schema**.

## Lifecycle-Based Mandatory Progression
- **Registration:** Only Identity core (`id`, `title`, `modality`, `sourceId`/origin) is required.
- **Processing:** Adds Structure & Provenance inputs.
- **Validation:** Adds Quality rules/evaluation results.
- **Certification:** Adds Governance steward, classification, retention, reuse status.
- **Publication:** Adds Coverage, SLA, customer visibility allowlist, version documentation.

## Profile Sections

| Section | Field (EN) | نام فارسی | Type | Required Stage | Auto-Extract | Owner | Conceptual Ref | Current FE / API | Target Pkg |
|---|---|---|---|---|---|---|---|---|---|
| 1. Identity | `title` | عنوان | string | Registration | No | Creator | DCAT / Dublin Core | Partial (catalog `name`) / OpenAPI | FP-07 |
| 1. Identity | `description` | شرح | string | Registration | No | Creator | Dublin Core | Implemented / OpenAPI | FP-07 |
| 1. Identity | `modality` | نوع داده | enum | Registration | Partial | System / Creator | DCAT | Preview only / Gap | FP-07 |
| 2. Provenance | `sourceIds` | منابع منشأ | string[] | Processing | Yes | Acquisition | PROV-O | Partial / OpenAPI | FP-06/10 |
| 2. Provenance | `checksumSha256` | امضای یکپارچگی | string | Processing | Yes | System | FAIR / PROV-O | Implemented (locations) / OpenAPI | FP-10 |
| 2. Provenance | `acquiredAt` | زمان دریافت | ISO datetime | Processing | Yes | System | PROV-O | Partial / OpenAPI | FP-10 |
| 3. Coverage | `temporalRange` | بازه زمانی | range | Validation | Partial | Analyst | DCAT / ISO 19115 | Preview only / Gap | FP-08 |
| 3. Coverage | `geographicScope` | پوشش جغرافیایی | string/bbox | Validation | Partial | Analyst | ISO 19115 | Preview only / Gap | FP-08 |
| 3. Coverage | `freshnessStatus` | وضعیت تازگی | enum | Publication | Yes (rule) | System | ISO/IEC 25012 | Preview only / Gap | FP-08/12 |
| 4. Structure | `schemaFields` | ساختار فیلدها | Field[] | Processing | Yes (tabular) | Engineer | JSON Schema / ODCS | Implemented (preview/transform) / OpenAPI | FP-07/11 |
| 4. Structure | `logicalSizeBytes` | حجم منطقی | number | Processing | Yes | System | DCAT | Implemented (`byte_size`) / OpenAPI | FP-07 |
| 5. Quality | `qualityDimensions` | ابعاد کیفیت | map | Validation | Yes (rules) | Quality Spec | ISO/IEC 25012/25024 / W3C DQV | Partial (`/quality/*`) / OpenAPI | FP-12 |
| 5. Quality | `evaluationResult` | نتیجه ارزیابی | record | Validation | Yes | Quality Spec | ISO 8000 / ISO 19157 | Partial / OpenAPI | FP-12 |
| 6. Governance | `ownerTeamId` / `stewardId` | تیم مالک / متولی | id | Certification | No | Data Steward | DAMA-DMBOK / DCAM | Preview only / Gap | FP-12 |
| 6. Governance | `classification` | طبقه‌بندی حساسیت | enum | Certification | No | Data Steward | ISO/IEC 27001 | Preview only / Gap | FP-12 |
| 6. Governance | `reuseStatus` | وضعیت استفاده مجدد | enum | Certification | No | Data Steward | FAIR | Preview only / Gap | FP-12 |
| 6. Governance | `businessTerms` | اصطلاحات واژه‌نامه | id[] | Certification | No | Data Steward | SKOS / ISO/IEC 11179 | Preview only / Gap | FP-12 |
| 7. Versioning & Lineage | `version` / `supersedesId` | نسخه / جایگزین | string | Processing | Yes | System | OpenLineage / PROV-O | Partial / OpenAPI | FP-07/12 |
| 7. Versioning & Lineage | `lineageEdges` | یال‌های تبار | Edge[] | Processing | Yes (pipeline) | System | OpenLineage / PROV-O | Preview only / Gap | FP-12 |
