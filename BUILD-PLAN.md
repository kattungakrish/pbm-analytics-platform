# PBM Analytics Platform — Build Plan

**This document supersedes all earlier versions.** One repo structure, one file manifest, numbered tasks with the artifact named at each step.

**Repo:** `pbm-analytics-platform`

---

## Repo structure — the canonical version

```
pbm-analytics-platform/
├── README.md
├── BUILD-PLAN.md                    ← this file
├── .gitignore
├── config/
│   └── generation.yml
├── notebooks/
│   └── explore_pharm_classes.ipynb
├── generator/
│   ├── src/
│   │   ├── reference/
│   │   │   ├── acquire_ndc.py
│   │   │   ├── acquire_nppes.py
│   │   │   ├── load_ndc.py
│   │   │   ├── load_nppes.py
│   │   │   └── filter_drugs.py
│   │   ├── entities/
│   │   │   ├── plans.py
│   │   │   ├── members.py
│   │   │   ├── claims.py
│   │   │   └── prior_auth.py
│   │   ├── messiness.py
│   │   ├── validate.py
│   │   └── run.py
│   └── tests/
├── dbt/
├── airflow/
├── analytics/
│   ├── sql/
│   └── python/
├── docs/
│   ├── DATA-SOURCES.md
│   ├── DESIGN-DECISIONS.md
│   └── design-revisions.md
└── data/                            ← gitignored
    ├── raw/
    └── output/
```

`docs/` at repo root, not inside `generator/`. Ignore any earlier document that said otherwise.

---

## Phase 0 — Repo setup

### 0.1 Initialize

```bash
mkdir pbm-analytics-platform && cd pbm-analytics-platform
git init
mkdir -p config notebooks generator/src/{reference,entities} generator/tests \
         dbt airflow analytics/{sql,python} docs data/{raw,output}
```

**Artifact:** directory tree above.

### 0.2 .gitignore

```gitignore
data/
*.csv
*.parquet
*.txt
*.zip
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ipynb_checkpoints/
.env
profiles.yml
dbt/target/
dbt/dbt_packages/
dbt/logs/
airflow/logs/
airflow.db
.DS_Store
.vscode/
```

**Artifact:** `.gitignore`

### 0.3 First commit

```bash
git add .gitignore
git commit -m "Initial commit: project structure"
git remote add origin <your-repo-url>
git push -u origin main
git checkout -b kkatting/generator-v1
```

**Done when:** repo exists on GitHub, working branch created.

---

## Phase 1 — Generator

Nine artifacts. Five Python modules, one notebook, three hand-written files.

### 1.1 — Acquire NDC data

**Build:** `generator/src/reference/acquire_ndc.py`

Downloads the FDA NDC Database File zip, extracts to `data/raw/ndc/`. Two files land: `product.txt` (~120k drugs), `package.txt` (~250k packages). Tab-delimited despite the extension.

Source: `https://www.fda.gov/drugs/drug-approvals-and-databases/national-drug-code-directory`

Use the file download, not the API — the API is for single-record lookup.

**Done when:** running the script produces both files in `data/raw/ndc/`.

### 1.2 — Acquire NPPES data

**Build:** `generator/src/reference/acquire_nppes.py`

Downloads and extracts to `data/raw/nppes/`.

Source: `https://download.cms.gov/nppes/NPI_Files.html`

**Use the weekly incremental, not the full monthly file.** Full is 1.15GB zipped / ~9GB extracted and frequently fails to decompress. You need a few thousand providers; the weekly gets you there at a fraction of the size. If you do use the full file, `curl -C - -O` so interrupted downloads resume.

**Done when:** NPPES CSV extracted successfully.

### 1.3 — Explore pharmacologic classes

**Build:** `notebooks/explore_pharm_classes.ipynb`

Run once, read the output, extract patterns by hand into config. Not consumed by anything downstream.

Load `product.txt` with `encoding='latin-1'` and `dtype=str`. Split `PHARM_CLASSES` on semicolons, count frequency across all products, print the top 100.

What you're looking for: the actual EPC strings, which don't match clinical vocabulary. `[EPC]` is Established Pharmacologic Class and is what you want; `[MoA]`, `[PE]`, `[CS]` are orthogonal axes that will duplicate your grouping if included.

Note that frequency here is *product count*, not dispensing volume — generics inflate it heavily.

**Done when:** you have a ranked list of EPC strings on screen and have identified which correspond to the classes you want.

### 1.4 — Decide the drug universe ⚠️ your decision

**Build:** the drug universe section of `docs/DESIGN-DECISIONS.md`

**The question:** which drugs exist in your dimension, and how often is each prescribed? Two separate decisions — filtering and weighting.

