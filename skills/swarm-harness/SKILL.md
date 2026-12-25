---
name: swarm-harness
description: "GAN-inspired long-running /swarm build harness with dynamic Gemini model selection, optional headless EGM Goldfish audits, SHA-256 locked contracts, independent live evaluator, weighted 4-axis rubrics, anti-leniency gates, REFINE/PIVOT control, and clean-slate handoffs."
---

# Long-Running Swarm Harness (`swarm-harness`)

## Overview

`swarm-harness` implements a GAN-inspired long-running application harness natively on Antigravity `/swarm` and the Gemini 4 lineup (`Neon`, `Carbon`, `Helium`, `Hydrogen`). It prevents the two failure modes of long-running agentic builds:

1. **Context Degradation & Context Anxiety**: Mitigated with structured clean-slate resets (`handoffs/round-NN.md`) instead of relying solely on in-place compaction.
2. **Self-Evaluation Leniency & Superficial QA**: Mitigated by a three-agent GAN-inspired lifecycle — `@planner` -> SHA-256 locked `contracts/round-NN.md` -> `@generator` / `@gen-*` <-> cold-spawned `@evaluator` — backed by cross-family Gemini diversity, weighted 4-axis rubrics, 5 anti-leniency gates, and explicit `REFINE` vs `PIVOT` verdicts.

### Supporting Assets

- **Deterministic Controller**: `scripts/harness_ctl.py` (pure Python 3.9+ stdlib, UTF-8 I/O, atomic writes, 9 subcommands).
- **Unit Tests**: `scripts/test_harness_ctl.py`.
- **Model Matrix & Billing Guide**: `references/gemini-model-matrix.md`.
- **Rubrics & Anti-Leniency Calibration**: `references/rubrics-and-calibration.md`.
- **Worker Brief Templates**: `references/brief-templates.md`.
- **Headless EGM Goldfish Integration**: `references/egm-integration.md`.

### Adaptive Execution Modes

- **`continuous` (V2 Default)**: Used on healthy (`>= 20%` quota or `--ai-credits`) frontier Gemini models (`neon`, `carbon`, `helium`) with `--parallel-shards < 3`. One cohesive end-to-end Round 1 build followed by targeted `REFINE` / `PIVOT` rounds.
- **`sprint` (V1 Fallback / High-Shard)**: Automatically selected when `--parallel-shards >= 3`, generator falls back to `hydrogen`, generator quota is `< 20%` without `--ai-credits`, or `--mode sprint` is passed. Decomposes work into sprint contracts with mandatory `handoffs/round-NN.md` resets at each `sprint_boundary`.

## Trigger Conditions

Activate this skill **only** when **both** conditions hold:

1. You are inside an active `/swarm` session (user explicitly invoked `/swarm` or a native swarm board is already running).
2. The task is a multi-step application build, original frontend design build, or multi-file engineering deliverable that benefits from contract locking and adversarial verification.

**Do NOT trigger** outside `/swarm`, on simple Q&A, single-file tweaks, or when the user explicitly requests custom roles, a single-pass build, or an alternate workflow. Never call `swarm` tools unprompted.

## Step-by-Step Execution Protocol

Set `CTL="$HOME/.gemini/config/plugins/swarm-harness/skills/swarm-harness/scripts/harness_ctl.py"` (on Windows PowerShell: `"$env:USERPROFILE\.gemini\config\plugins\swarm-harness\skills\swarm-harness\scripts\harness_ctl.py"`) and pick a dedicated scratch directory as `RUN_DIR` (outside target source code).

### Step 1 — Discover Models & Resolve Role Ladders

1. Call `swarm(action="models", all=true)` and save its raw JSON output to `RUN_DIR/live_models.json`.
2. Run `resolve-models` before adding **any** subagent:
   ```bash
   python -B "$CTL" resolve-models --models-file "$RUN_DIR/live_models.json" --mode auto --parallel-shards 2 --run-dir "$RUN_DIR"
   ```
   - Add `--ai-credits` only when prepaid/overage AI credits or PAYG billing are confirmed active.
   - Add `--allow-non-gemini` only if fallback outside Gemini is authorized when no Gemini candidate is usable.
   - Optional: pass `--egm-dir PATH` for a custom `egm` location or `--no-egm` to disable automatic Elephant-Goldfish Model detection.
