# Headless Elephant-Goldfish Model (`egm`) Integration

This reference defines how `swarm-harness` integrates with the optional **`egm` (`Elephant-Goldfish Model`)** plugin (`~/.gemini/config/plugins/egm/`) without introducing human-blocking modal gates into autonomous `/swarm` or `/goal` runs.

Both plugins separate **creation** from **zero-history critique**, at complementary lifecycle layers:

| Layer | `egm` (Goldfish Personas) | `swarm-harness` (GAN Harness) |
| :--- | :--- | :--- |
| **Upstream Spec & Contract** | Read-only blind critique (`spec.md`, `contracts/round-NN.md`) | `@planner` + SHA-256 `lock-contract` |
| **Mid-Build Drift Detection** | Static spec-vs-code comparison (`drift_audit`) | Targets suspect stubs for live probing |
| **Stall / Plateau Recovery** | TRIZ contradiction resolution (`pivot_triz`) | Clean-slate `handoff` + `PIVOT` escalation |
| **Live Runtime Verification** | *Out of scope (strictly read-only)* | Fresh un-forked `@evaluator` + 4-axis rubric |

---

## 1. Two Supported Integration Topologies

### Topology A — Interactive Upstream Design -> Autonomous `/swarm` Build

Use when you want human sign-off on architecture before spending multi-hour `/swarm` quota:

1. Run `/egm:egm-brainstorm` -> `/egm:egm-draft` -> `/egm:egm-review` interactively with the user.
2. Once approved, hand the finalized design document to `/swarm` as `RUN_DIR/spec.md`.
3. Run `swarm-harness` normally (`resolve-models` -> `init` -> `contracts/round-01.md` -> `lock-contract` -> build -> live `@evaluator`).

### Topology B — Fully Autonomous Headless Goldfish Inside `/swarm`

Use inside unattended `/swarm` or `/goal /swarm` sessions:

- **NEVER** invoke interactive `/egm-draft`, `/egm-review`, `/egm-review-loop`, or `/egm-resolve` mid-swarm: their mandatory `ask_question` turn-yielding gates stall autonomous execution.
- Instead, dispatch `egm-*` stateless read-only subagents **directly** via `invoke_subagent`, using the exact display-name enum reported by `model_plan.json`:
  - `pre_lock` & `drift_audit`: `roles.goldfish.invoke_subagent_model` (e.g., `"Gemini Helium (High)"`)
  - `pivot_triz`: `roles.goldfish.catalyst_invoke_subagent_model` (e.g., `"Gemini Neon (High)"`)
- If `invoke_subagent` is unavailable in the runtime, use the optional `@goldfish` `/swarm` fallback worker template in `references/brief-templates.md`.

> **Optional Brownfield Prep**: On large existing repositories, running `egm-bootstrap` beforehand creates concise directory `README.md` maps that speed up `@planner`, parallel `@gen-*` shards, and post-`handoff` replacements.

---

## 2. Auto-Detection & `resolve-models` Flags

`harness_ctl.py resolve-models` automatically detects `egm` by probing the sibling plugin directory (`.../plugins/egm`) and `~/.gemini/config/plugins/egm`:

```bash
# Default auto-detection
python -B skills/swarm-harness/scripts/harness_ctl.py resolve-models --models-file run-dir/live_models.json --run-dir run-dir

# Custom egm directory
python -B skills/swarm-harness/scripts/harness_ctl.py resolve-models --models-file run-dir/live_models.json --egm-dir /path/to/egm --run-dir run-dir

# Disable egm detection for a run
python -B skills/swarm-harness/scripts/harness_ctl.py resolve-models --models-file run-dir/live_models.json --no-egm --run-dir run-dir
```

Detection requires `plugin.json` and `agents/*.md` persona files. `model_plan.json` records:
- `egm.detected` (`bool`), `egm.plugin_dir`
- `egm.available_personas` (extracted from `agents/*.md` frontmatter `name`)
- `egm.available_standards` (stems from `resources/document_standards/*.md`)
- `egm.recommended_subagent_model` (`roles.goldfish.invoke_subagent_model`)
- `egm.recommended_catalyst_subagent_model` (`roles.goldfish.catalyst_invoke_subagent_model`)
- `egm.headless_guardrail` (reminder not to invoke interactive `/egm-*` modals)

---

## 3. Three Headless Goldfish Stages (`record-goldfish`)

### Stage 1: `pre_lock` (Between `@planner` and `lock-contract`)

Prevents ambiguous specs and brittle assumptions from being SHA-256 locked across hours of generator work:

