# Long-Running Swarm Harness (`swarm-harness`)

A global Google Antigravity plugin (v1.1.0) that implements a GAN-inspired long-running build harness natively on Antigravity `/swarm` and the Gemini 4 lineup (`Neon`, `Carbon`, `Helium`, `Hydrogen`), with optional headless **`egm` (`Elephant-Goldfish Model`)** integration.

It eliminates two core failure modes of multi-hour agentic builds:
1. **Context Degradation & Context Anxiety** — replaced by structured clean-slate handoffs (`handoffs/round-NN.md`) instead of relying solely on in-place compaction.
2. **Self-Evaluation Leniency & Superficial QA** — eliminated by a cross-family three-agent GAN lifecycle (`@planner` -> SHA-256 locked `contracts/round-NN.md` -> `@generator` / `@gen-*` <-> fresh un-forked `@evaluator`) backed by weighted 4-axis rubrics, 5 deterministic anti-leniency gates, and explicit `REFINE` vs `PIVOT` decisions.

---

## Architecture

```mermaid
flowchart LR
    U["User /swarm Prompt"] --> C["@coordinator (Neon High)"]
    C -->|"resolve-models & init"| P["@planner (Carbon High)"]
    P -->|"spec.md + contracts/round-NN.md"| GF1["Optional Headless Goldfish (pre_lock)"]
    GF1 --> L["lock-contract (SHA-256)"]
    L -->|"Disjoint slices"| G["@generator / @gen-* (Neon High + Helium High)"]
    G -->|"Optional drift_audit"| E["Fresh @evaluator (Carbon High, never forked)"]
    E -->|"check-contract + live QA + evaluate"| V{"Verdict"}
    V -->|"PASS"| D["Summary & Ship"]
    V -->|"FAIL: REFINE"| G
    V -->|"FAIL: PIVOT (+ pivot_triz) + handoff"| R["Fresh Replacement Worker"]
    R --> G
```

### Adaptive Execution Modes

| Mode | When Selected | Lifecycle Pattern |
| :--- | :--- | :--- |
| **`continuous` (V2 Default)** | Healthy (`>= 20%` quota or `--ai-credits`) frontier generator (`neon`, `carbon`, `helium`) and `--parallel-shards < 3` | Planner writes `spec.md` and end-to-end `contracts/round-01.md`; generator builds cohesively in Round 1; subsequent rounds close `REFINE` gaps or execute `PIVOT` resets. |
| **`sprint` (V1 Fallback / High-Shard)** | `--parallel-shards >= 3`, generator falls back to `hydrogen`, generator quota `< 20%` without `--ai-credits`, or explicit `--mode sprint` | Decomposes work into sprint contracts (`round-01`..`round-NN`), grading each sprint with mandatory `handoffs/round-NN.md` clean-slate resets at every `sprint_boundary`. |

---

## Install

```bash
agy plugin install https://github.com/Z4uR5d/agy_swarm_long
```

Or clone manually into `~/.gemini/config/plugins/swarm-harness/`.

---

## Plugin Directory Layout

```text
swarm-harness/
├── .gitignore
├── LICENSE
├── plugin.json
├── README.md
├── assets/
│   └── logo.svg
├── rules/
│   └── AGENTS.md
└── skills/
    └── swarm-harness/
        ├── SKILL.md
        ├── references/
        │   ├── brief-templates.md
        │   ├── egm-integration.md
        │   ├── gemini-model-matrix.md
        │   └── rubrics-and-calibration.md
        └── scripts/
            ├── harness_ctl.py
            └── test_harness_ctl.py
```

### Harness Run Directory Layout (Per `/swarm` Build)

```text
run-dir/
├── model_plan.json
├── MODEL_DECISION.md
├── manifest.json
├── STATE.md
├── spec.md
├── last_plan.json
├── contracts/
│   └── round-01.md
├── evaluations/
│   ├── round-01.json
│   └── round-01.md
├── goldfish/
│   ├── round-01-pre_lock.json
│   └── round-01-pre_lock.md
└── handoffs/
    ├── round-01.md
    └── round-01-generator.md
```

---

## Quickstart Coordinator Workflow