3. Read `RUN_DIR/model_plan.json` and `RUN_DIR/MODEL_DECISION.md` to confirm `resolved_mode`, `gan_diverse`, `egm.detected`, `roles.goldfish.invoke_subagent_model`, and billing notes (see `references/gemini-model-matrix.md` and `references/egm-integration.md`).

### Step 2 — Initialize the Harness Run

```bash
python -B "$CTL" init "$RUN_DIR" --title "Build Target System" --profile fullstack --models-file "$RUN_DIR/model_plan.json"
```

- Use `--profile frontend` (default `--max-rounds 8`) for visual/UI-led applications, or `--profile fullstack` (default `--max-rounds 5`) for API/CLI/plugin/backend/full-stack builds.
- Optional: pass `--require-goldfish` to require a `CLEAN` `record-goldfish --stage pre_lock` audit before `lock-contract` succeeds.
- `init` creates `contracts/`, `evaluations/`, `handoffs/`, `goldfish/`, `manifest.json`, and `STATE.md` without overwriting existing `spec.md`, `MODEL_DECISION.md`, or `contracts/round-*.md` (pass `--force` only to intentionally reinitialize an existing `manifest.json`).

### Step 3 — Plan & Lock the Round Contract

1. Spawn `@planner` using `roles.planner.model` (template in `references/brief-templates.md`) to write:
   - `RUN_DIR/spec.md` (architecture, visual design language where applicable, AI/agentic opportunities, clean module boundaries).
   - `RUN_DIR/contracts/round-NN.md` with concrete, testable acceptance criteria (`AC-01`, `AC-02`, ...; **minimum 3** distinct `AC-` IDs) and **zero** placeholder markers.
2. **Optional Headless EGM Goldfish Pre-Lock Audit (`egm.detected == true`)**: Dispatch stateless `egm-comprehension`, `egm-zoom-out`, and `egm-design` on `spec.md`, plus `egm-codebase-details` / `egm-implementation-readiness` on `contracts/round-NN.md` via `invoke_subagent` using `roles.goldfish.invoke_subagent_model` (NEVER invoke interactive `/egm-*` modal workflows mid-swarm). Record outcomes:
   ```bash
   python -B "$CTL" record-goldfish "$RUN_DIR" --round 1 --stage pre_lock --findings-file "$RUN_DIR/goldfish-pre-lock.json"
   ```
   (Or pass `--findings-json JSON_STR` inline. Resolve any `BLOCKED` status before locking; see `references/egm-integration.md`.)
3. Lock the contract before releasing any generator brief:
   ```bash
   python -B "$CTL" lock-contract "$RUN_DIR" --round 1 --approved-by coordinator
   ```
   (Add `--require-goldfish` to enforce a `CLEAN` `pre_lock` audit even if `init` omitted it, or `--re-lock` only when intentionally replacing an already-locked hash for the same round.)
4. Synchronize the swarm UI status plan (`plan.json`):
   ```bash
   python -B "$CTL" sync-plan "$RUN_DIR" --plan-json "$RUN_DIR/plan.json" --goal-title "Build Target System End To End" --goal-line "Plan, build disjoint slices, and verify live contract" --roster-json '{"planner":"Spec and contract","generator":"Core build","evaluator":"Live QA"}'
   ```
   - `goal.title`: 4–8 words. `goal.line`: 1–12 words.
   - Optional `--threads-json` / `--threads-file`: 1–6 outcome-grouped threads strictly partitioning all workers (never 1 thread per individual agent name).

### Step 4 — Build via Disjoint Generator Slice(s)

1. Spawn `@generator` (`roles.generator.model`) for single-builder builds, or parallel `@gen-<slice>` workers (`roles.generator_shard.model`) with strictly non-overlapping file ownership (`workspace="inherit"`) or isolated worktrees (`workspace="share"` when git is present).
2. Optional: Spawn `@monitor` (`roles.monitor.model`) if the run spans multiple long rounds.
3. Require generators to self-test against `contracts/round-NN.md` and report concrete command outputs or running URLs before handoff. Never modify a locked contract mid-round without incrementing the round or re-locking explicitly.

