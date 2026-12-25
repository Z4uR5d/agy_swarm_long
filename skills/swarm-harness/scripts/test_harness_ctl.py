#!/usr/bin/env python3
"""Comprehensive deterministic unittest suite for harness_ctl.py (AC-07)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = SCRIPT_DIR / "harness_ctl.py"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import harness_ctl  # noqa: E402


def sample_live_models(
    quota_overrides: Optional[Dict[str, str]] = None,
    include_non_gemini: bool = True,
    extra_top_level: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a realistic swarm(action='models', all=true) payload."""
    gemini_models = [
        "gemini-4-carbon-high",
        "gemini-4-carbon-low",
        "gemini-4-carbon-medium",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-low",
        "gemini-4-hydrogen-medium",
        "gemini-4-hydrogen-xhigh",
        "gemini-4-neon-high",
        "gemini-4-neon-low",
        "gemini-4-neon-medium",
        "gemini-4-neon-xhigh",
        "gemini-helium-high",
        "gemini-helium-low",
        "gemini-helium-medium",
        "gemini-helium-xhigh",
        "gemini-pro-orchestrator",
        "gemini-pro-orchestrator-neon",
    ]
    non_gemini_models = [
        "claude-opus-5-5-high",
        "claude-opus-5-5-low",
        "claude-opus-5-5-medium",
        "claude-sonnet-5-5-high",
        "claude-sonnet-5-5-low",
        "claude-sonnet-5-5-medium",
    ]
    models = (non_gemini_models if include_non_gemini else []) + gemini_models
    display_names = {m: f"Display {m}" for m in models}
    quotas: Dict[str, Dict[str, str]] = {}
    for m in models:
        q = "100%" if m.startswith("claude-") else "92%"
        if quota_overrides and m in quota_overrides:
            q = quota_overrides[m]
        quotas[m] = {"quota_remaining": q, "quota_resets": "2026-12-23T06:45:39Z"}

    payload: Dict[str, Any] = {
        "models": models,
        "display_names": display_names,
        "quotas": quotas,
    }
    if extra_top_level:
        payload.update(extra_top_level)
    return payload


def valid_contract_md(ac_count: int = 4, extra_text: str = "") -> str:
    """Create a valid round contract Markdown document with >=3 AC- items."""
    lines = [
        "# Round 01 Contract",
        "",
        "Reference link: <https://antigravity.google/schemas/v1/plugin.json>",
        "Safe tags: <br> <details><summary>Notes</summary>H<sub>2</sub>O</details>",
        "",
        "## Acceptance Criteria",
        "",
    ]
    for i in range(1, ac_count + 1):
        lines.append(f"- **AC-{i:02d}**: Requirement number {i} is verified live.")
    if extra_text:
        lines.extend(["", extra_text])
    lines.append("")
    return "\n".join(lines)


def passing_fullstack_scores(ac_ids: List[str]) -> Dict[str, Any]:
    return {
        "verification_mode": "live",
        "scores": {
            "product_depth": 8.5,
            "functionality": 9.0,
            "visual_design": 8.0,
            "code_quality": 8.8,
        },
        "criteria_results": [
            {"id": ac_id, "passed": True, "evidence": f"Verified {ac_id} live"}
            for ac_id in ac_ids
        ],
        "bugs": [],
        "stubbed_features": [],
        "evidence_commands": [
            "python -B -m unittest discover -v",
            "agy plugin validate --strict --json",
        ],
        "critique_summary": (
            "All acceptance criteria passed live execution with clean edge-case handling, "
            "deterministic exit codes, and zero regressions."
        ),
    }


def passing_frontend_scores(ac_ids: List[str]) -> Dict[str, Any]:
    return {
        "verification_mode": "live",
        "scores": {
            "design_quality": 8.4,
            "originality": 8.0,
            "craft": 7.8,
            "functionality": 8.2,
        },
        "criteria_results": [
            {"id": ac_id, "passed": True, "evidence": f"Live browser check for {ac_id}"}
            for ac_id in ac_ids
        ],
        "bugs": [],
        "stubbed_features": [],
        "evidence_commands": [
            "playwright test --project=chromium",
            "npm run build",
        ],
        "critique_summary": (
            "Strong cohesive visual hierarchy, crisp typography, responsive layout, "
            "and verified live interactive state transitions across viewports."
        ),
    }


class CLITestBase(unittest.TestCase):
    """Base test helper invoking harness_ctl.main in-process with captured streams."""

    def run_cli(self, argv: List[str]) -> Tuple[int, str, str]:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            code = harness_ctl.main(argv)
        return code, out_buf.getvalue(), err_buf.getvalue()

    def init_and_lock(
        self,
        run_dir: Path,
        *,
        profile: str = "fullstack",
        mode: str = "continuous",
        round_num: int = 1,
        ac_count: int = 4,
    ) -> Tuple[List[str], str]:
        code, _, err = self.run_cli(
            [
                "init",
                str(run_dir),
                "--title",
                "Test Swarm Harness Run",
                "--profile",
                profile,
                "--mode",
                mode,
            ]
        )
        self.assertEqual(code, 0, msg=err)
        contract_path = run_dir / "contracts" / f"round-{round_num:02d}.md"
        contract_path.write_text(valid_contract_md(ac_count=ac_count), encoding="utf-8")
        code, out, err = self.run_cli(
            ["lock-contract", str(run_dir), "--round", str(round_num), "--approved-by", "coordinator"]
        )
        self.assertEqual(code, 0, msg=err)
        locked = json.loads(out)
        return locked["ac_ids"], locked["sha256"]