Full 120k NDCs gives a realistic messy dimension but ~95% orphan rows at 50k claims. A filtered set means everything gets used but the dimension is unrealistically clean. Real PBM data looks like the middle: full drug master, 80% of fills concentrated in a few hundred NDCs.

Target ~200–400 NDCs for the concentrated set:

*High-volume chronic (~70% of claims):* statins, oral antidiabetics, ACE inhibitors/ARBs, beta blockers, PPIs, SSRIs/SNRIs, levothyroxine

*Mid-volume for texture:* antibiotics (acute fills — short supply, seasonal), inhaled respiratory (device forms), anticoagulants (brand-dominant, PA-common)

*Specialty for cost skew:* insulins, GLP-1s, autoimmune biologics, oncology orals

Some classes won't map cleanly to EPC strings. Build a generic-name fallback — GLP-1s especially have inconsistent class fields.

**Record format:** chose / rejected / why / **would change my mind if**. That last field is what makes the record worth revisiting.

**Done when:** `docs/DESIGN-DECISIONS.md` has this entry with all four fields.

### 1.5 — Write config

**Build:** `config/generation.yml`

```yaml
seed: 42

volume:
  n_members: 3000
  claims_per_member_per_year: 17

drug_universe:
  mode: filtered              # filtered | full  ← the scaling switch
  filtered:
    epc_patterns:
      - "HMG-CoA Reductase Inhibitor"   # statins
      # one comment per pattern explaining intent
    generic_name_fallback:
      - semaglutide
      - tirzepatide
    max_ndcs_per_class: 25
  weighting:
    mode: class_weighted      # uniform | class_weighted
    class_weights:
      statins: 100
      thyroid: 95
      oncology_oral: 1
```

Patterns come from 1.3, not from memory. Volume parameterized from day one — flipping `mode: full` and raising `n_members` is the only change needed to scale to 5M claims.

**Done when:** config committed, patterns derived from actual data.

### 1.6 — Load NDC reference

**Build:** `generator/src/reference/load_ndc.py`

Reads both files, joins on `PRODUCTNDC`, returns a package-level DataFrame.

Two read-side requirements, both non-negotiable:

`encoding='latin-1'` — the files aren't UTF-8 and you'll hit a decode error midway otherwise.

`dtype=str` on all code columns — NDCs have leading zeros. Pandas infers integers and strips them, and `00093-1049` becoming `931049` is unrecoverable corruption, not messiness.

**Why package-level:** the 11-digit NDC on real claims lives in `package.txt`. Product NDCs are 9-digit. Claims reference packages. Package descriptions are free-text and inconsistent (`30 TABLET in 1 BOTTLE` vs nested carton descriptions) — good, that's real staging work.

Package size also drives day supply — 30-count supports a 30-day fill. That's where realistic refill cadence comes from.

Consider caching the joined result to parquet in `data/raw/` so you're not re-joining on every dev run.

**Done when:** returns a DataFrame with correct NDC strings and package descriptions attached.

### 1.7 — Load NPPES reference

**Build:** `generator/src/reference/load_nppes.py`

Returns two DataFrames — prescribers and pharmacies.

Split on Entity Type Code: `1` = individual (prescribers), `2` = organization (pharmacies with pharmacy taxonomy). Keep taxonomy codes; they encode specialty. Filter to a workable subset — a few thousand prescribers, a few hundred pharmacies.

**Optional decision:** should prescriber specialty correlate with what they prescribe? A cardiologist prescribing statins is realistic; a dermatologist prescribing insulin isn't. Requires a specialty-to-class mapping. Defer to v2 if you want, but record the decision.

**Done when:** two filtered DataFrames with taxonomy retained.

### 1.8 — Filter to working drug universe

**Build:** `generator/src/reference/filter_drugs.py`

Takes the loaded NDC table and config, applies EPC pattern matching plus generic-name fallback, returns the working universe with class labels and dispensing weights attached.

**This is the single output of the reference work.** Everything before it is scaffolding.

**Done when:** calling `filter_drugs()` returns a few hundred NDCs ready for claims generation to sample from.

### 1.9 — Document sources

**Build:** `docs/DATA-SOURCES.md`

Per source: URL, download date, file names, filters applied, row counts before and after, known quirks (encoding, dtype traps).

Committed. The data files are not.

**The contract:** someone clones the repo, reads this, runs the acquisition scripts, reproduces your exact raw dataset. If that doesn't hold, it's a reproducibility bug — not a reason to commit CSVs.

**Done when:** file complete for NDC and NPPES.

---

### ⚠️ Checkpoint: schema decisions before generation code

Four decisions that determine whether the warehouse build is real work or trivial. Record each in `docs/DESIGN-DECISIONS.md` using the same four-field format.

