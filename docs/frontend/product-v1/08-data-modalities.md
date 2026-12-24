# 08 — Data Modalities (12 Supported Types)

Every `DataAsset` shares a **common core metadata record** (`id`, `title`, `description`, `modality`, `aiUsage`, `lifecycleStage`, `reuseStatus`, `freshnessStatus`, `qualityStatus`, `latestVersionId`, `sourceIds`, `ownerTeamId`, `createdAt`, `updatedAt`) paired with a **modality-specific metadata payload**.

| # | Modality | Seed Count (Total 80) | Key Specialized Metadata Fields |
|---|---|---:|---|
| 1 | Tabular (`tabular`) | **27** | `rowCount`, `columnCount`, `columns[]`, `nullDistribution`, `dataTypes`, `candidateKeys` |
| 2 | Documents & Text (`document`) | **15** | `documentCount`, `pageCount`, `languages[]`, `textExtractionState`, `formats[]` |
| 3 | Geospatial (`geospatial`) | **12** | `geometryType`, `crs`, `bbox`, `featureCount`, `spatialResolution`, `geographicCoverage` |
| 4 | Audio & Speech (`audio`) | **8** | `durationSeconds`, `clipCount`, `languages[]`, `sampleRateHz`, `channels`, `codec`, `annotationAvailability` |
| 5 | Images (`image`) | **4** | `dimensions`, `imageCount`, `formats[]`, `annotationCoverage` |
| 6 | Video (`video`) | **2** | `durationSeconds`, `clipCount`, `resolution`, `frameRate`, `codec`, `annotationCoverage` |
| 7 | Time Series (`time_series`) | **5** | `timeRange`, `samplingInterval`, `measurementUnits[]`, `missingIntervals` |
| 8 | Graph (`graph`) | **4** | `nodeCount`, `edgeCount`, `nodeTypes[]`, `relationshipTypes[]` |
| 9 | Streaming & Event (`streaming`) | **1** | `eventRate`, `schemaFormat`, `retentionWindow`, `partitionKey` |
| 10 | Semi-structured (`semi_structured`) | **1** | `documentCount`, `rootFormat`, `nestingDepth`, `schemaStability` |
| 11 | Web Content (`web`) | **1** | `pageCount`, `crawlScope`, `languages[]`, `captureWindow`, `contentHashSummary` |
| 12 | AI Training & Eval (`aiUsage` tag) | *Cross-cutting* | `taskType`, `annotationSchema`, `splits` (`train/val/eval`), `labelDistribution`, `provenanceSummary` |

> **Counting rule:** Images (`4`) + Video (`2`) = `6`; Other (`streaming` `1` + `semi_structured` `1` + `web` `1`) = `3`. Total = `27 + 15 + 12 + 8 + 6 + 5 + 4 + 3 = 80`. AI training/evaluation is attached as a secondary usage facet (`aiUsage`) so assets are never double-counted.

Extensible design: Adding a new modality only requires extending the discriminated union in `apps/web/src/preview/domain/types.ts` without modifying core asset relationships.
