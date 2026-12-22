# Source onboarding

## S3 connection onboarding

Register an `object_storage` root through the normal registry bundle after confirming the bucket, region, endpoint, and prefix with its owner. Example (replace every placeholder; keep secrets out of the bundle):

```yaml
root:
  uri: s3://<bucket>/<prefix>
  bucket: <bucket>
  region: <region>
  prefix: <prefix>
  endpoint_url: https://<s3-endpoint>
  addressing_style: path
  access_key_environment_variable: DATARIS_S3_ACCESS_KEY
  secret_key_environment_variable: DATARIS_S3_SECRET_KEY
  ca_bundle_environment_variable: DATARIS_S3_CA_BUNDLE # omit when system trust is sufficient
access:
  read: allowed
  write: denied
```

Provide the referenced variables independently in each runtime. Run `dataris storage --database-config <database.yml> s3-preflight --storage-id <storage-uuid>` for read-only credential, TLS, endpoint, prefix-list, and bounded-read checks. Only with explicit write authorization, set `write: allowed` and add `--verify-write`; it uploads and downloads 64 KiB under a UUID prefix, compares independently computed SHA-256 values, and deletes only its created object. The API process and every Airflow worker that accesses S3 need network/DNS/egress to the endpoint, the same credential environment references, and the same CA trust configuration. Database connectivity alone does not provide S3 connectivity.

Use the existing registry configuration bundle and schema. Copy `config/sources/source-onboarding.template.yml`, then fill only facts established by authoritative source documentation. Record canonical publisher/source/dataset identifiers, source terms and redistribution evidence, selected distribution and format, access method, and known release identity. Unknown publication dates or versions remain null; do not infer rights from public accessibility.

Review the source's API/download documentation, rate limits, authentication and terms. Prefer registered distributions with `storage acquire`; use configured API acquisition for paged endpoints and Scrapy discovery only when the distribution is not directly documented. Assess checkpoint suitability from the source's actual cursor or snapshot semantics. Set byte/page/scan limits for the specific pilot. Keep credentials in environment references.

Validate and review before registration:

```sh
dataris validate --kind registry --file config/sources/new-source.yml --json
dataris registry --database-config database.yml plan --file config/sources/new-source.yml --json
dataris registry --database-config database.yml apply --file config/sources/new-source.yml --json
```

Plan is read-only; apply is an explicit reviewed operation. Add deterministic synthetic fixtures for behavior that is not already covered by shared acquisition tests. For a real pilot, use a bounded public request, an explicitly registered storage root, and the applicable Bronze workflow. Record actual acquisition/execution/evidence IDs, hashes, limitations, and manual steps. The production CLI performs validated deterministic work and never invokes an AI model or generated code.

## NASA GISTEMP v4 pilot (2026-12-12)

