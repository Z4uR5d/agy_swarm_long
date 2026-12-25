# Evaluation Rubrics, Calibration Anchors & Anti-Leniency Gates

This reference defines the exact scoring profiles, hard minimums, calibration standards, 5 anti-leniency gates, and `REFINE` vs `PIVOT` rules enforced by `scripts/harness_ctl.py evaluate`.

---

## 1. Rubric Profiles, Weights & Hard Minimums

Aggregate pass requirement for both profiles: **`weighted_score >= 7.50`**, zero axes below their hard minimum, and zero triggered anti-leniency gates.

| Profile | Default `max_rounds` | Axis Key | Weight | Hard Min |
| :--- | :---: | :--- | :---: | :---: |
| **`frontend`** | `8` | `design_quality` | `0.35` | `7.5` |
| **`frontend`** | `8` | `originality` | `0.30` | `7.0` |
| **`frontend`** | `8` | `craft` | `0.20` | `7.0` |
| **`frontend`** | `8` | `functionality` | `0.15` | `7.5` |
| **`fullstack`** | `5` | `product_depth` | `0.30` | `7.5` |
| **`fullstack`** | `5` | `functionality` | `0.35` | `8.0` |
| **`fullstack`** | `5` | `visual_design` | `0.15` | `6.5` |
| **`fullstack`** | `5` | `code_quality` | `0.20` | `7.5` |

---

## 2. Calibration Anchors (`1`–`10` Scale)

Evaluators must resist score inflation and grade against concrete behavioral evidence.

| Band | Anchor Meaning | Frontend Examples | Fullstack / Tooling Examples |
| :---: | :--- | :--- | :--- |
| **`1`–`3`** | Broken, stubbed, or generic template slop | Purple-gradient-on-white-card SaaS template; unreadable contrast; dead buttons; broken mobile layout | Unimplemented endpoints; display-only UI stubs (e.g., interactive controls with no wired backend or state handler); crashes on primary flow; missing tests |
| **`4`–`6`** | Functional sketch with clear gaps or bland defaults | Clean Bootstrap/Tailwind defaults with safe palette and low visual identity; noticeable alignment or spacing drift; missing empty/error states | Happy path works manually, but edge cases fail, persistence drops state, contract criteria are incomplete, or code lacks validation |
| **`7`–`8`** | Solid shippable craft meeting contract | Cohesive custom typography/color system, clear hierarchy, responsive states, subtle purposeful motion, working interactions with minor polish notes | All `AC-` criteria verified live, clean error handling and exit codes, structured tests passing, minimal minor debt |
| **`9`–`10`** | Exceptional reference-grade execution | Distinct memorable art direction, razor-sharp pixel craft across themes/viewports, effortless interactive responsiveness | Bulletproof invariants, zero stubs, thorough negative-path tests, atomic/safe I/O, crisp docs aligned 1:1 with live behavior |

### Specific Penalties to Enforce

- **AI-Slop Aesthetic Penalty (`frontend` `design_quality` & `originality` <= `5.5`)**: Generic purple/indigo gradient hero over white rounded cards with stock filler copy and no intentional design system.
- **Display-Only Stub Penalty (`functionality` <= `4.0` + `stubbed_features` entry)**: Any visible control, button, slider, route, or CLI flag that renders/parses without executing real behavior.
- **Static-Only Warning**: Source reading alone does not prove runtime behavior; live tests, CLI invocations, HTTP calls, or interactive browser checks are mandatory unless `--allow-static` is explicitly authorized.

---

## 3. Five Deterministic Anti-Leniency Gates

Even if `weighted_score >= 7.50` and every axis clears its hard minimum, triggering **any** gate forces `verdict = "FAIL"`:

| Gate ID | Exact Trigger Condition |
| :--- | :--- |
| `live_verification_required` | `--allow-static` is `False` AND (`verification_mode != "live"` OR `len(evidence_commands) == 0`). |
| `unmet_contract_criteria` | `len(criteria_results) == 0`, OR any locked `AC-` ID in `manifest["contracts"]["round-NN"]["ac_ids"]` is missing from `criteria_results`, OR any entry has `passed` equal to `false`. |
| `open_blocking_bugs` | Any item in `bugs` has `severity` in `{"critical", "major"}`. |
| `stubbed_or_placeholder_features` | `len(stubbed_features) > 0`. |
| `rubber_stamp_leniency_suspect` | All 4 axis scores are `>= 9.8` AND (`len(critique_summary.strip()) < 80` OR (not `--allow-static` and `len(evidence_commands) < 2`)). |