| Target Artifact | Goldfish Persona(s) | Purpose |
| :--- | :--- | :--- |
| `RUN_DIR/spec.md` | `egm-comprehension` | Naive-reader paraphrase test: parallel `@gen-*` workers start with zero prior chat history, so a wrong paraphrase exposes missing context immediately. |
| `RUN_DIR/spec.md` | `egm-zoom-out`, `egm-design` | Trim YAGNI over-scoping, reuse existing helpers, stress-test bottlenecks. **Do NOT apply micro-implementation pressure to `spec.md`** (keep the top-level spec focused on product behavior, invariants, and boundaries so generators retain implementation flexibility). |
| `RUN_DIR/contracts/round-NN.md` | `egm-codebase-details`, `egm-implementation-readiness` | Verify inter-shard file ownership boundaries, exact schemas/APIs, and unambiguously testable `AC-` criteria before locking. |

Optionally enforce a clean `pre_lock` gate before locking contracts:

```bash
python -B skills/swarm-harness/scripts/harness_ctl.py init run-dir --title "Build Target App" --require-goldfish --models-file run-dir/model_plan.json
python -B skills/swarm-harness/scripts/harness_ctl.py lock-contract run-dir --round 1 --approved-by coordinator --require-goldfish
```

### Stage 2: `drift_audit` (Before Live `@evaluator` QA)

Run a read-only static spec-vs-code comparison (guided by `egm-codebase-details` / `egm-drift-report` vectors):
- Hunt specifically for **Missing Features**, **Incomplete Data Models**, **Hardcoded Shortcuts**, and **Unwired UI Controls / Stubs**.
- Populate `drift_items` in the findings JSON and record `--stage drift_audit`.
- Pass the resulting `goldfish/round-NN-drift_audit.md` path to `@evaluator` so live Playwright/CLI QA probes every suspect stub directly.

### Stage 3: `pivot_triz` (When `evaluate` Returns `strategic_action: "PIVOT"`)

When `model_plan.json` has `egm.detected: true`, `harness_ctl.py evaluate` automatically attaches `egm_pivot_hint` on `PIVOT` verdicts:
1. Dispatch `egm-inventive-catalyst` (`Mode: REVIEW`) with `roles.goldfish.catalyst_invoke_subagent_model`.
2. Capture concrete TRIZ contradiction eliminations (`contradiction`, `pattern`, `resolution`, `secondary_tradeoffs`) in `triz_contradictions`.
3. Record `--stage pivot_triz`.
4. Run `harness_ctl.py handoff`: it automatically embeds a `## Goldfish & TRIZ Pivot Guidance` section (both `pivot_triz` contradictions and `drift_audit` items) into `handoffs/round-NN.md` for the fresh replacement worker.

---

## 4. `record-goldfish` CLI Contract & Gate Rules

```bash
python -B skills/swarm-harness/scripts/harness_ctl.py record-goldfish run-dir \
  --round 1 \
  --stage pre_lock \
  --findings-file run-dir/goldfish-pre-lock.json
```

Inline alternative: `--findings-json JSON_STR` (mutually exclusive with `--findings-file`).

### Input JSON Schema

```json
{
  "reviewers": [
    {"persona": "egm-comprehension", "status": "completed", "model": "Gemini Helium (High)"},
    {"persona": "egm-zoom-out", "status": "completed", "model": "Gemini Helium (High)"},
    {"persona": "egm-design", "status": "completed", "model": "Gemini Helium (High)"},
    {"persona": "egm-codebase-details", "status": "completed", "model": "Gemini Helium (High)"}
  ],
  "paraphrase_verified": true,
  "findings": [
    {
      "id": "GF-01",
      "persona": "egm-comprehension",
      "severity": "major",
      "target": "spec.md:42",
      "summary": "Session handoff format was referenced before being defined.",
      "resolution": "fixed",
      "rationale": "Added schema table in spec.md Section 3 before re-running check."
    }
  ],
  "triz_contradictions": [],
  "drift_items": [],
  "summary": "All reviewers completed; paraphrase matches architecture intent; GF-01 resolved."
}
```

### Gate Logic (`CLEAN` = exit `0`, `BLOCKED` = exit `1`, malformed input = exit `2`)

`record-goldfish` always writes `RUN_DIR/goldfish/round-NN-<stage>.{json,md}` and updates `manifest.json` + `STATE.md`. It marks the stage **`BLOCKED`** (exit `1`) if any of these trigger:

| Blocking Reason | Exact Trigger |
| :--- | :--- |
| `failed_or_missing_reviewers` | Any reviewer entry has `"status": "not_run"` (failed reviewers never count as zero findings). |
| `paraphrase_failed` | `stage == "pre_lock"` and `"paraphrase_verified": false`. |
| `unresolved_blocking_findings` | Any `blocker` or `major` finding has `resolution` outside `{"fixed", "contested"}` OR empty `rationale`. |
| `missing_triz_analysis` | `stage == "pivot_triz"` and `triz_contradictions` is empty. |

`nit` findings (`accepted_nit`, `open`, `fixed`, `contested`) never block a stage.