**Enrollment history — separate table or member attributes?** Real systems do both. Which produces the source shape your SCD Type 2 snapshot needs?

**Claim header and line — separate or flat?** This determines whether your grain decision has teeth. Flat claims make claim-line vs claim-header moot. What does a real adjudication system emit?

**PA state history — milestone columns or one row per transition?** An operational system produces one; your accumulating snapshot wants the other. That gap is what the pattern exists to bridge. Don't accidentally make the source warehouse-shaped.

**Reversed claims — status flag, offsetting negative row, or separate table?** All three exist in practice. Each creates a different downstream problem.

You report against a real PBM transactional database at work. Decide independently first, *then* compare against what you know. The comparison is where the learning is.

**Also record here — realism principles, applied throughout generation:**

*Preserve information on read, inject messiness on write.* Anything lost at ingestion is a bug. Anything added on output is a problem handed deliberately to staging.

*Messiness that survives in production is messiness the operational system doesn't depend on.* Join keys, amounts, status codes, workflow dates stay clean. Descriptive attributes, formatting conventions, denormalized copies drift freely. Nobody's blocked by `SMITH, JOHN` versus `John Smith` — nothing joins on names.

*Extract-timing artifacts are a third category.* Orphan records would be an operational bug but appear constantly because tables were pulled at different moments. Model them; document them as distinct.

**Done when:** four decisions recorded, realism principles written.

---

### 1.10 — Generate plans

**Build:** `generator/src/entities/plans.py`

Small table. Tier structures, deductibles, copay rules. Derive realistic patterns from CMS formulary reference if you pulled it.

### 1.11 — Generate members

**Build:** `generator/src/entities/members.py`

3k members. Demographics, plan assignment, enrollment start. Static for v1 — plan changes come in v2.

Include a few attributes you won't use downstream. Real source systems always have unused columns.

### 1.12 — Generate claims

**Build:** `generator/src/entities/claims.py`

~50k claims joining members → drugs → pharmacies → prescribers.

**Distribution shape matters more than volume.** Claims per member right-skewed — most few, a small number many. Amounts right-skewed — specialty rare and expensive. Generic dispensing 85–90%. Fill dates clustering into monthly refill patterns from day supply, not uniform random.

Uniform distributions everywhere make Phase 4 analytics look fake.

Output as CSV, not parquet. Less convenient, more realistic as a source extract, and the type inference problems are part of what makes staging real work.

### 1.13 — Inject messiness

**Build:** `generator/src/messiness.py`

V1 gets light injection: inconsistent date formats across tables, some nulls in nullable fields, name capitalization variance, trailing whitespace, mixed NDC formats (11-digit, hyphenated, inconsistently padded).

Every injected quirk should map to a specific dbt test or staging transformation later. Mess that's never handled is decoration.

### 1.14 — Validate

**Build:** `generator/src/validate.py`

Referential integrity, row counts, distribution sanity checks. Runnable after every regeneration.

Also SV3 Python work — Pydantic for output schema contracts, pytest for generation logic.

### 1.15 — Orchestrate

**Build:** `generator/src/run.py`

Single entry point: load config, acquire if needed, generate everything, inject messiness, validate, write to `data/output/`.

**Done when:** `python -m generator.src.run` produces a complete, validated dataset reproducibly from seed.

---

## Generator v1 exit criteria

- [ ] Repo initialized, `.gitignore` set, first commit pushed
- [ ] NDC and NPPES acquired via scripts
- [ ] Class exploration notebook run, patterns extracted
- [ ] Drug universe decision recorded (four fields)
- [ ] Config driving everything, no hardcoded volumes
- [ ] Reference loaders returning clean DataFrames
- [ ] `filter_drugs()` returning the working universe
- [ ] Four schema decisions recorded
- [ ] Realism principles documented
- [ ] Plans, members, claims generating
- [ ] Light messiness injected
- [ ] Validation passing
- [ ] `run.py` reproducible from seed
- [ ] `DATA-SOURCES.md` complete

**Effort:** ~15 hours. **Blocks:** dbt warehouse build (Phase 2).

---

## Generator v2 — later, not now

Build incrementally, each piece before the phase that needs it. You'll understand source-shape requirements far better after writing staging models.

| Piece | Before | Why |
|---|---|---|
| Plan-change events | dbt snapshots | Without members switching plans, SCD Type 2 has nothing to track |
| Prior auth lifecycle | Accumulating snapshot work | Design and generation should inform each other |
| Reversals, richer skew | Phase 4 | Analytics realism |
| Heavy mess injection | Whenever staging should be harder | Orphans, duplicates, encoding inconsistency |

**Effort:** ~15 hours.

---

## Phase 2 — Warehouse

dbt on Snowflake. Snowflake trial is 30 days / $400 credits — start it when you're ready to use it.