class TestResolveModels(CLITestBase):
    """AC-07 (a), (b), (c): Gemini ladders, orchestrator exclusion, GAN diversity, quotas, modes."""

    def test_standard_live_models_resolution_and_gan_diversity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            models_path = Path(tmp) / "models.json"
            models_path.write_text(json.dumps(sample_live_models()), encoding="utf-8")

            code, out, err = self.run_cli(
                ["resolve-models", "--models-file", str(models_path), "--run-dir", str(run_dir)]
            )
            self.assertEqual(code, 0, msg=err)
            plan = json.loads(out)

            self.assertEqual(plan["schema_version"], "1.1.0")
            self.assertEqual(plan["resolved_mode"], "continuous")
            self.assertTrue(plan["gan_diverse"])
            self.assertEqual(plan["roles"]["coordinator"]["model"], "gemini-4-neon-high")
            self.assertEqual(plan["roles"]["planner"]["model"], "gemini-4-carbon-high")
            self.assertEqual(plan["roles"]["generator"]["model"], "gemini-4-neon-high")
            self.assertEqual(
                plan["roles"]["generator"]["pivot_escalation_model"], "gemini-4-neon-xhigh"
            )
            self.assertEqual(plan["roles"]["generator_shard"]["model"], "gemini-helium-high")
            self.assertEqual(plan["roles"]["evaluator"]["model"], "gemini-4-carbon-high")
            self.assertTrue(plan["roles"]["evaluator"]["fresh_instance_required"])
            self.assertTrue(plan["roles"]["evaluator"]["never_fork"])
            self.assertEqual(plan["roles"]["monitor"]["model"], "gemini-helium-low")

            excluded = {e["model"]: e["reason"] for e in plan["excluded_models"]}
            self.assertEqual(
                excluded["gemini-pro-orchestrator"], "composite_orchestrator_meta_model"
            )
            self.assertEqual(
                excluded["gemini-pro-orchestrator-neon"], "composite_orchestrator_meta_model"
            )
            self.assertEqual(excluded["claude-opus-5-5-high"], "non_gemini_excluded")

            self.assertIn("Settings > Models & Usage", plan["billing_notes"]["personal"])
            self.assertIn("gemini.admin.google.com", plan["billing_notes"]["workspace"])

            self.assertTrue((run_dir / "model_plan.json").is_file())
            self.assertTrue((run_dir / "MODEL_DECISION.md").is_file())

    def test_cross_family_gan_diversity_when_carbon_exhausted(self) -> None:
        overrides = {
            "gemini-4-carbon-high": "0%",
            "gemini-4-carbon-medium": "0%",
            "gemini-4-carbon-low": "0%",
        }
        code, out, err = self.run_cli(
            ["resolve-models", "--models-json", json.dumps(sample_live_models(overrides))]
        )
        self.assertEqual(code, 0, msg=err)
        plan = json.loads(out)
        self.assertEqual(plan["roles"]["generator"]["model"], "gemini-4-neon-high")
        # Evaluator base ladder has neon-xhigh before helium-xhigh, but GAN diversity
        # must prioritize cross-family helium-xhigh over same-family neon-xhigh.
        self.assertEqual(plan["roles"]["evaluator"]["model"], "gemini-helium-xhigh")
        self.assertTrue(plan["gan_diverse"])
        self.assertNotEqual(
            plan["roles"]["generator"]["family"], plan["roles"]["evaluator"]["family"]
        )

    def test_same_family_evaluator_fallback_sets_gan_diverse_false(self) -> None:
        payload = {
            "models": ["gemini-4-neon-high", "gemini-4-neon-xhigh", "gemini-4-neon-low"],
            "quotas": {},
        }
        code, out, err = self.run_cli(["resolve-models", "--models-json", json.dumps(payload)])
        self.assertEqual(code, 0, msg=err)
        plan = json.loads(out)
        self.assertFalse(plan["gan_diverse"])
        self.assertEqual(plan["roles"]["evaluator"]["model"], "gemini-4-neon-xhigh")
        self.assertTrue(any("GAN diversity" in w for w in plan["warnings"]))

    def test_low_quota_conserves_medium_and_triggers_sprint_mode(self) -> None:
        all_models = sample_live_models(include_non_gemini=False)
        for m in all_models["quotas"]:
            all_models["quotas"][m]["quota_remaining"] = "12%"

        code, out, err = self.run_cli(["resolve-models", "--models-json", json.dumps(all_models)])
        self.assertEqual(code, 0, msg=err)
        plan = json.loads(out)
        self.assertEqual(plan["roles"]["coordinator"]["model"], "gemini-4-neon-medium")
        self.assertEqual(plan["roles"]["generator"]["model"], "gemini-4-neon-medium")
        self.assertEqual(plan["resolved_mode"], "sprint")
        self.assertTrue(len(plan["warnings"]) >= 2)

    def test_healthy_candidates_beat_low_quota_candidates(self) -> None:
        overrides = {
            "gemini-4-neon-high": "10%",
            "gemini-4-neon-xhigh": "10%",
            "gemini-4-neon-medium": "10%",
        }
        code, out, err = self.run_cli(
            ["resolve-models", "--models-json", json.dumps(sample_live_models(overrides))]
        )
        self.assertEqual(code, 0, msg=err)
        plan = json.loads(out)
        self.assertEqual(plan["roles"]["generator"]["model"], "gemini-4-carbon-high")
        self.assertEqual(plan["roles"]["evaluator"]["model"], "gemini-helium-xhigh")
        self.assertTrue(plan["gan_diverse"])

    def test_zero_quota_fails_without_ai_credits_and_recovers_with_ai_credits(self) -> None:
        all_zero = sample_live_models()
        for m in all_zero["quotas"]:
            if m.startswith("gemini-"):
                all_zero["quotas"][m]["quota_remaining"] = "0%"

        # Without --ai-credits or --allow-non-gemini -> exit 1
        code, _, err = self.run_cli(["resolve-models", "--models-json", json.dumps(all_zero)])
        self.assertEqual(code, 1)
        self.assertIn("No usable models", err)

        # With --ai-credits -> overrides 0% Gemini exclusion, keeps continuous mode
        code, out, err = self.run_cli(
            ["resolve-models", "--models-json", json.dumps(all_zero), "--ai-credits"]
        )
        self.assertEqual(code, 0, msg=err)
        plan = json.loads(out)
        self.assertTrue(plan["ai_credits_override"])
        self.assertEqual(plan["roles"]["generator"]["model"], "gemini-4-neon-high")
        self.assertEqual(plan["roles"]["evaluator"]["model"], "gemini-4-carbon-high")
        self.assertEqual(plan["resolved_mode"], "continuous")

        # With --allow-non-gemini (and no --ai-credits) -> falls back to Claude
        code, out, err = self.run_cli(
            ["resolve-models", "--models-json", json.dumps(all_zero), "--allow-non-gemini"]
        )
        self.assertEqual(code, 0, msg=err)
        plan = json.loads(out)
        self.assertTrue(plan["allow_non_gemini"])
        self.assertEqual(plan["roles"]["generator"]["model"], "claude-opus-5-5-high")
        self.assertEqual(plan["roles"]["monitor"]["model"], "claude-sonnet-5-5-low")

    def test_adaptive_mode_parallel_shards_and_hydrogen_fallback(self) -> None:
        # >=3 shards -> auto resolves to sprint
        code, out, err = self.run_cli(
            [
                "resolve-models",
                "--models-json",
                json.dumps(sample_live_models()),
                "--parallel-shards",
                "3",
            ]
        )
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(json.loads(out)["resolved_mode"], "sprint")

        # Explicit --mode continuous overrides auto heuristic
        code, out, err = self.run_cli(
            [
                "resolve-models",
                "--models-json",
                json.dumps(sample_live_models()),
                "--parallel-shards",
                "4",
                "--mode",
                "continuous",
            ]
        )
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(json.loads(out)["resolved_mode"], "continuous")

        # Hydrogen-only generator -> auto resolves to sprint
        hydro = {
            "models": ["gemini-4-hydrogen-high", "gemini-4-hydrogen-medium", "gemini-4-hydrogen-low"],
            "quotas": {},
        }
        code, out, err = self.run_cli(["resolve-models", "--models-json", json.dumps(hydro)])
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(json.loads(out)["resolved_mode"], "sprint")

        # Invalid --parallel-shards < 1 -> exit 2
        code, _, _ = self.run_cli(
            [
                "resolve-models",
                "--models-json",
                json.dumps(sample_live_models()),
                "--parallel-shards",
                "0",
            ]
        )
        self.assertEqual(code, 2)


