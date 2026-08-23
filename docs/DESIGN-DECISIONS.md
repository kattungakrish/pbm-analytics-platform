# Generator Design Decisions

Decision records for the [generator schema design (Task group B)](TASKS.md). Rule: **decide first, then compare** — fill in "How the work system handles it" only *after* the decision is written. The comparison is the learning; looking first turns design into transcription.

---

## B1 — Entity set and deliberate omissions

**Tables in:**

| Table | One-line purpose |
|---|---|
| | |

**Left out (real PBM systems have these):**

| Omitted | Acceptable simplification or realism problem? Why? |
|---|---|
| Eligibility spans | |
| Group/employer hierarchy | |
| Benefit design detail | |
| Accumulators (deductible/OOP) | |
| | |

---

## B2-1 — Enrollment history: separate table or attributes on the member row?

**The tension:** real systems do both; one of them is what your SCD Type 2 snapshot (dbt 2.6) will have to work against.

- **Chose:**
- **Rejected:**
- **Because:**
- **How the work system handles it** *(fill in after deciding)*:
- **Do I differ, and does the difference worry me?**

## B2-2 — Claims: header + line tables, or flat?

**The tension:** flat claims make the Kimball 1.3 claim-line vs claim-header grain decision moot. What does a real adjudication system produce?

- **Chose:**
- **Rejected:**
- **Because:**
- **How the work system handles it** *(after deciding)*:
- **Do I differ, and does the difference worry me?**

## B2-3 — PA state history: milestone columns per request, or one row per state transition?

**The tension:** the operational system produces one; the accumulating snapshot wants the other. That gap is what Kimball's pattern bridges — if the source already emits the warehouse shape, there's nothing to bridge.

- **Chose:**
- **Rejected:**
- **Because:**
- **How the work system handles it** *(after deciding)*:
- **Do I differ, and does the difference worry me?**

## B2-4 — Reversed claims: status flag, negative-amount offsetting row, or separate reversals table?

**The tension:** all three exist in practice; each hands staging a different transformation problem. Which problem do you want to have to solve?

- **Chose:**
- **Rejected:**
- **Because:**
- **How the work system handles it** *(after deciding)*:
- **Do I differ, and does the difference worry me?**

---

## Other decisions worth recording

*(A2 specialty–drug correlation call goes here, plus anything else that closed a real fork.)*

| Decision | Choice | Why |
|---|---|---|
| Prescriber specialty ↔ drug correlation | | |
| | | |

---

## B3 — Constraint check (before any generation code)

- [ ] **Source shape, not warehouse shape** — natural keys only, no surrogates. Could this pass for a real claims-system extract?
- [ ] **Normalized-ish** — separate tables, FK relationships, not pre-joined, not textbook-3NF-tidy either.
- [ ] **Reproducible** — one RNG seed drives the whole run.

---

> Post-convergence: when the dbt build contradicts any decision above, the revision goes to [design-revisions.md](../../design-revisions.md) — expected and valuable, not failure.