### Step 5 — Independent Fresh Live Evaluation

1. **Optional Headless Drift Audit (`egm.detected == true`)**: Run read-only `egm-codebase-details` / `egm-drift-report` vectors against `spec.md` and record `--stage drift_audit` via `record-goldfish`, then hand `goldfish/round-NN-drift_audit.md` to `@evaluator` so live QA probes every suspect stub directly.
2. **NEVER pass `fork`** when spawning `@evaluator`. Assign `roles.evaluator.model` (cross-family from generator whenever available).
3. Wait for `@evaluator` to:
   - Verify contract integrity:
     ```bash
     python -B "$CTL" check-contract "$RUN_DIR" --round 1
     ```
   - Exercise the live running target (browser/Playwright MCP, CLI, HTTP/RPC, DB, test suites) and log visual proofs as `Screenshot: <abs_path> | <max 10 words>`.
   - Score the 4 profile axes rigorously using `references/rubrics-and-calibration.md` and write `RUN_DIR/scores-01.json`.
   - Record the verdict:
     ```bash
     python -B "$CTL" evaluate "$RUN_DIR" --round 1 --evaluator evaluator --scores-file "$RUN_DIR/scores-01.json" --exit-on-verdict
     ```
   - Omit `--allow-static` unless the user explicitly approved static-only inspection.

### Step 6 — Iterate (`PASS` / `REFINE` / `PIVOT`) & Clean-Slate Handoffs

- **`PASS`**: All numeric thresholds and all 5 anti-leniency gates cleared. Land any `workspace="share"` changes before killing workers, then run Step 7.
- **`REFINE`**: Focused defect remediation. Route open `bugs`, `stubbed_features`, and failing `AC-` items back to `@generator` / `@gen-*` for the next round (copy/advance contract via `round-NN.md` + `lock-contract`).
- **`PIVOT`**: Triggered automatically by low absolute score (`< 5.50`), catastrophic axis deficit (`< hard_min - 2.0`), plateau/regression (`weighted_delta <= 0.15`), or persistent axis failure (`round >= 3`).
  1. When `egm.detected == true`, follow `egm_pivot_hint` in `evaluations/round-NN.json`: dispatch `egm-inventive-catalyst` (`Model = roles.goldfish.catalyst_invoke_subagent_model`) and record TRIZ resolutions via:
     ```bash
     python -B "$CTL" record-goldfish "$RUN_DIR" --round 1 --stage pivot_triz --findings-file "$RUN_DIR/goldfish-pivot-triz.json"
     ```
  2. Write a clean-slate handoff (automatically embeds `pivot_triz` and `drift_audit` guidance if recorded):
     ```bash
     python -B "$CTL" handoff "$RUN_DIR" --round 1 --worker generator --reason context_anxiety --completed "Summary of done work" --next-steps "Exact re-architecture plan"
     ```
  3. Spawn a **fresh un-forked** replacement worker (using `roles.generator.pivot_escalation_model` if healthy) reading `spec.md`, `contracts/round-NN.md`, and `handoffs/round-NN.md`.
- Also trigger `handoff` for `--reason stall`, `--reason quota`, or `--reason sprint_boundary` (mandatory at every V1 `sprint` boundary).

### Step 7 — Final Summary & Teardown

```bash
python -B "$CTL" summary "$RUN_DIR" --json
python -B "$CTL" summary "$RUN_DIR"
```

Review `best_round` (middle rounds occasionally beat later rounds) and live SHA-256 contract statuses. Confirm every `workspace="share"` branch is landed before calling `swarm(action="kill")`, and kill helper workers once integrated.

## Operational Constraints

