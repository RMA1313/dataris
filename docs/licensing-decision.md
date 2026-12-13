# Software licensing decision brief

**Decision required:** the repository owner must select and authorize a software license before public distribution. No license is applied by this brief. Dataris must not be represented as legally open source while the decision is pending.

## Candidate approaches

| Option | Typical fit | Contribution and distribution implications |
| --- | --- | --- |
| MIT or BSD-3-Clause | Simple permissive reuse | Allows broad redistribution, including proprietary derivatives, subject to notice/conditions; contributors generally grant broad rights through the license. Does not require derivative source publication. |
| Apache-2.0 | Permissive reuse with explicit patent terms | Includes an express contributor patent license and patent-termination provision, plus notices and license text obligations. Often useful when patent clarity matters. |
| GPL-3.0-only or GPL-3.0-or-later | Strong copyleft for distributed derivatives | Distribution of covered modified/combined works generally carries corresponding-source and license obligations. Contributor copyright/patent terms and compatibility need review. |
| AGPL-3.0-only or AGPL-3.0-or-later | Copyleft that also addresses modified network service use | Adds source-offer obligations for users interacting with a modified covered program over a network, subject to the license's scope and terms. Compatibility and deployment model warrant legal review. |

These are decision categories, not legal advice or a recommendation. Confirm owner authority and contributor ownership/assignment or inbound license policy before selection. If multiple contributors have already supplied code, identify their rights and any applicable agreements before relicensing.

## Dependency and data considerations

`pyproject.toml` pins direct runtime dependencies and `uv.lock` resolves transitive packages. This release preparation has not completed a license-by-license legal review of the full dependency graph. Before selecting a license, generate and review a current inventory of direct and transitive dependency licenses and notices, verify each package's upstream terms, and assess compatibility with the chosen distribution model. Dependency licenses do not license Dataris itself.

The M13-C CSV inputs are original synthetic demonstration values created for this project; their demonstration configuration records CC0-1.0 permission for those data. That statement does not license Dataris software. Third-party datasets are separate: public accessibility is not redistribution permission. Establish and record source-specific rights before packaging or publishing any such data. NASA comparison data remains publication-restricted in the retained pilot.

## Owner review checklist

- Confirm copyright ownership and any existing contributor agreements or third-party code.
- Review current direct/transitive dependency licenses and required notices.
- Choose a license and contribution terms deliberately, including patent expectations and source-sharing policy.
- Authorize adding the selected license text and updating public status language.
- Keep dataset terms and demonstration-data permission documented separately.