class TestInitAndContracts(CLITestBase):
    """AC-07 (d): init preservation, lock-contract validation, check-contract exit codes 0/1/2."""

    def test_init_preserves_existing_spec_and_model_decision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            (run_dir / "spec.md").write_text("# Existing Spec\n", encoding="utf-8")
            (run_dir / "MODEL_DECISION.md").write_text("# Existing Decision\n", encoding="utf-8")
            models_file = Path(tmp) / "raw_models.json"
            models_file.write_text(json.dumps(sample_live_models()), encoding="utf-8")

            code, out, err = self.run_cli(
                [
                    "init",
                    str(run_dir),
                    "--title",
                    "Preservation Test",
                    "--profile",
                    "frontend",
                    "--models-file",
                    str(models_file),
                ]
            )
            self.assertEqual(code, 0, msg=err)
            res = json.loads(out)
            self.assertEqual(res["max_rounds"], 8)  # frontend default
            self.assertEqual(res["mode"], "continuous")
            self.assertEqual((run_dir / "spec.md").read_text(encoding="utf-8"), "# Existing Spec\n")
            self.assertEqual(
                (run_dir / "MODEL_DECISION.md").read_text(encoding="utf-8"),
                "# Existing Decision\n",
            )
            self.assertTrue((run_dir / "model_plan.json").is_file())
            self.assertTrue((run_dir / "manifest.json").is_file())
            self.assertTrue((run_dir / "STATE.md").is_file())

    def test_lock_contract_rejects_placeholders_and_allows_safe_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            self.run_cli(["init", str(run_dir), "--title", "Contract Validation"])
            cpath = run_dir / "contracts" / "round-01.md"

            # Angle-bracket placeholder -> exit 1
            cpath.write_text(valid_contract_md(extra_text="Owner: <WORKER_NAME>"), encoding="utf-8")
            code, out, _ = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertIn("<WORKER_NAME>", json.loads(out)["placeholders"])

            # TODO:/TBD:/FIXME: marker -> exit 1
            cpath.write_text(valid_contract_md(extra_text="TODO: fill later"), encoding="utf-8")
            code, out, _ = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertIn("TODO:", json.loads(out)["placeholders"])

            # Mustache template marker -> exit 1
            cpath.write_text(valid_contract_md(extra_text="Path: {{RUN_DIR}}"), encoding="utf-8")
            code, out, _ = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertIn("{{RUN_DIR}}", json.loads(out)["placeholders"])

            # Fewer than 3 distinct AC- criteria -> exit 1
            cpath.write_text(valid_contract_md(ac_count=2), encoding="utf-8")
            code, out, _ = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["reason"], "insufficient_acceptance_criteria")

            # Clean contract with safe HTML tags + <https://...> autolink -> exit 0
            cpath.write_text(valid_contract_md(ac_count=3), encoding="utf-8")
            code, out, err = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 0, msg=err)
            locked = json.loads(out)
            self.assertEqual(locked["status"], "LOCKED")
            self.assertEqual(locked["ac_count"], 3)

    def test_check_contract_exit_codes_2_0_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"

            # Missing manifest.json -> exit 2
            code, out, _ = self.run_cli(["check-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(out)["status"], "MISSING_OR_UNLOCKED")

            # Unlocked round -> exit 2
            self.run_cli(["init", str(run_dir), "--title", "Check Contract Test"])
            code, out, _ = self.run_cli(["check-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(out)["status"], "MISSING_OR_UNLOCKED")

            # Locked and intact -> exit 0
            cpath = run_dir / "contracts" / "round-01.md"
            cpath.write_text(valid_contract_md(ac_count=3), encoding="utf-8")
            self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            code, out, _ = self.run_cli(["check-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["status"], "OK")

            # 1-byte tamper -> exit 1
            cpath.write_text(cpath.read_text(encoding="utf-8") + " ", encoding="utf-8")
            code, out, _ = self.run_cli(["check-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["status"], "TAMPERED")

            # Deleted contract file after lock -> exit 2
            cpath.unlink()
            code, out, _ = self.run_cli(["check-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 2)
            self.assertEqual(json.loads(out)["status"], "MISSING_OR_UNLOCKED")


class TestEvaluateRubricsAndGates(CLITestBase):
    """AC-07 (e), (f): frontend/fullstack rubrics, 5 anti-leniency gates, delta, PASS/REFINE/PIVOT."""

    def test_fullstack_and_frontend_weighted_pass_and_hard_mins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Fullstack PASS
            fs_dir = Path(tmp) / "fs"
            ac_ids, _ = self.init_and_lock(fs_dir, profile="fullstack", ac_count=3)
            scores = passing_fullstack_scores(ac_ids)
            code, out, err = self.run_cli(
                [
                    "evaluate",
                    str(fs_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "evaluator",
                    "--scores-json",
                    json.dumps(scores),
                    "--exit-on-verdict",
                ]
            )
            self.assertEqual(code, 0, msg=err)
            ev = json.loads(out)
            # 8.5*0.30 + 9.0*0.35 + 8.0*0.15 + 8.8*0.20 = 2.55 + 3.15 + 1.20 + 1.76 = 8.66
            self.assertEqual(ev["weighted_score"], 8.66)
            self.assertEqual(ev["verdict"], "PASS")
            self.assertEqual(ev["strategic_action"], "PASS")
            self.assertIsNone(ev["delta_from_previous"])
            self.assertTrue((fs_dir / "evaluations" / "round-01.json").is_file())
            self.assertTrue((fs_dir / "evaluations" / "round-01.md").is_file())

            # Frontend PASS
            fe_dir = Path(tmp) / "fe"
            fe_acs, _ = self.init_and_lock(fe_dir, profile="frontend", ac_count=3)
            fe_scores = passing_frontend_scores(fe_acs)
            code, out, err = self.run_cli(
                [
                    "evaluate",
                    str(fe_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "evaluator",
                    "--scores-json",
                    json.dumps(fe_scores),
                    "--exit-on-verdict",
                ]
            )
            self.assertEqual(code, 0, msg=err)
            fe_ev = json.loads(out)
            # 8.4*0.35 + 8.0*0.30 + 7.8*0.20 + 8.2*0.15 = 2.94 + 2.40 + 1.56 + 1.23 = 8.13
            self.assertEqual(fe_ev["weighted_score"], 8.13)
            self.assertEqual(fe_ev["verdict"], "PASS")

            # Hard minimum failure (functionality < 8.0 in fullstack despite aggregate >= 7.50)
            fs_fail = passing_fullstack_scores(ac_ids)
            fs_fail["scores"] = {
                "product_depth": 9.0,
                "functionality": 7.9,
                "visual_design": 9.0,
                "code_quality": 9.0,
            }
            code, out, _ = self.run_cli(
                [
                    "evaluate",
                    str(fs_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "evaluator",
                    "--scores-json",
                    json.dumps(fs_fail),
                    "--exit-on-verdict",
                ]
            )
            self.assertEqual(code, 1)
            fail_ev = json.loads(out)
            self.assertEqual(fail_ev["verdict"], "FAIL")
            self.assertEqual(fail_ev["failed_axes"], ["functionality"])
            self.assertEqual(fail_ev["strategic_action"], "REFINE")

    def test_all_five_anti_leniency_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "gates"
            ac_ids, _ = self.init_and_lock(run_dir, profile="fullstack", ac_count=3)

            # Gate 1: live_verification_required
            s1 = passing_fullstack_scores(ac_ids)
            s1["verification_mode"] = "static"
            s1["evidence_commands"] = []
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(s1)]
            )
            self.assertEqual(code, 0)  # without --exit-on-verdict exits 0
            ev1 = json.loads(out)
            self.assertEqual(ev1["verdict"], "FAIL")
            self.assertIn("live_verification_required", ev1["triggered_gates"])

            # With --allow-static -> Gate 1 bypassed and verdict PASS
            code, out, _ = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "eval",
                    "--scores-json",
                    json.dumps(s1),
                    "--allow-static",
                    "--exit-on-verdict",
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["verdict"], "PASS")

            # Gate 2: unmet_contract_criteria (missing AC-03)
            s2 = passing_fullstack_scores(ac_ids[:2])
            code, out, _ = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "eval",
                    "--scores-json",
                    json.dumps(s2),
                    "--exit-on-verdict",
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("unmet_contract_criteria", json.loads(out)["triggered_gates"])

            # Gate 3: open_blocking_bugs (major/critical fail; minor alone does NOT block)
            s3 = passing_fullstack_scores(ac_ids)
            s3["bugs"] = [{"id": "BUG-01", "severity": "major", "location": "a.py:1", "summary": "broken"}]
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(s3)]
            )
            self.assertIn("open_blocking_bugs", json.loads(out)["triggered_gates"])

            s3_minor = passing_fullstack_scores(ac_ids)
            s3_minor["bugs"] = [{"id": "BUG-02", "severity": "minor", "location": "a.py:2", "summary": "nit"}]
            code, out, _ = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "eval",
                    "--scores-json",
                    json.dumps(s3_minor),
                    "--exit-on-verdict",
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["verdict"], "PASS")

            # Gate 4: stubbed_or_placeholder_features
            s4 = passing_fullstack_scores(ac_ids)
            s4["stubbed_features"] = ["Audio export button is display-only"]
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(s4)]
            )
            self.assertIn("stubbed_or_placeholder_features", json.loads(out)["triggered_gates"])

            # Gate 5: rubber_stamp_leniency_suspect
            s5 = passing_fullstack_scores(ac_ids)
            s5["scores"] = {
                "product_depth": 9.9,
                "functionality": 10.0,
                "visual_design": 9.8,
                "code_quality": 9.9,
            }
            s5["critique_summary"] = "Looks great!"  # < 80 chars
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(s5)]
            )
            self.assertIn("rubber_stamp_leniency_suspect", json.loads(out)["triggered_gates"])

    def test_delta_from_previous_and_pivot_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "trajectory"
            ac_ids, _ = self.init_and_lock(run_dir, profile="fullstack", round_num=1, ac_count=3)

            # Round 1: moderate FAIL -> REFINE
            r1 = passing_fullstack_scores(ac_ids)
            r1["scores"] = {
                "product_depth": 7.0,
                "functionality": 7.0,
                "visual_design": 7.0,
                "code_quality": 7.0,
            }
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(r1)]
            )
            self.assertEqual(code, 0)
            ev1 = json.loads(out)
            self.assertEqual(ev1["verdict"], "FAIL")
            self.assertEqual(ev1["strategic_action"], "REFINE")

            # Round 2: plateau (+0.10 <= 0.15) -> PIVOT
            (run_dir / "contracts" / "round-02.md").write_text(valid_contract_md(3), encoding="utf-8")
            self.run_cli(["lock-contract", str(run_dir), "--round", "2"])
            r2 = passing_fullstack_scores(ac_ids)
            r2["scores"] = {
                "product_depth": 7.1,
                "functionality": 7.1,
                "visual_design": 7.1,
                "code_quality": 7.1,
            }
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "2", "--evaluator", "eval", "--scores-json", json.dumps(r2)]
            )
            ev2 = json.loads(out)
            self.assertEqual(ev2["delta_from_previous"]["previous_round"], 1)
            self.assertEqual(ev2["delta_from_previous"]["weighted_delta"], 0.1)
            self.assertEqual(ev2["strategic_action"], "PIVOT")
            self.assertIn("score_plateau_or_regression", ev2["pivot_reasons"])

            # Round 3: improves by +0.50, but persistent axis failure on functionality (still < 8.0) -> PIVOT
            (run_dir / "contracts" / "round-03.md").write_text(valid_contract_md(3), encoding="utf-8")
            self.run_cli(["lock-contract", str(run_dir), "--round", "3"])
            r3 = passing_fullstack_scores(ac_ids)
            r3["scores"] = {
                "product_depth": 8.0,
                "functionality": 7.5,  # still fails hard min 8.0 like Round 2
                "visual_design": 7.5,
                "code_quality": 8.0,
            }
            code, out, _ = self.run_cli(
                ["evaluate", str(run_dir), "--round", "3", "--evaluator", "eval", "--scores-json", json.dumps(r3)]
            )
            ev3 = json.loads(out)
            self.assertEqual(ev3["strategic_action"], "PIVOT")
            self.assertIn("persistent_axis_failure", ev3["pivot_reasons"])

            # Catastrophic axis deficit & low_absolute_score -> PIVOT on Round 1
            cat_dir = Path(tmp) / "catastrophic"
            cat_acs, _ = self.init_and_lock(cat_dir, profile="fullstack", round_num=1, ac_count=3)
            rcat = passing_fullstack_scores(cat_acs)
            rcat["scores"] = {
                "product_depth": 5.0,
                "functionality": 5.0,  # < 8.0 - 2.0
                "visual_design": 5.0,
                "code_quality": 5.0,
            }
            _, out, _ = self.run_cli(
                ["evaluate", str(cat_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(rcat)]
            )
            ev_cat = json.loads(out)
            self.assertEqual(ev_cat["strategic_action"], "PIVOT")
            self.assertIn("low_absolute_score", ev_cat["pivot_reasons"])
            self.assertIn("catastrophic_axis_deficit", ev_cat["pivot_reasons"])

    def test_evaluate_blocks_tampered_contract_with_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "tamper"
            ac_ids, _ = self.init_and_lock(run_dir, profile="fullstack", round_num=1, ac_count=3)
            cpath = run_dir / "contracts" / "round-01.md"
            cpath.write_text(cpath.read_text(encoding="utf-8") + "\nTampered!\n", encoding="utf-8")

            code, out, _ = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "eval",
                    "--scores-json",
                    json.dumps(passing_fullstack_scores(ac_ids)),
                ]
            )
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["status"], "TAMPERED")