- **CLI Fidelity**: Use only the 9 documented `harness_ctl.py` subcommands and exact flags from `harness_ctl.py --help`: `resolve-models`, `init`, `lock-contract`, `check-contract`, `evaluate`, `handoff`, `sync-plan`, `summary`, `record-goldfish`.
- **Headless EGM Only**: When `egm` is installed, never invoke interactive `/egm-draft`, `/egm-review`, `/egm-review-loop`, or `/egm-resolve` modal gates inside autonomous `/swarm` runs. Use `invoke_subagent` directly with `invoke_subagent_model` and never replace live `@evaluator` QA with read-only Goldfish reviews.
- **Model Hygiene**: Always exclude `gemini-pro-orchestrator*` meta-models. Never direct Google Workspace users to consumer `one.google.com/ai/credits` or consumer 5h/weekly reset language; Workspace uses `gemini.admin.google.com` shared/PAYG credits.
- **No Un-Forked Compromise**: `@evaluator` must start cold on every round to eliminate history bias.
- **Anti-Leniency Enforcement**: Never bypass `live_verification_required`, `unmet_contract_criteria`, `open_blocking_bugs`, `stubbed_or_placeholder_features`, or `rubber_stamp_leniency_suspect`.
- **Workspace Isolation**: On `workspace="inherit"`, enforce strictly disjoint file paths per worker; on `workspace="share"`, land changes before `kill`.
- **Python Hygiene**: Invoke `python -B` when running `harness_ctl.py` or unit tests inside plugin directories to avoid stray `__pycache__` folders.

## Error Handling

| Exit Code / Failure | Cause | Required Recovery Action |
| :---: | :--- | :--- |
| **`resolve-models` exit `1`** | Zero usable candidates for one or more roles | Check quota state; confirm whether `--ai-credits` or `--allow-non-gemini` is authorized, or ask the user before proceeding. |
| **`lock-contract` exit `1`** | Unreplaced placeholder markers, `< 3` `AC-` IDs, or missing/blocked Goldfish `pre_lock` (with `--require-goldfish`) | Fix placeholders/ACs or resolve `record-goldfish --stage pre_lock` until `CLEAN`, then re-run `lock-contract`. |
| **`record-goldfish` exit `1` (`BLOCKED`)** | `not_run` reviewer, failed `pre_lock` paraphrase, unresolved `blocker`/`major` (or missing rationale), or empty `triz_contradictions` on `pivot_triz` | Re-run failed reviewers, fix or contest blocking findings with rationale, or supply TRIZ entries, then re-record. |
| **`check-contract` exit `1` (`TAMPERED`)** | Locked `contracts/round-NN.md` bytes changed | Halt evaluation immediately. Restore original contract bytes or declare a new round and re-lock. |
| **`check-contract` exit `2` (`MISSING_OR_UNLOCKED`)** | Missing `manifest.json`, unlocked round, or missing file | Run `init` / `lock-contract` first; verify `--round` matches the intended contract file. |
| **`evaluate` exit `1` (`FAIL` with `--exit-on-verdict`)** | Numeric failure, anti-leniency gate, or tampered contract | Inspect `evaluations/round-NN.json` `triggered_gates` and `strategic_action`; execute `REFINE` or `PIVOT` + `handoff`. |
| **`sync-plan` exit `1`** | Word-count violation, bad worker key, or invalid thread partition | Fix `goal.title` (4–8 words), `goal.line` (<= 12 words), and ensure 1–6 outcome-grouped threads partition every worker exactly once. |
| **Any subcommand exit `2`** | Bad CLI flag, malformed JSON, missing file, or invalid round | Inspect stderr, fix the input path or JSON schema, and re-run cleanly. |

## Output Specification

At the end of a harness-governed `/swarm` run, deliver:

1. **Run Artifacts** under `RUN_DIR`: `model_plan.json`, `MODEL_DECISION.md`, `manifest.json`, `STATE.md`, `spec.md`, `contracts/round-NN.md`, `evaluations/round-NN.{json,md}`, `goldfish/round-NN-<stage>.{json,md}` (when Goldfish audits run), `handoffs/round-NN.md` (when handoffs occurred), and `last_plan.json` (when `sync-plan` ran).
2. **Summary Report** backed by `harness_ctl.py summary "$RUN_DIR" --json`, reporting:
   - `title`, `profile`, `mode`, `gan_diverse`, and resolved Gemini models per role.
   - Per-round `weighted_score`, `verdict`, `strategic_action`, `triggered_gates`, and `best_round`.
   - Live SHA-256 contract status for every locked round (`OK` required for shipping).
   - Deliverable file paths, concrete verification commands run, and any deferred follow-ups or minor bugs.