**Schemas:** `RAW`, `DEV`, `CI`, `PROD`. Load generator output via stages and `COPY INTO`.

**dbt structure:** `staging/` handles the mess — type casting, NDC normalization, name standardization, dedup. `intermediate/` where transformations get complex. `marts/` implements the dimensional model: `fct_pharmacy_claims`, `fct_prior_auth`, `fct_enrollment_snapshot`, plus six conformed dimensions.

**Testing:** uniqueness and not-null on every surrogate key, relationships on every FK, `accepted_values` on status and tier columns, `dbt_expectations` for amount ranges, custom generic tests for domain rules (no future service dates, paid >= submitted).

**CI/CD:** feature branches, PRs with real descriptions, GitHub Actions running `dbt build --select state:modified+` against the CI schema. Failing tests block merge.

**Incremental and snapshots:** claims fact incremental with merge strategy; member dimension snapshot for SCD Type 2. Needs generator v2 plan-change events.

Expect implementation to contradict some Phase 1 design. Record it in `docs/design-revisions.md` — that divergence is the most useful output of this phase.

**LLM transformation:** dbt Python model classifying free-text claim rejection reasons via LLM. Incremental so unchanged rows aren't re-called. Cost estimated before running at volume. Fallback for malformed output.

**Contracts and docs:** contracts on marts, break one deliberately to confirm dbt catches it. Docs site, source freshness, exposures.

**Effort:** ~25–30 hours.

---

## Phase 3 — Orchestration ← shippable milestone

Airflow locally via Astro CLI. DAG: source freshness → dbt build → dbt test → notify. Cosmos generates tasks from the dbt DAG rather than hand-writing BashOperators. Retries, failure alerting, backfill strategy.

**This is where the project becomes complete.** A three-process dimensional warehouse, orchestrated, tested, CI/CD'd, documented is a stronger portfolio piece than most. Everything after is extension.

Before moving on: README with architecture diagram and design decisions, recorded five-minute walkthrough. If you can't explain what exists in five minutes, more phases won't help.

**Effort:** ~10 hours.

---

## Phase 4 — Analytics (extension)

**Scale first.** 3k/50k is right for dbt iteration, too thin for analytics — split by plan, age band, and class and you'll hit single-digit cells. Go to ~50k members / ~1.5M claims, preserving the ~17 claims-per-member ratio. Do this after CI/CD is stable; full refreshes at volume burn credits, which is itself the argument for incremental.

**SQL views:** medication adherence (PDC), utilization trends, cost per member per month, PA turnaround SLA, generic dispensing rate.

**Python toolkit:** Pydantic validation on raw loads, Polars for heavy transforms, pytest coverage, packaged.

**Power BI:** semantic model over the marts. A star schema imports cleanly — that's the point. Pages for adherence, utilization, PA SLA.

**Effort:** ~20 hours.

---

## Phase 5 — Intelligence (extension)

**Text-to-SQL** over the marts, using column descriptions written for LLM consumption as prompt context. Accuracy is bounded almost entirely by model quality — clean star schemas perform, undocumented tables hallucinate.

**RAG** over data dictionary and dbt docs.

**Anomaly detection** on claims with natural-language explanations.

**Eval harness — the differentiating artifact.** 50 labeled business questions with correct SQL. Measure exact-match and result-match accuracy. Document failure modes and trace each to a specific modeling decision.

That last part is what makes this more than a demo: not "I built a chatbot" but "I built a dimensional model, built text-to-SQL on it, measured accuracy, and traced the failures to specific modeling choices."

**Effort:** ~25 hours.

---

## Scaling reference

| Purpose | Volume |
|---|---|
| dbt model iteration | 3k members / 50k claims |
| Analytics that look real | 50k / 1.5M |
| Feeling incremental vs full refresh | 500k+ claims |
| Query optimization exercises | 5M+ claims |

Real PBM data runs 15–25 claims per member per year commercial, higher for Medicare. Preserve the ratio when scaling.

---

## Documentation

| File | Contents |
|---|---|
| `README.md` | Architecture diagram, what it does, how to run, stack, design decisions |
| `docs/DESIGN-DECISIONS.md` | Drug universe, four schema decisions, realism principles — each with "would change my mind if" |
| `docs/DATA-SOURCES.md` | Per source: URL, date, filters, row counts, quirks |
| `docs/design-revisions.md` | Where implementation contradicted design, and why |

---

## If scope pressure hits

Ship Phase 3 well rather than all five badly. Phases 4 and 5 make the project better; they don't make it valid.

---

## Later extension

Formulary management (SCD-heavy dimension plus factless coverage fact) and rebate accrual (transaction plus periodic, allocation logic) on the same warehouse. More depth, no new technique categories — which is why they're deferred.