---

## 4. `delta_from_previous` & `strategic_action` (`PASS` | `REFINE` | `PIVOT`)

- `delta_from_previous` is `null` on Round 1 (or when Round `N - 1` has no recorded evaluation). Otherwise it records `previous_round`, `previous_weighted_score`, `weighted_delta`, and per-axis `axis_deltas`.
- `strategic_action`:
  - **`PASS`**: `verdict == "PASS"`.
  - **`PIVOT`**: `verdict == "FAIL"` AND at least one trigger fires:
    - `low_absolute_score`: `weighted_score < 5.50`
    - `catastrophic_axis_deficit`: any axis has `scores[axis] < (hard_min - 2.0)`
    - `score_plateau_or_regression`: `delta_from_previous` exists AND `weighted_delta <= 0.15`
    - `persistent_axis_failure`: `round >= 3` AND any axis in `failed_axes` also failed in `round - 1`
  - **`REFINE`**: All other `verdict == "FAIL"` outcomes.

---

## 5. Exact `--scores-file` JSON Schema & Example

Save this payload to `run-dir/scores-01.json` and pass it to `harness_ctl.py evaluate`:

```json
{
  "verification_mode": "live",
  "scores": {
    "product_depth": 8.5,
    "functionality": 9.0,
    "visual_design": 8.0,
    "code_quality": 8.5
  },
  "criteria_results": [
    {
      "id": "AC-01",
      "passed": true,
      "evidence": "agy plugin validate --strict --json returned exit 0 with findings: []"
    },
    {
      "id": "AC-02",
      "passed": true,
      "evidence": "XML parse clean; 128x128 transparent canvas; bounds strictly inside [13, 115]"
    },
    {
      "id": "AC-03",
      "passed": true,
      "evidence": "rules/AGENTS.md starts with '#' heading, under 4000 bytes, explicit no-op outside /swarm"
    }
  ],
  "bugs": [
    {
      "id": "BUG-01",
      "severity": "minor",
      "location": "README.md:14",
      "summary": "Optional tightening of quickstart wording",
      "repro": "Inspect README.md quickstart section"
    }
  ],
  "stubbed_features": [],
  "evidence_commands": [
    "python -B -m unittest discover -s skills/swarm-harness/scripts -p test_*.py -v",
    "agy plugin validate --strict --json ~/.gemini/config/plugins/swarm-harness"
  ],
  "critique_summary": "All locked acceptance criteria passed live verification with deterministic exit codes. Minor prose tightening noted in README quickstart; no blocking defects or stubbed workflows detected."
}
```

### Exact Invocation

```bash
python -B skills/swarm-harness/scripts/harness_ctl.py evaluate run-dir \
  --round 1 \
  --evaluator evaluator \
  --scores-file run-dir/scores-01.json \
  --exit-on-verdict
```

Use `--scores-json JSON_STR` for inline payloads, or `--allow-static` only when static-only verification is explicitly permitted by the user.

---

## 6. Optional Headless EGM Goldfish Tie-In (`drift_audit` & `pivot_triz`)

When `model_plan.json` reports `egm.detected: true`:

1. **Before live `@evaluator` QA (`--stage drift_audit`)**: Dispatch a read-only `egm-codebase-details` / drift-report audit comparing `spec.md` to actual source files, populate `drift_items` with suspect stubs or missing wiring, and record it via `harness_ctl.py record-goldfish --round N --stage drift_audit`. Hand `goldfish/round-NN-drift_audit.md` to `@evaluator` so live Playwright/CLI checks target every suspect stub first.
2. **On `strategic_action: "PIVOT"` (`--stage pivot_triz`)**: Read `egm_pivot_hint` from `evaluations/round-NN.json`, dispatch `egm-inventive-catalyst` (`Mode: REVIEW`, `Model = roles.goldfish.catalyst_invoke_subagent_model`), record TRIZ contradiction patterns and secondary trade-offs via `harness_ctl.py record-goldfish --round N --stage pivot_triz`, and run `handoff` so `handoffs/round-NN.md` embeds both TRIZ and drift guidance for the fresh replacement worker.

See `references/egm-integration.md` for the full `record-goldfish` JSON schema and gate rules.