class TestHandoffSyncPlanAndSummary(CLITestBase):
    """AC-07 (g), (h): handoff reasons, sync-plan swarm_pane validation, summary & best_round."""

    def test_handoff_writes_worker_and_canonical_files_across_reasons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "handoff"
            ac_ids, sha = self.init_and_lock(run_dir, profile="fullstack", round_num=1, ac_count=3)

            # Record a failing eval with an open bug so handoff embeds snapshot
            s = passing_fullstack_scores(ac_ids)
            s["bugs"] = [{"id": "BUG-09", "severity": "major", "location": "cli.py:10", "summary": "Timeout"}]
            self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(s)]
            )

            for reason in ("context_anxiety", "stall", "quota", "sprint_boundary"):
                code, out, err = self.run_cli(
                    [
                        "handoff",
                        str(run_dir),
                        "--round",
                        "1",
                        "--worker",
                        f"gen-{reason[:4]}",
                        "--reason",
                        reason,
                        "--completed",
                        "Implemented core parser",
                        "--next-steps",
                        "Fix BUG-09 timeout handling",
                    ]
                )
                self.assertEqual(code, 0, msg=err)
                rec = json.loads(out)
                self.assertTrue((run_dir / rec["worker_path"]).is_file())
                self.assertTrue((run_dir / rec["canonical_path"]).is_file())

            canonical = (run_dir / "handoffs" / "round-01.md").read_text(encoding="utf-8")
            self.assertIn(sha, canonical)
            self.assertIn("BUG-09", canonical)
            self.assertIn("Clean-Slate Replacement Protocol", canonical)
            self.assertIn("none (inherit workspace)", canonical)

    def test_sync_plan_validation_and_outcome_partition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "sync"
            run_dir.mkdir()
            plan_json = Path(tmp) / "pane" / "plan.json"

            # Valid auto-generated single thread with list-form roster
            roster_list = [
                {"name": "gen-cli", "task": "Build deterministic Python harness CLI"},
                {"name": "gen-bundle", "task": "Author plugin manifest, logo, rules, and docs"},
            ]
            code, out, err = self.run_cli(
                [
                    "sync-plan",
                    str(run_dir),
                    "--plan-json",
                    str(plan_json),
                    "--goal-title",
                    "Build Swarm Harness Plugin v1",
                    "--goal-line",
                    "Ship validated Antigravity plugin with CLI and docs",
                    "--roster-json",
                    json.dumps(roster_list),
                ]
            )
            self.assertEqual(code, 0, msg=err)
            plan = json.loads(out)
            self.assertEqual(len(plan["threads"]), 1)
            self.assertEqual(plan["threads"][0]["tasks"], ["gen-cli", "gen-bundle"])
            self.assertTrue(plan_json.is_file())
            self.assertTrue((run_dir / "last_plan.json").is_file())

            # Reject title with < 4 words -> exit 1
            code, _, _ = self.run_cli(
                [
                    "sync-plan",
                    str(run_dir),
                    "--plan-json",
                    str(plan_json),
                    "--goal-title",
                    "Too Short",
                    "--goal-line",
                    "Valid short goal line",
                    "--roster-json",
                    json.dumps({"gen-cli": "Build CLI"}),
                ]
            )
            self.assertEqual(code, 1)

            # Reject goal-line > 12 words -> exit 1
            code, _, _ = self.run_cli(
                [
                    "sync-plan",
                    str(run_dir),
                    "--plan-json",
                    str(plan_json),
                    "--goal-title",
                    "Valid Four Word Title",
                    "--goal-line",
                    "one two three four five six seven eight nine ten eleven twelve thirteen",
                    "--roster-json",
                    json.dumps({"gen-cli": "Build CLI"}),
                ]
            )
            self.assertEqual(code, 1)

            # Reject 1-thread-per-agent named after roster worker -> exit 1
            bad_threads = [
                {"id": "gen-cli", "title": "CLI Work", "goal": "Write CLI", "tasks": ["gen-cli"]},
                {"id": "gen-bundle", "title": "Bundle Work", "goal": "Write docs", "tasks": ["gen-bundle"]},
            ]
            code, _, err = self.run_cli(
                [
                    "sync-plan",
                    str(run_dir),
                    "--plan-json",
                    str(plan_json),
                    "--goal-title",
                    "Build Swarm Harness Plugin v1",
                    "--goal-line",
                    "Ship validated Antigravity plugin",
                    "--roster-json",
                    json.dumps({"gen-cli": "Build CLI", "gen-bundle": "Write bundle"}),
                    "--threads-json",
                    json.dumps(bad_threads),
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("outcome", err.lower())

            # Reject duplicate/unassigned worker partition -> exit 1
            dup_threads = [
                {"id": "t-build", "title": "Core Build", "goal": "Ship core", "tasks": ["gen-cli", "gen-cli"]}
            ]
            code, _, _ = self.run_cli(
                [
                    "sync-plan",
                    str(run_dir),
                    "--plan-json",
                    str(plan_json),
                    "--goal-title",
                    "Build Swarm Harness Plugin v1",
                    "--goal-line",
                    "Ship validated Antigravity plugin",
                    "--roster-json",
                    json.dumps({"gen-cli": "Build CLI", "gen-bundle": "Write bundle"}),
                    "--threads-json",
                    json.dumps(dup_threads),
                ]
            )
            self.assertEqual(code, 1)

    def test_summary_json_and_markdown_best_round_and_live_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "summary"
            ac_ids, _ = self.init_and_lock(run_dir, profile="fullstack", round_num=1, ac_count=3)

            # Round 1: PASS 9.00
            s1 = passing_fullstack_scores(ac_ids)
            s1["scores"] = {
                "product_depth": 9.0,
                "functionality": 9.0,
                "visual_design": 9.0,
                "code_quality": 9.0,
            }
            self.run_cli(
                ["evaluate", str(run_dir), "--round", "1", "--evaluator", "eval", "--scores-json", json.dumps(s1)]
            )

            # Round 2: FAIL 8.20 (middle iteration R1 outperformed R2)
            (run_dir / "contracts" / "round-02.md").write_text(valid_contract_md(3), encoding="utf-8")
            self.run_cli(["lock-contract", str(run_dir), "--round", "2"])
            s2 = passing_fullstack_scores(ac_ids)
            s2["scores"] = {
                "product_depth": 8.5,
                "functionality": 7.9,
                "visual_design": 8.5,
                "code_quality": 8.2,
            }
            self.run_cli(
                ["evaluate", str(run_dir), "--round", "2", "--evaluator", "eval", "--scores-json", json.dumps(s2)]
            )

            # Tamper round-02 contract after evaluation to test live integrity re-check in summary
            c2 = run_dir / "contracts" / "round-02.md"
            c2.write_text(c2.read_text(encoding="utf-8") + "edited", encoding="utf-8")

            code, out, err = self.run_cli(["summary", str(run_dir), "--json"])
            self.assertEqual(code, 0, msg=err)
            doc = json.loads(out)
            self.assertEqual(doc["best_round"]["round"], 1)
            self.assertEqual(doc["best_round"]["weighted_score"], 9.0)
            statuses = {c["key"]: c["integrity_status"] for c in doc["contracts"]}
            self.assertEqual(statuses["round-01"], "OK")
            self.assertEqual(statuses["round-02"], "TAMPERED")

            # Markdown output mode
            code, md_out, err = self.run_cli(["summary", str(run_dir)])
            self.assertEqual(code, 0, msg=err)
            self.assertIn("# Harness Summary:", md_out)
            self.assertIn("**Best Round**: `round-01`", md_out)

    def test_subprocess_utf8_cli_help_and_exit_codes(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT_PATH), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        for subcmd in (
            "resolve-models",
            "init",
            "lock-contract",
            "check-contract",
            "evaluate",
            "handoff",
            "sync-plan",
            "summary",
            "record-goldfish",
        ):
            self.assertIn(subcmd, proc.stdout)

    def test_rejects_non_finite_floats_and_quota_percentages(self) -> None:
        # BUG-01: NaN / Infinity string quotas and raw JSON constants must exit 2 cleanly.
        for bad_quota in ("NaN%", "nan%", "Infinity%", "-inf%"):
            payload = {
                "models": ["gemini-4-neon-high"],
                "quotas": {"gemini-4-neon-high": {"quota_remaining": bad_quota}},
            }
            code, _, err = self.run_cli(["resolve-models", "--models-json", json.dumps(payload)])
            self.assertEqual(code, 2, msg=f"Expected exit 2 for quota {bad_quota}")
            self.assertIn("non-finite", err.lower())

        # Raw non-RFC-8259 JSON NaN/Infinity in resolve-models and evaluate -> exit 2
        raw_nan_models = '{"models":["gemini-4-neon-high"],"quotas":{"gemini-4-neon-high":{"quota_remaining":NaN}}}'
        code, _, err = self.run_cli(["resolve-models", "--models-json", raw_nan_models])
        self.assertEqual(code, 2)
        self.assertIn("non-finite", err.lower())

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "nan_eval"
            ac_ids, _ = self.init_and_lock(run_dir, profile="fullstack", round_num=1, ac_count=3)
            raw_nan_scores = (
                '{"verification_mode":"live","scores":{"product_depth":NaN,'
                '"functionality":9.0,"visual_design":8.0,"code_quality":8.5},'
                '"criteria_results":[{"id":"AC-01","passed":true},'
                '{"id":"AC-02","passed":true},{"id":"AC-03","passed":true}],'
                '"evidence_commands":["pytest"]}'
            )
            code, _, err = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "eval",
                    "--scores-json",
                    raw_nan_scores,
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("non-finite", err.lower())

            # Direct Python float('nan') / float('inf') guard in _validate_scores_payload
            bad_scores = passing_fullstack_scores(ac_ids)
            bad_scores["scores"]["functionality"] = float("nan")
            with self.assertRaises(harness_ctl.HarnessError) as ctx:
                harness_ctl._validate_scores_payload(bad_scores, "fullstack")
            self.assertEqual(ctx.exception.exit_code, 2)

            bad_scores["scores"]["functionality"] = float("inf")
            with self.assertRaises(harness_ctl.HarnessError) as ctx2:
                harness_ctl._validate_scores_payload(bad_scores, "fullstack")
            self.assertEqual(ctx2.exception.exit_code, 2)

    def test_non_utf8_binary_files_exit_2_without_traceback(self) -> None:
        # BUG-02: Non-UTF-8 binary files must exit 2 cleanly without Python tracebacks.
        with tempfile.TemporaryDirectory() as tmp:
            bin_models = Path(tmp) / "binary_models.json"
            bin_models.write_bytes(b"\xff\xfe\x00\x80\x81not-utf8")

            proc_models = subprocess.run(
                [sys.executable, "-B", str(SCRIPT_PATH), "resolve-models", "--models-file", str(bin_models)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_models.returncode, 2)
            self.assertNotIn("Traceback", proc_models.stderr)
            self.assertIn("Error:", proc_models.stderr)

            bad_run = Path(tmp) / "bad_manifest_run"
            bad_run.mkdir()
            (bad_run / "manifest.json").write_bytes(b"\x80\x81\x82\xff")

            proc_manifest = subprocess.run(
                [sys.executable, "-B", str(SCRIPT_PATH), "summary", str(bad_run), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_manifest.returncode, 2)
            self.assertNotIn("Traceback", proc_manifest.stderr)
            self.assertIn("Error:", proc_manifest.stderr)

            # Non-UTF-8 contract file -> exit 2 cleanly
            bad_contract_run = Path(tmp) / "bad_contract_run"
            code, _, _ = self.run_cli(["init", str(bad_contract_run), "--title", "Binary Contract Test"])
            self.assertEqual(code, 0)
            (bad_contract_run / "contracts" / "round-01.md").write_bytes(b"\xff\xfe\x80\x81")
            proc_contract = subprocess.run(
                [sys.executable, "-B", str(SCRIPT_PATH), "lock-contract", str(bad_contract_run), "--round", "1"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_contract.returncode, 2)
            self.assertNotIn("Traceback", proc_contract.stderr)
            self.assertIn("Error:", proc_contract.stderr)


class TestEgmGoldfishIntegration(CLITestBase):
    """Tests for headless Elephant-Goldfish Model (egm) auto-detection, record-goldfish, and gates."""

    def _create_fake_egm_plugin(self, root: Path) -> Path:
        egm_dir = root / "egm"
        (egm_dir / "agents").mkdir(parents=True)
        (egm_dir / "resources" / "document_standards").mkdir(parents=True)
        (egm_dir / "plugin.json").write_text(json.dumps({"name": "egm"}), encoding="utf-8")
        for fname, pname in (
            ("comprehension.md", "egm-comprehension"),
            ("design_critic.md", "egm-design"),
            ("inventive_catalyst.md", "egm-inventive-catalyst"),
            ("zoom_out.md", "egm-zoom-out"),
        ):
            (egm_dir / "agents" / fname).write_text(
                f"---\nname: {pname}\ndescription: Test persona\n---\nBody\n",
                encoding="utf-8",
            )
        (egm_dir / "resources" / "document_standards" / "feature-spec-standard.md").write_text(
            "# Feature Spec Standard\n", encoding="utf-8"
        )
        return egm_dir

    def test_resolve_models_goldfish_cross_family_and_egm_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            egm_dir = self._create_fake_egm_plugin(Path(tmp))
            run_dir = Path(tmp) / "run"

            code, out, err = self.run_cli(
                [
                    "resolve-models",
                    "--models-json",
                    json.dumps(sample_live_models()),
                    "--egm-dir",
                    str(egm_dir),
                    "--run-dir",
                    str(run_dir),
                ]
            )
            self.assertEqual(code, 0, msg=err)
            plan = json.loads(out)

            # Planner is carbon -> goldfish must prefer cross-family helium-high
            self.assertEqual(plan["roles"]["planner"]["family"], "carbon")
            self.assertEqual(plan["roles"]["goldfish"]["model"], "gemini-helium-high")
            self.assertEqual(
                plan["roles"]["goldfish"]["invoke_subagent_model"], "Gemini Helium (High)"
            )
            self.assertTrue(plan["roles"]["goldfish"]["cross_family_from_planner"])
            self.assertEqual(plan["roles"]["goldfish"]["catalyst_model"], "gemini-4-neon-high")
            self.assertEqual(
                plan["roles"]["goldfish"]["catalyst_invoke_subagent_model"], "Gemini Neon (High)"
            )
            self.assertEqual(
                plan["roles"]["coordinator"]["invoke_subagent_model"], "Gemini Neon (High)"
            )
            self.assertEqual(
                plan["roles"]["evaluator"]["invoke_subagent_model"], "Gemini Carbon (High)"
            )

            self.assertTrue(plan["egm"]["detected"])
            self.assertIn("egm-comprehension", plan["egm"]["available_personas"])
            self.assertIn("egm-inventive-catalyst", plan["egm"]["available_personas"])
            self.assertIn("feature-spec-standard", plan["egm"]["available_standards"])
            self.assertEqual(plan["egm"]["recommended_subagent_model"], "Gemini Helium (High)")
            self.assertEqual(
                plan["egm"]["recommended_catalyst_subagent_model"], "Gemini Neon (High)"
            )

            decision_md = (run_dir / "MODEL_DECISION.md").read_text(encoding="utf-8")
            self.assertIn("## Headless EGM Goldfish Integration", decision_md)
            self.assertIn("Gemini Helium (High)", decision_md)

            # --no-egm disables detection cleanly
            code, out2, err2 = self.run_cli(
                [
                    "resolve-models",
                    "--models-json",
                    json.dumps(sample_live_models()),
                    "--no-egm",
                ]
            )
            self.assertEqual(code, 0, msg=err2)
            plan2 = json.loads(out2)
            self.assertFalse(plan2["egm"]["detected"])
            self.assertEqual(plan2["egm"]["available_personas"], [])

            # Unknown model string maps invoke_subagent_model to 'inherit'
            self.assertEqual(
                harness_ctl.invoke_subagent_model_for("custom-model-99"), "inherit"
            )

    def test_record_goldfish_gates_across_all_three_stages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "gf"
            code, _, err = self.run_cli(["init", str(run_dir), "--title", "Goldfish Gates Run"])
            self.assertEqual(code, 0, msg=err)
            self.assertTrue((run_dir / "goldfish").is_dir())

            # BLOCKED: reviewer not_run
            p_not_run = {
                "reviewers": [
                    {"persona": "egm-comprehension", "status": "completed", "model": "Gemini Helium (High)"},
                    {"persona": "egm-design", "status": "not_run", "model": "Gemini Helium (High)"},
                ],
                "paraphrase_verified": True,
                "findings": [],
            }
            code, out, _ = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pre_lock",
                    "--findings-json",
                    json.dumps(p_not_run),
                ]
            )
            self.assertEqual(code, 1)
            rec = json.loads(out)
            self.assertEqual(rec["status"], "BLOCKED")
            self.assertIn("failed_or_missing_reviewers", rec["blocking_reasons"])

            # BLOCKED: paraphrase_verified False on pre_lock
            p_para = {
                "reviewers": [{"persona": "egm-comprehension", "status": "completed"}],
                "paraphrase_verified": False,
                "findings": [],
            }
            code, out, _ = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pre_lock",
                    "--findings-json",
                    json.dumps(p_para),
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("paraphrase_failed", json.loads(out)["blocking_reasons"])

            # BLOCKED: open major finding AND missing rationale on fixed blocker
            p_open = {
                "reviewers": [{"persona": "egm-design", "status": "completed"}],
                "paraphrase_verified": True,
                "findings": [
                    {
                        "id": "GF-01",
                        "persona": "egm-design",
                        "severity": "major",
                        "target": "spec.md:10",
                        "summary": "Unbounded queue growth",
                        "resolution": "open",
                        "rationale": "",
                    },
                    {
                        "id": "GF-02",
                        "persona": "egm-design",
                        "severity": "blocker",
                        "target": "spec.md:20",
                        "summary": "Missing auth check",
                        "resolution": "fixed",
                        "rationale": "   ",
                    },
                ],
            }
            code, out, _ = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pre_lock",
                    "--findings-json",
                    json.dumps(p_open),
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("unresolved_blocking_findings", json.loads(out)["blocking_reasons"])

            # CLEAN: blocker/major resolved with rationale, open nit does NOT block
            p_clean = {
                "reviewers": [
                    {"persona": "egm-comprehension", "status": "completed", "model": "Gemini Helium (High)"},
                    {"persona": "egm-design", "status": "completed", "model": "Gemini Helium (High)"},
                ],
                "paraphrase_verified": True,
                "findings": [
                    {
                        "id": "GF-01",
                        "persona": "egm-design",
                        "severity": "major",
                        "target": "spec.md:10",
                        "summary": "Unbounded queue",
                        "resolution": "fixed",
                        "rationale": "Added bounded cap of 1000 items.",
                    },
                    {
                        "id": "GF-02",
                        "persona": "egm-design",
                        "severity": "blocker",
                        "target": "spec.md:20",
                        "summary": "Legacy fallback questioned",
                        "resolution": "contested",
                        "rationale": "Required for backward compatibility with v0 clients.",
                    },
                    {
                        "id": "GF-03",
                        "persona": "egm-comprehension",
                        "severity": "nit",
                        "target": "spec.md:30",
                        "summary": "Slightly wordy intro",
                        "resolution": "open",
                        "rationale": "",
                    },
                ],
                "summary": "Spec verified clean after fixing GF-01 and contesting GF-02.",
            }
            code, out, err = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pre_lock",
                    "--findings-json",
                    json.dumps(p_clean),
                ]
            )
            self.assertEqual(code, 0, msg=err)
            self.assertEqual(json.loads(out)["status"], "CLEAN")
            self.assertTrue((run_dir / "goldfish" / "round-01-pre_lock.json").is_file())
            self.assertTrue((run_dir / "goldfish" / "round-01-pre_lock.md").is_file())

            # BLOCKED: pivot_triz with empty triz_contradictions
            p_empty_triz = {
                "reviewers": [{"persona": "egm-inventive-catalyst", "status": "completed"}],
                "triz_contradictions": [],
            }
            code, out, _ = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pivot_triz",
                    "--findings-json",
                    json.dumps(p_empty_triz),
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("missing_triz_analysis", json.loads(out)["blocking_reasons"])

            # Malformed NaN / non-UTF-8 -> exit 2 without traceback
            code, _, err = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "drift_audit",
                    "--findings-json",
                    '{"reviewers":[{"persona":"egm-codebase-details","status":"completed"}],"x":NaN}',
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("non-finite", err.lower())

            bin_findings = Path(tmp) / "bin_findings.json"
            bin_findings.write_bytes(b"\xff\xfe\x80\x81")
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPT_PATH),
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "drift_audit",
                    "--findings-file",
                    str(bin_findings),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertNotIn("Traceback", proc.stderr)

    def test_require_goldfish_lock_gate_pivot_hint_handoff_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            egm_dir = self._create_fake_egm_plugin(Path(tmp))
            run_dir = Path(tmp) / "full_gf"
            code, _, err = self.run_cli(
                [
                    "resolve-models",
                    "--models-json",
                    json.dumps(sample_live_models()),
                    "--egm-dir",
                    str(egm_dir),
                    "--run-dir",
                    str(run_dir),
                ]
            )
            self.assertEqual(code, 0, msg=err)

            code, _, err = self.run_cli(
                [
                    "init",
                    str(run_dir),
                    "--title",
                    "Require Goldfish Run",
                    "--require-goldfish",
                    "--models-file",
                    str(run_dir / "model_plan.json"),
                ]
            )
            self.assertEqual(code, 0, msg=err)

            cpath = run_dir / "contracts" / "round-01.md"
            cpath.write_text(valid_contract_md(ac_count=3), encoding="utf-8")

            # lock-contract blocked until pre_lock is CLEAN
            code, out, _ = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["reason"], "missing_or_blocked_goldfish_pre_lock")

            # Record CLEAN pre_lock
            pre_lock = {
                "reviewers": [{"persona": "egm-comprehension", "status": "completed"}],
                "paraphrase_verified": True,
                "findings": [],
            }
            code, _, err = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pre_lock",
                    "--findings-json",
                    json.dumps(pre_lock),
                ]
            )
            self.assertEqual(code, 0, msg=err)

            # Now lock-contract succeeds
            code, out, err = self.run_cli(
                ["lock-contract", str(run_dir), "--round", "1", "--require-goldfish"]
            )
            self.assertEqual(code, 0, msg=err)
            locked = json.loads(out)
            ac_ids = locked["ac_ids"]

            # Trigger PIVOT evaluate -> must attach egm_pivot_hint
            piv_scores = passing_fullstack_scores(ac_ids)
            piv_scores["scores"] = {
                "product_depth": 4.5,
                "functionality": 4.5,
                "visual_design": 4.5,
                "code_quality": 4.5,
            }
            code, out, err = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "evaluator",
                    "--scores-json",
                    json.dumps(piv_scores),
                ]
            )
            self.assertEqual(code, 0, msg=err)
            ev = json.loads(out)
            self.assertEqual(ev["strategic_action"], "PIVOT")
            self.assertIsNotNone(ev["egm_pivot_hint"])
            self.assertIn("egm-inventive-catalyst", ev["egm_pivot_hint"])
            self.assertIn("Gemini Neon (High)", ev["egm_pivot_hint"])

            # Record drift_audit & pivot_triz
            drift_doc = {
                "reviewers": [{"persona": "egm-codebase-details", "status": "completed"}],
                "drift_items": ["RecordButton toggles state without MediaRecorder hook"],
            }
            code, _, err = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "drift_audit",
                    "--findings-json",
                    json.dumps(drift_doc),
                ]
            )
            self.assertEqual(code, 0, msg=err)

            triz_doc = {
                "reviewers": [{"persona": "egm-inventive-catalyst", "status": "completed"}],
                "triz_contradictions": [
                    {
                        "contradiction": "Low latency UI vs synchronous DSP processing",
                        "pattern": "Extraction",
                        "resolution": "Move synthesis into AudioWorklet thread",
                        "secondary_tradeoffs": "MessagePort buffer serialization overhead",
                    }
                ],
            }
            code, _, err = self.run_cli(
                [
                    "record-goldfish",
                    str(run_dir),
                    "--round",
                    "1",
                    "--stage",
                    "pivot_triz",
                    "--findings-json",
                    json.dumps(triz_doc),
                ]
            )
            self.assertEqual(code, 0, msg=err)

            # Handoff embeds TRIZ & drift sections
            code, out, err = self.run_cli(
                [
                    "handoff",
                    str(run_dir),
                    "--round",
                    "1",
                    "--worker",
                    "generator",
                    "--reason",
                    "context_anxiety",
                    "--completed",
                    "Scaffolded transport UI",
                    "--next-steps",
                    "Rebuild engine using AudioWorklet",
                ]
            )
            self.assertEqual(code, 0, msg=err)
            handoff_md = (run_dir / "handoffs" / "round-01.md").read_text(encoding="utf-8")
            self.assertIn("## Goldfish & TRIZ Pivot Guidance", handoff_md)
            self.assertIn("AudioWorklet thread", handoff_md)
            self.assertIn("MediaRecorder hook", handoff_md)

            # Summary includes goldfish_audits
            code, out, err = self.run_cli(["summary", str(run_dir), "--json"])
            self.assertEqual(code, 0, msg=err)
            summary_doc = json.loads(out)
            self.assertTrue(summary_doc["require_goldfish"])
            self.assertIn("round-01", summary_doc["goldfish_audits"])
            self.assertEqual(
                set(summary_doc["goldfish_audits"]["round-01"].keys()),
                {"pre_lock", "drift_audit", "pivot_triz"},
            )

            code, md_out, err = self.run_cli(["summary", str(run_dir)])
            self.assertEqual(code, 0, msg=err)
            self.assertIn("## Goldfish Audits", md_out)


    def test_audit_hardening_quota_note_force_relock_dups_and_reserved_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. quota_note covering AI credits allows 0% Gemini model without --ai-credits
            qnote_models = sample_live_models(include_non_gemini=False)
            for m in qnote_models["quotas"]:
                qnote_models["quotas"][m] = {
                    "quota_remaining": "0%",
                    "quota_note": "Covered by AI credits",
                }
            code, out, err = self.run_cli(
                ["resolve-models", "--models-json", json.dumps(qnote_models)]
            )
            self.assertEqual(code, 0, msg=err)
            qplan = json.loads(out)
            self.assertTrue(qplan["ai_credits_override"])
            self.assertTrue(qplan["billing_notes"]["quota_note_credits_detected"])
            self.assertTrue(qplan["roles"]["generator"]["credits_covered"])
            self.assertEqual(qplan["roles"]["generator"]["model"], "gemini-4-neon-high")
            self.assertEqual(qplan["resolved_mode"], "continuous")

            # 2. init refuses accidental overwrite unless --force is passed
            run_dir = Path(tmp) / "reinit"
            ac_ids, orig_sha = self.init_and_lock(run_dir, profile="fullstack", ac_count=3)
            code, _, err = self.run_cli(["init", str(run_dir), "--title", "Overwrite Attempt"])
            self.assertEqual(code, 1)
            self.assertIn("--force", err)

            # 3. lock-contract is idempotent on identical bytes, rejects modified bytes without --re-lock
            code, out, err = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 0, msg=err)
            self.assertEqual(json.loads(out)["status"], "ALREADY_LOCKED")
            self.assertEqual(json.loads(out)["sha256"], orig_sha)

            cpath = run_dir / "contracts" / "round-01.md"
            cpath.write_text(valid_contract_md(ac_count=4), encoding="utf-8")
            code, out, _ = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["reason"], "contract_already_locked_use_next_round")

            code, out, err = self.run_cli(
                ["lock-contract", str(run_dir), "--round", "1", "--re-lock"]
            )
            self.assertEqual(code, 0, msg=err)
            self.assertEqual(json.loads(out)["status"], "LOCKED")
            self.assertNotEqual(json.loads(out)["sha256"], orig_sha)
            new_acs = json.loads(out)["ac_ids"]

            # Reinitializing with --force succeeds
            code, _, err = self.run_cli(
                ["init", str(run_dir), "--title", "Forced Reinit", "--force"]
            )
            self.assertEqual(code, 0, msg=err)
            cpath.write_text(valid_contract_md(ac_count=4), encoding="utf-8")
            code, _, err = self.run_cli(["lock-contract", str(run_dir), "--round", "1"])
            self.assertEqual(code, 0, msg=err)

            # 4. evaluate rejects duplicate criteria_results IDs with exit 2
            dup_scores = passing_fullstack_scores(new_acs)
            dup_scores["criteria_results"].append(
                {"id": new_acs[0], "passed": True, "evidence": "duplicate entry"}
            )
            code, _, err = self.run_cli(
                [
                    "evaluate",
                    str(run_dir),
                    "--round",
                    "1",
                    "--evaluator",
                    "eval",
                    "--scores-json",
                    json.dumps(dup_scores),
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("duplicate", err.lower())

            # 5. sync-plan rejects coordinator-* reserved worker names
            code, _, err = self.run_cli(
                [
                    "sync-plan",
                    str(run_dir),
                    "--plan-json",
                    str(Path(tmp) / "bad_plan.json"),
                    "--goal-title",
                    "Reject Reserved Worker Name",
                    "--goal-line",
                    "Verify coordinator prefix is blocked",
                    "--roster-json",
                    json.dumps({"coordinator-1": "Should be rejected"}),
                ]
            )
            self.assertEqual(code, 1)
            self.assertIn("reserved", err.lower())


if __name__ == "__main__":
    unittest.main()