The authoritative [NASA GISS download page](https://data.giss.nasa.gov/gistemp/data_v4.html) lists global monthly means updated through the most recent month and zonal annual means updated through the latest complete year. The global monthly CSV uses `***` for values in the still-incomplete current year. Bronze processing reports those values as a schema/quality limitation, and the original failed attempt and evidence remain retained. The first raw package attempt also failed because Frictionless full resource validation treated inferred numeric schema conformity as a packaging prerequisite. Packaging now validates the Data Package descriptor and BagIt fixity independently; it preserves the monthly source bytes while leaving schema conformity to processing and quality evidence. The zonal annual CSV remains a distinct dataset/distribution representing complete years without changing source bytes. The official [GISTEMP page](https://data.giss.nasa.gov/gistemp/) requests citation of NASA GISS/GISTEMP and its cited publication. NASA's [Science Information Policy FAQ](https://science.nasa.gov/researchers/science-information-policy_faq/) is recorded as the redistribution basis; verify source-specific terms before broader or external republication.

Publisher `6a43eee7-3e60-47fc-8c3c-05517a314da5`, source `a22a857f-62c2-4f0a-94bc-e42a229d4026`, zonal dataset `80cf730d-41f9-4c9e-af7e-dc1e72f9462f`, release `419ba21f-dd40-49ec-8991-ae7cab378031`, distribution `63650477-687e-4fa7-9a8b-fbe03eaed3af`, project `3cc97b3b-5de1-4652-92d2-996ac42e514e`, and local destination `391ecdc5-aa9d-455c-9fda-2591a0c42d94` were registered through validated plan/apply and delivery destination interfaces. Resource caps are 2 MiB, 1,000 scanned rows, 250 sample rows, 20 violations, 1,000 distinct values, 6 requests/hour, burst 1, 180 seconds, 2 retries, and concurrency 1.

Successful retained-environment DAG run `manual__m09_nasa_gistemp_zonal_retry` completed acquisition, full SHA-256 verification, Bronze, packaging, authorized local delivery, and publication retrieval in about 23 seconds. Original asset `c353877e-fc30-4649-9756-c8cec067d026` is 10,183 bytes, SHA-256 `4a87fefeee329fb087dea459f2538e03a65b04410533b0def63b9f76bd25f554`; acquisition `4d8cb5c9-f44c-493e-834b-de340d358f5b`. Bronze execution `dc17a4a1-49bc-4b51-b707-791c0c41062e` produced verified evidence asset `f1b2a59d-f8b5-4bc4-836f-289c99b0ebbf` (20,462 bytes, SHA-256 `2c48ec6790735b4ed4b9285923fb5408d5c8f7cdb67154fda29cd102d96cd556`). Package `ccccf649-3ef2-5dfb-8dc8-ef0527497dbc`, fingerprint `c837da5f290cdf8183f6cbddf7f6857684d828824894a17f4c7a1f7ba04d6a98`; publication `796c4275-80e7-523a-a182-bc3071799949`; attempt `6bee3a10-6ba9-4def-aeb6-9aafd367f6e4`. Publication record confirms the project, dataset, layer, version, and acceptance scope; permitted decision; completed transfer; full SHA-256 readback; and complete marker/manifest. Consumer acknowledgment was not requested.

Onboarding reused direct HTTP acquisition, source/dataset registry, the registered storage root, Bronze processing, Frictionless package validation, rclone local publication, and evidence retrieval. No collector or production code change was needed for this NASA source. The same-source monthly probe required one source-specific Bronze `skip_rows: 1` for its preamble; generic bounded `skip_rows` support was implemented and covered because discovery and quality scanning must agree on the header. The annual zonal distribution needed no preamble exception. Manual actions: source/license research, two bundle plans/applies (initial global monthly registration and separate zonal dataset/source), bounded workflow/Bronze/subject/policy configuration, destination registration, retained Compose configuration selection, and DAG triggering/review. Hands-on onboarding was approximately 35 minutes based on the operational session timeline, including diagnosis and shared generic fixes; this is a single-pilot estimate, not a benchmark.

Initial operational findings: the successful zonal DAG used a single I/O pool slot, 2 MiB acquisition cap, and 1,000-row quality scan cap, finishing in roughly 23 seconds. Airflow retries did not resolve a repeatable source/contract mismatch; the monthly limitation was diagnosed from non-numeric sentinel values. Acquisition now stores distribution-specific asset IDs in immutable path components so changed bytes do not collide with retained snapshots. The 2026-12-12 follow-up, including raw packaging, an ONS spreadsheet pilot, repeated execution, and bounded resource observations, is recorded below.

## ONS CPIH XLSX pilot (2026-12-12)

The new [ONS CPIH version 67 page](https://www.ons.gov.uk/datasets/cpih01/editions/time-series/versions/67) identifies the dataset version and provides the spreadsheet download. Its version history links to `https://download.ons.gov.uk/downloads/datasets/cpih01/editions/time-series/versions/67.xlsx`; the downloaded bytes are an XLSX ZIP container even though the ONS page labels the download `xls`. The acquisition response used generic `application/octet-stream`, while signature/extension detection confirmed XLSX. ONS [terms](https://www.ons.gov.uk/help/terms-conditions) say most ONS content is under the Open Government Licence and describe third-party copyright exceptions. The registry records the OGL evidence and the exception caveat. No delivery destination or operational publication policy was configured, so publication was not attempted.

Validated bundle `config/sources/ons-cpih-time-series.yml` registered publisher `54ad66b4-f6a7-4f23-b18e-e8254a97d391`, source `54ad66b4-f6a7-4f23-b18e-e8254a97d393`, dataset `54ad66b4-f6a7-4f23-b18e-e8254a97d392`, release version `67` (`54ad66b4-f6a7-4f23-b18e-e8254a97d394`), distribution `54ad66b4-f6a7-4f23-b18e-e8254a97d395`, and project `54ad66b4-f6a7-4f23-b18e-e8254a97d396`. It reused direct HTTP acquisition, the registered preserved-data root, existing Bronze evidence registration, and immutable package construction. No collector or dependency was added.

Acquisition `b0f0b463-f62b-4fa3-a93a-d827aa83091d` produced asset `b2f11b78-9d38-403e-a8b0-5a542516cc30`, 285,345 bytes, SHA-256 `4213a1e86f16f05e709c98e24411a250b24972f54d998df45b5881b3b084ec99`; full verification is registered at location `bc0931ab-0912-4b5b-bce1-5924147fa84f`. Bronze execution `2bfc8cf4-c665-4060-9696-b80e067b7abe` retained verified evidence asset `b241f71f-b103-4773-9e0c-fc9f5aab137c` (3,596 bytes, SHA-256 `23c86896e96085ed2f456cf5f12072e4e3228f6ad54a144f5d38055249af59b9`). The run status is technically succeeded, but discovery is explicitly `unsupported` with `Reader for xlsx is unavailable`; profiling is unavailable and there are no quality assessments. This is a format capability limitation, not a quality pass. Package `d68989d2-de9f-5c8e-b0bc-acd252aa439c` has fingerprint `c75009ad9c6e38896c98e5598ada61effbd63655cd06bee9b224681c6d4cc85d`, manifest SHA-256 `14a3ba26f3a24608efe4d6b0d0724ae8f1a4c76f21cfffcc0e30a3aa38544b93`, and one valid resource. The preserved and packaged XLSX hashes match. Publication was not attempted.

Repeat acquisition `4c31870b-d603-40c9-b7fb-584cf6aab0c3` returned HTTP 200, the same ETag and SHA-256, and reused the same verified asset identity. The transfer took 1.16 seconds by the acquisition record (about 246 kB/s for this 285,345-byte response); the complete CLI/container call took 3.58 seconds. ONS onboarding labor was not timed separately from the shared packaging investigation, so no labor-minute estimate is claimed.

## Repeated execution and initial resource observations (2026-12-12)

Airflow run `manual__m10_repeat_zonal` completed successfully in 27.26 seconds with the existing one-slot `dataris_io` pool, `max_active_runs=1`, and task retry limit 2. It acquired asset `c353877e-fc30-4649-9756-c8cec067d026` again as acquisition `c0ca5f12-f16e-41dd-bb71-53eaf5daeccb`; its 10,183 bytes and SHA-256 were unchanged. Processing execution `f6356dbc-0fc9-4ee7-ae5a-8c20548e30e4` wrote evidence asset `0cdf615c-a993-4598-a679-5622fb37bb81`. Package `fe5dbd67-47c5-5a11-966f-ce2bc18be8c6` (fingerprint `09a645cd1a604530071453e45f55c3b239a69e8b4564005dbd121c06003de036`) was published under new immutable publication `c848157e-c5e5-52e1-8489-08aa82a2ea0f`, attempt `91d2026a-344c-43e6-a89f-d65c75cdd516`; full SHA-256 readback and the complete marker passed. The new publication was required because the new processing evidence changed the package identity. The prior delivery-only retry/reuse evidence remains the M07 run recorded above.

For this small zonal CSV, Bronze work itself took 0.020 seconds in a repeat CLI execution; the Airflow process task took 2.52 seconds. The processing fingerprint reports `reuse_eligibility: unknown`, so the repeat correctly produced new processing evidence rather than claiming safe reuse from matching source checksums. On the full repeat DAG run, task durations were about 2.93 seconds acquisition, 3.56 seconds integrity verification, 2.52 seconds processing, 4.26 seconds packaging, 4.01 seconds publication, and 1.75 seconds retrieval; task startup and separate CLI/database operations dominate this small-input wall time.

Container cgroup memory high-water marks after the repeat were 526 MiB for the scheduler, 471 MiB for the API server, 260 MiB for the DAG processor, and 80 MiB for Airflow PostgreSQL. CPU samples during the run ranged from 0.1% to 100.2% across Airflow containers; other active host containers make those point samples noisy, and they are not a peak CPU benchmark. The Dataris database configuration allows a pool of 5 connections with up to 5 overflow; the brief polling sample did not capture a reliable workload maximum. The verified ONS package directory occupied 286,977 bytes. These are bounded observations, not a scaling curve.

## NYC Open Data paginated API pilot (2026-12-12)

The [official 311 dataset page](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9) describes the daily updated service request dataset. The [Socrata API documentation](https://dev.socrata.com/foundry/data.cityofnewyork.us/fhrw-4uyv) documents limit/offset queries, and [NYC Open Data policy](https://cityofnewyork.github.io/opendatatsm/publicpolicies.html) states public datasets are available without license or usage restrictions. The bounded query selected only `unique_key`, `created_date`, and `complaint_type` for two explicit keys; responses were not published.

Validated configuration `config/sources/nyc-311-api.yml` registered publisher `54ad66b4-f6a7-4f23-b18e-e8254a97d420`, dataset `54ad66b4-f6a7-4f23-b18e-e8254a97d421`, source `54ad66b4-f6a7-4f23-b18e-e8254a97d422`, release `54ad66b4-f6a7-4f23-b18e-e8254a97d423`, distribution `54ad66b4-f6a7-4f23-b18e-e8254a97d424`, and project `54ad66b4-f6a7-4f23-b18e-e8254a97d425`. Reusable API acquisition now accepts a bounded `start_offset` option; a focused local integration regression covers page bytes and checkpoint behavior.

Acquisition `489bc54d-4194-4b71-9829-a379893cbc4b` used three requests: page assets `6861f0f3-3b3c-4932-ac9c-d9f1f3b35201` and `7ed36159-0492-4fa4-b307-3b4357620189` each contain one JSON row (103 bytes each), followed by empty response asset `5197058a-06b7-4e1c-84b2-669ceb11829b` (3 bytes). All locations passed integrity verification: `625827a8-a611-4c66-9d2e-123defaaec21`, `bef67f9c-0787-40ed-9d1d-f9f06c8951bc`, and `69b26f0f-c01e-43b9-bee5-2d75f8069146`. Bronze executions `4274bdd8-8a6f-4d45-af61-a9a745e8562d` and `68d4ae1d-f731-42b2-b84a-63fa926cebd8` completed discovery and profiling for the two one-row pages. Raw packages `b567be89-1b3d-5879-ad62-9f82fd0c06ca` and `b85546e1-478a-5de2-bf4c-75db9124b082` passed descriptor and fixity validation. This demonstrates bounded offset pagination for a snapshot slice, not a source-provided incremental checkpoint. No delivery destination or publication policy was configured.

Current retained controls serialize the Airflow DAG: one active run and one I/O pool slot. Multiple datasets were not processed concurrently, failure isolation under concurrency was not tested, web-discovered resource handoff and columnar processing remain undemonstrated. GitLab runner and S3 backend execution remain unverified. M09/M10 remain in progress; the current evidence does not establish broader scale boundaries or milestone acceptance.


## M09/M10 runtime, concurrency, and bounded capacity closeout (2026-12-12)

### Optional format runtime

The retained Airflow image now installs the existing `excel` (`openpyxl 3.1.5`) and `columnar` (`pyarrow 23.0.1`) extras; no new dependency was introduced. The retained ONS asset `b2f11b78-9d38-403e-a8b0-5a542516cc30` is 285,345 bytes. `discover` reported `xlsx`, complete discovery, worksheet `Dataset`, 129 declared rows, and successful profiling. Bronze execution `44596d10-26ba-4958-8831-6312a5175346` succeeded with verified source integrity; its stage outcomes were discovery complete, profiling succeeded, quality partial. The configured SCB `Region` rule was not applicable and skipped/unknown, so no ONS quality claim is made. Evidence asset `59eaf23a-1654-44f4-8e74-d40ca397961f` was integrity-verified.

A deterministic local Parquet fixture at `/tmp/dataris-capacity.parquet` contained 3 rows, 2 fields, and 731 bytes. `pyarrow` wrote it; the Dataris discovery API returned detected format `parquet`, exact row count 3, declared `int64` and `string` fields, and complete read-only inspection. It was a runtime discovery fixture, not a registered production dataset or quality assessment.

### Concurrent Airflow execution and backpressure

For the bounded exercise, two independent DAG definitions were loaded against the retained PostgreSQL registry: NASA zonal and ONS CPIH. NASA used its configured GISTEMP asset/project/destination and registered package `fe5dbd67-47c5-5a11-966f-ce2bc18be8c6`; ONS used asset `b2f11b78-9d38-403e-a8b0-5a542516cc30`, dataset `54ad66b4-f6a7-4f23-b18e-e8254a97d392`, and its own Bronze config. Run `manual__m10_nasa_clean` (Airflow DAG `dataris_registered_dataset`) completed authorized publication and readback. Run `manual__m10_ons_clean` (DAG `dataris_ons_cpih`) completed asset resolution, full integrity verification, Bronze processing, and processing completion; package and publication were explicitly skipped because no destination was configured. These were independent asset, dataset, project, evidence, and policy contexts.

Failure isolation: `manual__m10_failure_isolation` intentionally supplied nonexistent package `does-not-exist` to ONS delivery-only resolution; that run failed before any write. Concurrent NASA run `manual__m10_failure_peer` completed package handling, publication, and readback. Earlier diagnostic failures were preserved in Airflow history and revealed/fixed the processing-only terminal path. Backpressure: with native pool `dataris_io` temporarily set to one slot, ONS `process` occupied capacity from 11:15:41.7 to 11:15:45.7 UTC while NASA `package` remained scheduled; NASA began that task at 11:15:45.7 and completed publication/readback. Both runs succeeded. Pool was restored to one slot and retained workflow configuration to its original SCB DAG; temporary DAG rows were removed using Airflow's scoped DAG delete command. Per-source rate limits were unchanged.

### Measurement scope and capacity boundary

| Workload | Input / rows | Measured execution | Resource evidence |
| --- | --- | --- | --- |
| ONS acquisition (prior retained run) | 285,345 B | 1.16 s transfer; 3.58 s CLI/container | about 246 kB/s |
| ONS discovery/profiling/Bronze | 285,345 B; 129 declared worksheet rows | prior Bronze ~4.1 s Airflow task; latest execution succeeded | no isolated peak process sample |
| Parquet discovery fixture | 731 B; 3 rows, 2 columns | API call <1 s on retained container | peak process memory not captured |
| NASA repeat DAG (prior evidence) | 10,183 B | acquisition 2.93 s, verify 3.56 s, process 2.52 s, package 4.26 s, publish 4.01 s, retrieve 1.75 s | prior cgroup highs: scheduler 526 MiB, API 471 MiB, DAG processor 260 MiB, metadata DB 80 MiB |
| Concurrent spot sample | NASA and ONS | overlap established; ONS full run about 30 s including Airflow queue/startup | Docker point sample after run: scheduler 297.8 MiB/1.72% CPU, API 430.9 MiB/0.15%, DAG processor 175.1 MiB/0.93%, Airflow PostgreSQL 178 MiB/8.28%; sample is not a peak |

Dataris DB config remains pool size 5 plus overflow 5; workload maximum concurrent connections was not reliably sampled. Existing package storage observation is 286,977 bytes for the ONS raw package. No repeated measurements at 1/10/100 MiB were taken: registered Bronze is bounded by 10 MiB scan bytes and 100,000 rows, acquisition by 100 MB, and only sub-megabyte retained source inputs were available. Process peak memory, sustained CPU, connection maxima, benchmark failure/retry distributions, and storage amplification curves remain unmeasured. Therefore supported capacity is two independent single-host DAG workflows under a two-slot pool demonstration, with backpressure at one slot; it does not establish a production throughput SLO or support for large catalog counts.

Repeatability remains grounded in prior retained evidence: `manual__m10_repeat_zonal` reused the same 10,183-byte NASA source asset, created fresh processing evidence because reuse eligibility is unknown, and published a new immutable package with full readback; ONS repeat acquisition reused the same hash/asset. NYC's three page assets show offset pagination (two one-row pages plus empty terminator), not a source-provided incremental checkpoint. No source downloads were repeated for this closeout.

No database, migration, registry, collector, or publication implementation changed. GitLab runner execution and S3 compatibility remain explicitly unverified. M11 Silver and M12 Gold remain not started.
