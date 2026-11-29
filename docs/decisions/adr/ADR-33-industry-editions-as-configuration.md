# ADR-33: Industry Editions as Configuration

## Status
PROPOSED

## Context & Problem Statement
The Product Owner confirmed (`Q24`) that hospital, school, factory, and office customers should each feel they are using software made for their industry — but as a **workforce** product, not an industry ERP. Today the web app hardcodes words such as "Employee" in about 21 files, and the tenant has no notion of industry.

Requirements: `EDN-01`–`EDN-06`, `PLT-13`. Module: M22.

## Decision Drivers
- One attendance / leave / payroll engine; correctness must not fork per industry (invariants 3–6).
- Adding a new edition (retail, security) should be data, not a code branch.
- Web and the upcoming React Native app must look consistent.

## Considered Options
1. **Edition as configuration**: an edition definition supplies a terminology dictionary, navigation, dashboard widgets, default enabled features, and default policy/shift templates. Clients render from tenant config.
2. Separate frontend apps per industry over one API.
3. Per-industry code branches inside services (`if edition == HOSPITAL`).

## Decision Outcome
Chosen option: **Option 1**, because it keeps one UI codebase per platform (web, mobile) and one engine, while still letting each industry see its own words and screens. Option 2 multiplies frontend work by the number of editions; option 3 leaks industry logic into the engines and violates `EDN-05`.

Shape:
- Edition definitions versioned in the repo (e.g. `backend/app/editions/<edition>.json`) and loaded into a platform table; tenant may override individual labels later.
- Terminology keys are stable (`term.employee`, `term.branch`, `term.shift`…); the web app uses a `t("term.employee")`-style helper instead of literal words.
- Industry-only screens (e.g. Education student attendance, M23) are normal modules behind feature flags (`ADR-32`), switched on by the edition's defaults.
- Behaviour differences (e.g. hospital 36-hour duty credit) come from policies (M06) seeded by the edition's templates, never from `edition` checks in engines.

### Positive Consequences
- New edition = new definition file + templates + optional modules.
- Same translation mechanism later serves Hindi/regional languages.

### Negative Consequences / Trade-offs
- One-time refactor of hardcoded labels in the web app.
- Editions can only differ as much as configuration allows; deep industry features still need real modules (planned as Release 7).

## Validation & Verification Plan
- Lint/test: no hardcoded terminology words in `frontend/src` outside the dictionary (simple grep check in CI).
- Test: same punches + policies → identical attendance results under every edition.
- Snapshot test of navigation per edition.

## References
- Requirement IDs: `EDN-01`–`EDN-06`, `PLT-13`
- Related ADRs: `ADR-32`, `ADR-34`
- Decisions: `Q24`, `Q30`, `Q31`