1. Discover live models inside `/swarm` via `swarm(action="models", all=true)` and save JSON output to `run-dir/live_models.json`.
2. Resolve Gemini role assignments and initialize the harness run:
   ```bash
   python -B skills/swarm-harness/scripts/harness_ctl.py resolve-models --models-file run-dir/live_models.json --run-dir run-dir
   python -B skills/swarm-harness/scripts/harness_ctl.py init run-dir --title "Build Target Application" --profile fullstack --models-file run-dir/model_plan.json
   ```
3. Spawn `@planner` using the resolved `planner` model to write `spec.md` and `contracts/round-01.md` (no placeholders, at least 3 `AC-` criteria).
4. Lock the contract and spawn `@generator` / `@gen-*` on disjoint slices:
   ```bash
   python -B skills/swarm-harness/scripts/harness_ctl.py lock-contract run-dir --round 1 --approved-by coordinator
   ```
5. Synchronize the swarm UI status plan (`plan.json`):
   ```bash
   python -B skills/swarm-harness/scripts/harness_ctl.py sync-plan run-dir --plan-json run-dir/plan.json --goal-title "Build Target Application Core" --goal-line "Planner, generators, and fresh evaluator verify locked contract" --roster-json '{"planner":"Spec and contract","generator":"Core build","evaluator":"Live QA"}'
   ```
6. Spawn a **fresh, un-forked** `@evaluator` (never pass `fork`). The evaluator runs `check-contract`, exercises the live target, and records rubric scores:
   ```bash
   python -B skills/swarm-harness/scripts/harness_ctl.py check-contract run-dir --round 1
   python -B skills/swarm-harness/scripts/harness_ctl.py evaluate run-dir --round 1 --evaluator evaluator --scores-file run-dir/scores-01.json --exit-on-verdict
   ```
7. On `FAIL`, execute `REFINE` fixes or record a clean-slate `PIVOT` handoff before spawning a replacement worker:
   ```bash
   python -B skills/swarm-harness/scripts/harness_ctl.py handoff run-dir --round 1 --worker generator --reason context_anxiety --completed "Core API wired" --next-steps "Complete audio engine and rerun AC-04"
   ```
8. Summarize the full run trajectory and best round:
   ```bash
   python -B skills/swarm-harness/scripts/harness_ctl.py summary run-dir --json
   ```

---

## `harness_ctl.py` CLI Reference (9 Subcommands)

`skills/swarm-harness/scripts/harness_ctl.py` is pure Python 3.9+ stdlib, uses UTF-8 I/O, and commits JSON/Markdown updates atomically via temp file + `os.replace()`.

| Subcommand | Exact Arguments & Flags | Purpose |
| :--- | :--- | :--- |
| `resolve-models` | `(--models-file PATH \| --models-json JSON_STR) [--mode {auto,continuous,sprint}] [--parallel-shards INT] [--ai-credits] [--allow-non-gemini] [--egm-dir PATH \| --no-egm] [--run-dir PATH]` | Filters `gemini-pro-orchestrator*`, respects quota tiers and AI-credits/non-Gemini flags, enforces cross-family GAN & Goldfish pairing, emits `invoke_subagent_model`, auto-detects `egm`, selects `continuous` vs `sprint`, writes `model_plan.json` & `MODEL_DECISION.md`. |
| `init` | `RUN_DIR --title STR [--profile {fullstack,frontend}] [--mode {continuous,sprint}] [--max-rounds INT] [--models-file PATH] [--require-goldfish] [--force]` | Creates run directories (including `goldfish/`), preserves existing `spec.md`/`MODEL_DECISION.md`/`contracts/round-*.md`, refuses overwriting an existing `manifest.json` without `--force`, writes `manifest.json` & `STATE.md`. |
| `lock-contract` | `RUN_DIR --round INT [--approved-by STR] [--require-goldfish] [--re-lock]` | Rejects placeholder markers, `< 3` `AC-` criteria, and (if `--require-goldfish`) missing/blocked `pre_lock` audits; idempotent on identical bytes, requires `--re-lock` to replace a different lock hash, writes SHA-256 to `manifest.json`. |
| `check-contract` | `RUN_DIR --round INT` | Re-hashes `contracts/round-NN.md` and reports `OK`, `TAMPERED`, or `MISSING_OR_UNLOCKED`. |
| `evaluate` | `RUN_DIR --round INT --evaluator STR (--scores-file PATH \| --scores-json JSON_STR) [--allow-static] [--exit-on-verdict]` | Pre-flight checks contract hash, computes weighted 4-axis score & 5 anti-leniency gates, computes `delta_from_previous` & `strategic_action` (`PASS`/`REFINE`/`PIVOT`), adds `egm_pivot_hint` on `PIVOT` when `egm` is detected, writes `evaluations/round-NN.{json,md}`. |
| `handoff` | `RUN_DIR --round INT --worker STR --reason {context_anxiety,stall,quota,sprint_boundary} --completed STR --next-steps STR [--git-ref STR]` | Writes worker-scoped and canonical `handoffs/round-NN.md` clean-slate replacement briefs (embedding `pivot_triz` & `drift_audit` guidance if recorded) and updates `manifest.json` & `STATE.md`. |
| `sync-plan` | `RUN_DIR --plan-json PATH --goal-title STR --goal-line STR (--roster-json JSON_STR \| --roster-file PATH) [--threads-json JSON_STR \| --threads-file PATH]` | Validates `swarm_pane` schema (4-8 word title, <= 12 word goal line, 1-6 outcome-grouped threads strictly partitioning workers) and atomically writes `plan.json` plus `last_plan.json`. |
| `summary` | `RUN_DIR [--json]` | Re-verifies every locked contract hash, identifies `best_round`, reports `goldfish_audits` if present, and emits JSON or a concise Markdown run summary. |
| `record-goldfish` | `RUN_DIR --round INT --stage {pre_lock,drift_audit,pivot_triz} (--findings-file PATH \| --findings-json JSON_STR)` | Validates and records headless EGM Goldfish audits (`goldfish/round-NN-<stage>.{json,md}`), enforcing `CLEAN` (exit `0`) vs `BLOCKED` (exit `1`) gates. |

