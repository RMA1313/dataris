# First-use synthetic demonstration

This procedure uses the original synthetic fixtures in [`config/demonstrations/m13c/`](../config/demonstrations/m13c/). It exercises registration, HTTP acquisition, preservation, Bronze processing, Silver transformation and acceptance, Gold integration and acceptance, versioned product registration, packaging, local publication, and persisted retrieval. The six rows contain illustrative synthetic values and no third-party source content. The fixture README records their CC0-1.0 demonstration-data permission; this does not license the Dataris software.

The checked-in M13-C settings contain IDs, a historical Docker host endpoint, and retained pilot paths. They are operational evidence, not portable instructions. Run the procedure below against the isolated clean local database deployment in [operations: Clean local database first use](../airflow/README.md#clean-local-database-first-use). It assumes its `.env`, local certificate/database volumes, and `database.yml` have been created and migrations applied. Use a disposable checkout or preserve pre-existing ignored local files as instructed there. Docker Compose and `uv` are required.

## Start the fixture server

In a second terminal from the repository root, serve the exact owned fixture directory on loopback:

```sh
python -m http.server 38091 --bind 0.0.0.0 --directory config/demonstrations/m13c
```

For Windows PowerShell:

```powershell
python -m http.server 38091 --bind 0.0.0.0 --directory config/demonstrations/m13c
```

The Compose runtime reaches the host through `host.docker.internal`; confirm that name resolves in the local Docker environment. If it does not, use a host-supported Docker gateway mapping or run the workflow directly from a host Python environment with PostgreSQL and storage paths configured. Keep this short-lived server limited to trusted local development.

## Register and acquire

In the repository terminal, validate then register the fixture bundle against the local database. Registration writes database state; the first command is a read-only plan:

```sh
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm dataris registry --database-config /run/config/deploy/database.example.yml plan --file /run/config/config/demonstrations/m13c/registry.json --json
docker compose --project-name dataris-quickstart --env-file .env -f compose.yaml --profile runtime run --rm dataris registry --database-config /run/config/deploy/database.example.yml apply --file /run/config/config/demonstrations/m13c/registry.json --json
```

The registry file uses stable demonstration identities and a host URL. With the checked-in bundle the host endpoint is `http://host.docker.internal:38091`; edit a local copy if your Docker host requires another address. Keep the two source URLs and distribution URLs consistent, and review the plan before applying.

The owned configs are reproducible inputs, but some contain historical asset and acceptance IDs. For a clean registry, make a local working copy of `config/demonstrations/m13c/`, register two local storage roots using `dataris storage register-root --file <root-config.json>`, and update `registry.json` source/distribution URLs if needed. Register the roots with roles `preserved_data` and `evidence`, then apply the registry plan. Use `storage acquire <distribution-id> --storage-id <preserved-storage-id>` twice; run Bronze with `bronze.json` and the evidence root. Record the returned Bronze execution and evidence asset IDs. Run Silver with `silver-global.json` or `silver-reference.json`, an output root, then `silver quality` with its matching quality config and evidence root. Use the generated asset/execution/quality evidence IDs in `acceptance evaluate` with the corresponding `silver-acceptance-*.json` policy. The corresponding acceptance IDs and Silver asset IDs must replace the historical input bindings in `gold-integration.json`.

Run `gold integrate --configuration <gold-integration.json> --output-storage-id <output-root-id>`, then `gold quality` with `gold-quality.json`, the returned integration execution ID, and the same integration config. Evaluate its quality evidence using `gold-acceptance.json`; replace the historical Gold asset and acceptance bindings in a local copy of `product.json`, then run `product register`. Configure a local package destination root, run `package build` for the accepted Gold product, and register the delivery destination and policy in a local copy of `destination.json` with `delivery destination`. Finally run `delivery publish` with the returned package and destination IDs and the demonstration subject. Check each command's current flags with `dataris <command> --help`; this sequence is deliberately manual because generated IDs and reviewed policies are explicit inputs. Review each stage outcome and acceptance evidence before proceeding; a successful execution alone is not acceptance or publication authorization.

Retrieve evidence through the CLI result commands: `storage acquisition`, `bronze result`, `silver result`, `gold result`, `acceptance show`, `product show`, `package inspect`, and `delivery show`. The resulting assets are local preserved source files, immutable derived Parquet, evidence records, a versioned Gold product, a validated package, and an authorized local publication. They are not scientific observations.

The existing completed M13-C run is documented in [ROADMAP](../ROADMAP.md), including its exact IDs, checksums, accepted decisions, package and publication outcome. Replaying the historical run verbatim against a new database is not the same as reproducing its identifiers. No NASA data is part of this demonstration.
