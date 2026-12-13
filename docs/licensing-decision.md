# Software licensing decision brief

**Decision:** Dataris-owned software is licensed under Apache-2.0 for the 0.1.0 release. The canonical license text is in the repository `LICENSE` file. This decision does not grant rights to third-party data or branding assets.

## Candidate approaches

| Option | Typical fit | Contribution and distribution implications |
| --- | --- | --- |
| MIT or BSD-3-Clause | Simple permissive reuse | Allows broad redistribution, including proprietary derivatives, subject to notice/conditions; contributors generally grant broad rights through the license. Does not require derivative source publication. |
| Apache-2.0 | Permissive reuse with explicit patent terms | Includes an express contributor patent license and patent-termination provision, plus notices and license text obligations. Often useful when patent clarity matters. |
| GPL-3.0-only or GPL-3.0-or-later | Strong copyleft for distributed derivatives | Distribution of covered modified/combined works generally carries corresponding-source and license obligations. Contributor copyright/patent terms and compatibility need review. |
| AGPL-3.0-only or AGPL-3.0-or-later | Copyleft that also addresses modified network service use | Adds source-offer obligations for users interacting with a modified covered program over a network, subject to the license's scope and terms. Compatibility and deployment model warrant legal review. |

The Apache-2.0 selection is the project owner's release decision. Third-party components remain under their own licenses and notices.

## Dependency and data considerations

`pyproject.toml` declares runtime and optional dependencies; `uv.lock` resolves their transitive packages. The Dataris source and wheel artifacts do not bundle these third-party packages or their native libraries. Their separate upstream distributions retain their own terms; see `THIRD-PARTY-NOTICES.md` for the artifact boundary. A downstream distributor that bundles dependencies must satisfy the notices and license terms applicable to those bundled components.

The M13-C CSV inputs are original synthetic demonstration values created for this project; their demonstration configuration records CC0-1.0 permission for those data. That statement does not license Dataris software. Third-party datasets are separate: public accessibility is not redistribution permission. Establish and record source-specific rights before packaging or publishing any such data. NASA comparison data remains publication-restricted in the retained pilot.

Keep synthetic demonstration-data permission separate from this software license. Restricted third-party datasets and unverified branding assets are excluded from release distributions.