### Deterministic Exit Codes

| Exit Code | Meaning |
| :---: | :--- |
| **`0`** | Command succeeded (`check-contract`: `OK`; `record-goldfish`: `CLEAN`; `evaluate`: recorded, or `PASS` with `--exit-on-verdict`). |
| **`1`** | Policy, integrity, validation, or verdict failure (`TAMPERED` contract, placeholder or `< 3` `AC-` rejection, `record-goldfish` `BLOCKED` or missing `pre_lock` with `--require-goldfish`, `FAIL` with `--exit-on-verdict`, zero usable models, `sync-plan` schema violation). |
| **`2`** | CLI usage error, malformed JSON, non-finite numbers, non-UTF-8 input, missing input file, missing `manifest.json`, or unlocked/missing contract. |

---

## Reference Documentation

- [SKILL.md](skills/swarm-harness/SKILL.md) — Core coordinator protocol and operational guardrails loaded inside `/swarm`.
- [gemini-model-matrix.md](skills/swarm-harness/references/gemini-model-matrix.md) — Gemini role ladders, quota tiers, cross-family diversity, and Workspace vs Personal billing rules.
- [rubrics-and-calibration.md](skills/swarm-harness/references/rubrics-and-calibration.md) — `frontend` & `fullstack` weights, calibration anchors, 5 anti-leniency gates, `REFINE`/`PIVOT` triggers, and sample scores JSON.
- [brief-templates.md](skills/swarm-harness/references/brief-templates.md) — Ready-to-post `/swarm` briefs and headless `invoke_subagent` Goldfish prompts.
- [egm-integration.md](skills/swarm-harness/references/egm-integration.md) — Headless Elephant-Goldfish Model (`egm`) topologies, `record-goldfish` schema, and gate rules.
- [AGENTS.md](rules/AGENTS.md) — Plugin rule enforcing `/swarm`-only activation, yield to user overrides, and headless Goldfish guardrails.

---

## Validation Suite

Run these checks from the plugin root (or using absolute paths) to verify plugin integrity without leaving `__pycache__` artifacts:

```bash
python -B -m unittest discover -s skills/swarm-harness/scripts -p "test_*.py" -v
python -B skills/swarm-harness/scripts/harness_ctl.py --help
agy plugin validate --strict --json .
```

To validate `SKILL.md` specifically with Antigravity's `skill-creator` validator:

```bash
python -B path/to/skill-creator/scripts/validate_skill.py --skill-dir skills/swarm-harness --strict
```

## License

Apache-2.0
