# 16 — Frontend Implementation Roadmap (FP-00 through FP-17)

Each package specifies objective, prerequisites, scope, out-of-scope, modules, key outputs, and acceptance. Only **FP-00** and **FP-01** are executed in this milestone.

| Pkg | Title | Prereq | Modules | Core Deliverables | Status |
|---|---|---|---|---|---|
| **FP-00** | Product baseline & audit | — | All | Product v1 docs, 9 diagrams, CAPABILITIES.csv, FRONTEND_BACKLOG.csv, gap analysis | **Executing** |
| **FP-01** | Integrated simulation environment | FP-00 | All (foundation) | Single-world deterministic seed (1/30/6/5/12/80/45/25/240/18), 17 personas, 22 scenarios, visibility projections, commands, PreviewControlPopover, integrity tests | **Executing** |
| **FP-02** | Shell & information architecture | FP-01 | M01, M02 | Role/context-aware internal, project, and customer shells | Planned |
| **FP-03** | Organizations, teams & users | FP-02 | M02 | Org, teams, members, skills, capacity, handover UI | Planned |
| **FP-04** | Role-aware home & workspace | FP-02 | M01 | 7 experience homes (E01–E07), inbox, calendar, notifications | Planned |
| **FP-05** | Project & task management | FP-03 | M07 | List/board/calendar views, phases, dependencies, milestones, blockers | Planned |
| **FP-06** | Source atlas | FP-02 | M08 | Publishers, sources, assessments, drift, alternatives | Planned |
| **FP-07** | Data catalog & asset experience | FP-06 | M09 | Org-wide catalog, 12 modalities dossier, versions, files | Planned |
| **FP-08** | Requirements & coverage | FP-05, FP-07 | M05, M06 | Requirement hierarchy, inventory matching, gap matrix | Planned |
| **FP-09** | Data development planning | FP-08 | M03 | Opportunities, supply planning, reuse/cost analysis | Planned |
| **FP-10** | Acquisition | FP-06, FP-07 | M10 | Upload, URL/API/crawl honest gates, incremental history | Planned |
| **FP-11** | Engineering workspace | FP-07, FP-10 | M11 | Recipes, transformations, Gold, pipelines, runs, schedules | Planned |
| **FP-12** | Data governance & quality | FP-07, FP-11 | M12, M13 | Rules, evaluations, issues, remediation, glossary, lineage graph | Planned |
| **FP-13** | Customer & demand management | FP-08 | M04, M16 | Customer profiles, requests, feasibility, agreements, change requests | Planned |
| **FP-14** | Data products & delivery | FP-12, FP-13 | M14, M15 | Products, versions, packages, publications, deliveries, acceptances | Planned |
| **FP-15** | Customer portal | FP-02, FP-14 | M04, M15, M16 | Full independent external customer experience | Planned |
| **FP-16** | Reporting & platform admin | FP-03, FP-14 | M17, M18 | Executive intelligence, storage, quotas, health, audit, settings | Planned |
| **FP-17** | End-to-end validation | FP-03–FP-16 | All | Full J01–J28 UI journeys, visual QA, WCAG 2.2 AA, security & perf | Planned |

> **Mock policy:** Every package keeps Connected Mode 100% honest (zero fake API calls, zero fallback). Simulation-only capabilities are marked explicitly until backend APIs ship.
