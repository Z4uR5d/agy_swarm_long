#!/usr/bin/env python3
"""Deterministic CLI controller for the swarm-harness Antigravity plugin.

Implements the 9-subcommand GAN-inspired long-running swarm harness workflow:
  - resolve-models
  - init
  - lock-contract
  - check-contract
  - evaluate
  - handoff
  - sync-plan
  - summary
  - record-goldfish

Pure Python 3.9+ standard library only. Enforces UTF-8 I/O, atomic file writes
via temp file + os.replace(), and deterministic exit codes (0, 1, 2).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "1.1.0"

EXIT_OK = 0
EXIT_POLICY = 1
EXIT_USAGE = 2

FRONTIER_FAMILIES = {"neon", "carbon", "helium"}
ALLOWED_PROFILES = ("fullstack", "frontend")
ALLOWED_MODES = ("continuous", "sprint")
ALLOWED_RESOLVE_MODES = ("auto", "continuous", "sprint")
ALLOWED_HANDOFF_REASONS = ("context_anxiety", "stall", "quota", "sprint_boundary")
ALLOWED_BUG_SEVERITIES = {"critical", "major", "minor"}
ALLOWED_VERIFICATION_MODES = {"live", "static"}
ALLOWED_GOLDFISH_STAGES = ("pre_lock", "drift_audit", "pivot_triz")
ALLOWED_GOLDFISH_REVIEWER_STATUSES = {"completed", "not_run"}
ALLOWED_GOLDFISH_SEVERITIES = {"blocker", "major", "nit"}
ALLOWED_GOLDFISH_RESOLUTIONS = {"fixed", "contested", "accepted_nit", "open"}

SAFE_HTML_TAGS = {"br", "hr", "details", "summary", "sub", "sup", "kbd"}
PLACEHOLDER_ANGLE_RE = re.compile(r"<([A-Za-z][A-Za-z0-9_-]*)>")
PLACEHOLDER_MARKER_RE = re.compile(r"\b(?:TBD|TODO|FIXME)\s*:")
PLACEHOLDER_MUSTACHE_RE = re.compile(r"\{\{[^}]+\}\}")
AC_LINE_RE = re.compile(
    r"(?m)^\s*(?:[-*+]\s+|\d+\.\s+|#{1,6}\s+|\|\s*)?(?:\*\*|`)*\b(AC-\d+)\b"
)
WORKER_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")

ROLE_LADDERS: Dict[str, List[str]] = {
    "coordinator": [
        "gemini-4-neon-high",
        "gemini-4-neon-medium",
        "gemini-4-carbon-medium",
        "gemini-helium-high",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-medium",
        "gemini-4-neon-low",
        "gemini-4-hydrogen-low",
    ],
    "planner": [
        "gemini-4-carbon-high",
        "gemini-4-neon-xhigh",
        "gemini-4-neon-high",
        "gemini-helium-xhigh",
        "gemini-4-hydrogen-xhigh",
        "gemini-4-carbon-medium",
        "gemini-helium-high",
        "gemini-4-hydrogen-high",
    ],
    "generator": [
        "gemini-4-neon-high",
        "gemini-4-neon-xhigh",
        "gemini-4-carbon-high",
        "gemini-helium-xhigh",
        "gemini-helium-high",
        "gemini-4-neon-medium",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-xhigh",
        "gemini-4-hydrogen-medium",
    ],
    "generator_shard": [
        "gemini-helium-high",
        "gemini-helium-xhigh",
        "gemini-4-neon-medium",
        "gemini-4-neon-high",
        "gemini-4-hydrogen-high",
        "gemini-helium-medium",
        "gemini-4-hydrogen-medium",
    ],
    "evaluator": [
        "gemini-4-carbon-high",
        "gemini-4-neon-xhigh",
        "gemini-4-carbon-medium",
        "gemini-helium-xhigh",
        "gemini-4-neon-high",
        "gemini-helium-high",
        "gemini-4-hydrogen-xhigh",
        "gemini-4-hydrogen-high",
    ],
    "monitor": [
        "gemini-helium-low",
        "gemini-4-hydrogen-low",
        "gemini-helium-medium",
        "gemini-4-hydrogen-medium",
        "gemini-4-neon-low",
        "gemini-4-carbon-low",
    ],
    "goldfish": [
        "gemini-helium-high",
        "gemini-4-neon-medium",
        "gemini-4-neon-high",
        "gemini-helium-medium",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-medium",
        "gemini-helium-low",
        "gemini-4-hydrogen-low",
    ],
}

GOLDFISH_CATALYST_LADDER: List[str] = [
    "gemini-4-neon-high",
    "gemini-4-neon-xhigh",
    "gemini-4-carbon-high",
    "gemini-helium-xhigh",
    "gemini-helium-high",
    "gemini-4-hydrogen-xhigh",
]

CANONICAL_INVOKE_SUBAGENT_NAMES: Dict[str, str] = {
    "gemini-4-neon-low": "Gemini Neon (Low)",
    "gemini-4-neon-medium": "Gemini Neon (Medium)",
    "gemini-4-neon-high": "Gemini Neon (High)",
    "gemini-4-neon-xhigh": "Gemini Neon (XHigh)",
    "gemini-4-carbon-low": "Gemini Carbon (Low)",
    "gemini-4-carbon-medium": "Gemini Carbon (Medium)",
    "gemini-4-carbon-high": "Gemini Carbon (High)",
    "gemini-helium-low": "Gemini Helium (Low)",
    "gemini-helium-medium": "Gemini Helium (Medium)",
    "gemini-helium-high": "Gemini Helium (High)",
    "gemini-helium-xhigh": "Gemini Helium (XHigh)",
    "gemini-4-hydrogen-low": "Gemini Hydrogen (Low)",
    "gemini-4-hydrogen-medium": "Gemini Hydrogen (Medium)",
    "gemini-4-hydrogen-high": "Gemini Hydrogen (High)",
    "gemini-4-hydrogen-xhigh": "Gemini Hydrogen (XHigh)",
}

EGM_HEADLESS_GUARDRAIL = (
    "Never invoke interactive /egm-draft, /egm-review, /egm-review-loop, or /egm-resolve "
    "modals inside autonomous /swarm runs; dispatch stateless egm-* personas directly via "
    "invoke_subagent using invoke_subagent_model and record results with harness_ctl.py record-goldfish."
)

PIVOT_ESCALATION_LADDER: List[str] = [
    "gemini-4-neon-xhigh",
    "gemini-4-carbon-high",
    "gemini-helium-xhigh",
    "gemini-4-hydrogen-xhigh",
]

NON_GEMINI_FALLBACK: List[str] = [
    "claude-opus-5-5-high",
    "claude-sonnet-5-5-high",
    "claude-sonnet-5-5-medium",
    "claude-sonnet-5-5-low",
]

RUBRIC_PROFILES: Dict[str, Dict[str, Any]] = {
    "frontend": {
        "aggregate_pass_min": 7.50,
        "default_max_rounds": 8,
        "axes": {
            "design_quality": {"weight": 0.35, "hard_min": 7.5},
            "originality": {"weight": 0.30, "hard_min": 7.0},
            "craft": {"weight": 0.20, "hard_min": 7.0},
            "functionality": {"weight": 0.15, "hard_min": 7.5},
        },
    },
    "fullstack": {
        "aggregate_pass_min": 7.50,
        "default_max_rounds": 5,
        "axes": {
            "product_depth": {"weight": 0.30, "hard_min": 7.5},
            "functionality": {"weight": 0.35, "hard_min": 8.0},
            "visual_design": {"weight": 0.15, "hard_min": 6.5},
            "code_quality": {"weight": 0.20, "hard_min": 7.5},
        },
    },
}


class HarnessError(Exception):
    """Structured error carrying deterministic exit code and optional JSON stdout."""

    def __init__(
        self,
        message: str,
        exit_code: int = EXIT_POLICY,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code
        self.payload = payload


def configure_utf8_streams() -> None:
    """Reconfigure stdout/stderr to UTF-8 with replacement on Windows/non-UTF-8 locales."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 Z format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def round_key(round_num: int) -> str:
    """Return canonical round key 'round-NN'."""
    return f"round-{round_num:02d}"


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via sibling temp file + os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except BaseException:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    """Atomically write pretty-printed UTF-8 JSON."""
    serialized = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    atomic_write_text(path, serialized)


def print_json(data: Any) -> None:
    """Print JSON payload to stdout."""
    sys.stdout.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _reject_non_finite_json_constant(token: str) -> Any:
    """Reject non-RFC-8259 JSON constants (NaN, Infinity, -Infinity)."""
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def load_json_source(
    file_path: Optional[str],
    json_str: Optional[str],
    label: str,
) -> Any:
    """Load JSON from either a file path or raw JSON string; raises exit 2 on error."""
    if file_path is not None:
        p = Path(file_path)
        if not p.is_file():
            raise HarnessError(f"{label} file not found: {p}", EXIT_USAGE)
        try:
            raw = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise HarnessError(f"Failed to read {label} file {p}: {exc}", EXIT_USAGE) from exc
    elif json_str is not None:
        raw = json_str
    else:
        raise HarnessError(f"Missing required {label} input", EXIT_USAGE)

    try:
        return json.loads(raw, parse_constant=_reject_non_finite_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise HarnessError(f"Malformed {label} JSON: {exc}", EXIT_USAGE) from exc


def load_manifest(run_dir: Path) -> Dict[str, Any]:
    """Load manifest.json from run_dir; raises exit 2 if missing or malformed."""
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise HarnessError(f"manifest.json not found in {run_dir}", EXIT_USAGE)
    try:
        data = json.loads(
            manifest_path.read_text(encoding="utf-8"),
            parse_constant=_reject_non_finite_json_constant,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise HarnessError(f"Failed to load manifest.json: {exc}", EXIT_USAGE) from exc
    if not isinstance(data, dict):
        raise HarnessError("manifest.json root must be a JSON object", EXIT_USAGE)
    return data


def save_manifest(run_dir: Path, manifest: Dict[str, Any]) -> None:
    """Atomically save manifest.json and refresh STATE.md."""
    manifest["updated_at"] = utc_now()
    atomic_write_json(run_dir / "manifest.json", manifest)
    atomic_write_text(run_dir / "STATE.md", render_state_md(run_dir, manifest))


def sha256_file(path: Path) -> str:
    """Return hex SHA-256 digest of exact file bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_family(model_id: str) -> str:
    """Extract canonical Gemini/provider model family."""
    lower = model_id.lower()
    for family in ("carbon", "neon", "helium", "hydrogen"):
        if family in lower:
            return family
    return lower.split("-", 1)[0]


def extract_effort_tier(model_id: str) -> str:
    """Extract effort suffix (xhigh, high, medium, low, or unknown)."""
    lower = model_id.lower()
    for suffix in ("xhigh", "high", "medium", "low"):
        if lower.endswith(f"-{suffix}"):
            return suffix
    return "unknown"


def _quota_note_covers_credits(note: Any) -> bool:
    """Return True if a quota_note string indicates AI credits or PAYG coverage."""
    if not isinstance(note, str):
        return False
    lower = note.lower()
    return "credit" in lower or "pay" in lower


def parse_quota_remaining(
    quota_entry: Any,
    model_id: str,
    top_level_quota_note: Any = None,
) -> Tuple[float, Optional[str], bool]:
    """Parse quota_remaining percentage, quota_resets, and credits_covered flag."""
    if quota_entry is None:
        return 100.0, None, _quota_note_covers_credits(top_level_quota_note)
    if not isinstance(quota_entry, dict):
        raise HarnessError(
            f"Invalid quota entry for '{model_id}': expected object", EXIT_USAGE
        )
    raw_val = quota_entry.get("quota_remaining")
    resets = quota_entry.get("quota_resets")
    if resets is not None and not isinstance(resets, str):
        resets = str(resets)
    credits_covered = _quota_note_covers_credits(
        quota_entry.get("quota_note")
    ) or _quota_note_covers_credits(top_level_quota_note)

    if raw_val is None:
        return 100.0, resets, credits_covered
    if isinstance(raw_val, bool):
        raise HarnessError(
            f"Invalid quota_remaining for '{model_id}': boolean not allowed", EXIT_USAGE
        )
    if isinstance(raw_val, (int, float)):
        fval = float(raw_val)
        if not math.isfinite(fval):
            raise HarnessError(
                f"Invalid non-finite quota_remaining '{raw_val}' for '{model_id}'", EXIT_USAGE
            )
        return fval, resets, credits_covered
    if isinstance(raw_val, str):
        cleaned = raw_val.strip().rstrip("%").strip()
        if not cleaned:
            return 100.0, resets, credits_covered
        try:
            fval = float(cleaned)
        except ValueError as exc:
            raise HarnessError(
                f"Invalid quota_remaining '{raw_val}' for '{model_id}'", EXIT_USAGE
            ) from exc
        if not math.isfinite(fval):
            raise HarnessError(
                f"Invalid non-finite quota_remaining '{raw_val}' for '{model_id}'", EXIT_USAGE
            )
        return fval, resets, credits_covered
    raise HarnessError(
        f"Invalid quota_remaining type for '{model_id}'", EXIT_USAGE
    )


def quota_tier_for(quota_remaining: float) -> str:
    """Classify numeric quota percentage into healthy / low_quota / exhausted."""
    if quota_remaining <= 0.0:
        return "exhausted"
    if quota_remaining < 20.0:
        return "low_quota"
    return "healthy"


def _promote_medium_within_family(candidates: List[str]) -> List[str]:
    """Promote medium over high/xhigh within the same family when conserving low quota."""
    if not candidates:
        return []
    family_order: List[str] = []
    by_family: Dict[str, List[str]] = {}
    for model_id in candidates:
        fam = extract_family(model_id)
        if fam not in by_family:
            family_order.append(fam)
            by_family[fam] = []
        by_family[fam].append(model_id)

    reordered: List[str] = []
    for fam in family_order:
        fam_models = by_family[fam]
        mediums = [m for m in fam_models if extract_effort_tier(m) == "medium"]
        highs = [m for m in fam_models if extract_effort_tier(m) in {"high", "xhigh"}]
        others = [
            m for m in fam_models if extract_effort_tier(m) not in {"medium", "high", "xhigh"}
        ]
        reordered.extend(mediums + highs + others)
    return reordered


def invoke_subagent_model_for(model_id: str) -> str:
    """Map canonical model ID to invoke_subagent Model enum display name (fallback: 'inherit')."""
    return CANONICAL_INVOKE_SUBAGENT_NAMES.get(model_id, "inherit")


def _extract_frontmatter_name(md_path: Path) -> Optional[str]:
    """Extract single-line frontmatter 'name' from a Markdown agent persona file."""
    try:
        text = md_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    match = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if not match:
        return None
    for raw_line in match.group(1).splitlines():
        line = raw_line.strip()
        if line.startswith("name:"):
            val = line.split(":", 1)[1].strip().strip("'\"")
            if val:
                return val
    return None


def detect_egm_installation(
    egm_dir_override: Optional[str] = None,
    disable_egm: bool = False,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """Probe for the optional Elephant-Goldfish Model (egm) plugin bundle.

    Returns (egm_metadata_dict, optional_warning).
    """
    base: Dict[str, Any] = {
        "detected": False,
        "plugin_dir": None,
        "available_personas": [],
        "available_standards": [],
        "recommended_subagent_model": "inherit",
        "recommended_catalyst_subagent_model": "inherit",
        "headless_guardrail": EGM_HEADLESS_GUARDRAIL,
    }
    if disable_egm:
        return base, None

    if egm_dir_override:
        candidates = [Path(egm_dir_override).expanduser()]
    else:
        resolved_parents = Path(__file__).resolve().parents
        candidates = []
        if len(resolved_parents) > 4:
            candidates.append(resolved_parents[4] / "egm")
        home_plugin = Path.home() / ".gemini" / "config" / "plugins" / "egm"
        if home_plugin not in candidates:
            candidates.append(home_plugin)

    for cand in candidates:
        plugin_json = cand / "plugin.json"
        agents_dir = cand / "agents"
        if not plugin_json.is_file() or not agents_dir.is_dir():
            continue
        md_files = sorted(agents_dir.glob("*.md"))
        if not md_files:
            continue
        personas: List[str] = []
        for md in md_files:
            pname = _extract_frontmatter_name(md)
            if pname:
                personas.append(pname)
        personas = sorted(set(personas))

        standards_dir = cand / "resources" / "document_standards"
        standards: List[str] = []
        if standards_dir.is_dir():
            standards = sorted(p.stem for p in standards_dir.glob("*.md"))

        base["detected"] = True
        base["plugin_dir"] = str(cand.resolve())
        base["available_personas"] = personas
        base["available_standards"] = standards
        return base, None

    if egm_dir_override:
        base["plugin_dir"] = str(Path(egm_dir_override).expanduser())
        return (
            base,
            f"Requested --egm-dir '{egm_dir_override}' does not contain a valid egm plugin "
            "(requires plugin.json and agents/*.md).",
        )
    return base, None


def _ordered_role_pool(
    role: str,
    usable_gemini: List[str],
    usable_non_gemini: List[str],
    model_meta: Dict[str, Dict[str, Any]],
    *,
    ai_credits: bool,
    allow_non_gemini: bool,
    diverse_against_family: Optional[str] = None,
) -> Tuple[List[str], bool]:
    """Build ordered usable candidate list for a role.

    Returns (ordered_candidates, used_low_quota_conservation_fallback).
    """
    usable_gemini_set = set(usable_gemini)
    usable_non_gemini_set = set(usable_non_gemini)

    base_ladder = ROLE_LADDERS[role]
    gemini_ordered: List[str] = [m for m in base_ladder if m in usable_gemini_set]
    for m in usable_gemini:
        if m not in gemini_ordered:
            gemini_ordered.append(m)

    non_gemini_ordered: List[str] = []
    if allow_non_gemini:
        fallback_list = (
            list(reversed(NON_GEMINI_FALLBACK)) if role == "monitor" else list(NON_GEMINI_FALLBACK)
        )
        non_gemini_ordered = [m for m in fallback_list if m in usable_non_gemini_set]
        for m in usable_non_gemini:
            if m not in non_gemini_ordered:
                non_gemini_ordered.append(m)

    def rank_pool(pool: List[str]) -> Tuple[List[str], bool]:
        if not pool:
            return [], False
        low_quota_only = False
        if ai_credits:
            if diverse_against_family is not None:
                cross = [m for m in pool if model_meta[m]["family"] != diverse_against_family]
                same = [m for m in pool if model_meta[m]["family"] == diverse_against_family]
                return cross + same, False
            return list(pool), False

        healthy = [m for m in pool if model_meta[m]["quota_tier"] == "healthy"]
        low_q = [m for m in pool if model_meta[m]["quota_tier"] == "low_quota"]

        if diverse_against_family is not None:
            healthy = (
                [m for m in healthy if model_meta[m]["family"] != diverse_against_family]
                + [m for m in healthy if model_meta[m]["family"] == diverse_against_family]
            )
            low_q = (
                [m for m in low_q if model_meta[m]["family"] != diverse_against_family]
                + [m for m in low_q if model_meta[m]["family"] == diverse_against_family]
            )
            if not healthy and low_q:
                low_quota_only = True
            return healthy + low_q, low_quota_only

        if not healthy and low_q:
            low_quota_only = True
            if role in {"coordinator", "generator"}:
                low_q = _promote_medium_within_family(low_q)
        return healthy + low_q, low_quota_only

    ranked_gemini, gemini_low_only = rank_pool(gemini_ordered)
    if ranked_gemini:
        return ranked_gemini, gemini_low_only

    if allow_non_gemini:
        ranked_non_gemini, non_gemini_low_only = rank_pool(non_gemini_ordered)
        return ranked_non_gemini, non_gemini_low_only

    return [], False


def resolve_models_data(
    payload: Any,
    *,
    requested_mode: str = "auto",
    parallel_shards: int = 1,
    ai_credits_flag: bool = False,
    allow_non_gemini: bool = False,
    egm_dir: Optional[str] = None,
    no_egm: bool = False,
) -> Dict[str, Any]:
    """Compute deterministic model_plan dictionary from raw swarm models JSON."""
    if not isinstance(payload, dict):
        raise HarnessError("Models input must be a JSON object", EXIT_USAGE)
    if requested_mode not in ALLOWED_RESOLVE_MODES:
        raise HarnessError(f"Unsupported mode: {requested_mode}", EXIT_USAGE)
    if parallel_shards < 1:
        raise HarnessError("--parallel-shards must be >= 1", EXIT_USAGE)

    raw_models = payload.get("models")
    if not isinstance(raw_models, list) or not all(isinstance(m, str) for m in raw_models):
        raise HarnessError("Models payload must contain a 'models' list of strings", EXIT_USAGE)

    display_names = payload.get("display_names")
    if display_names is None:
        display_names = {}
    elif not isinstance(display_names, dict):
        raise HarnessError("'display_names' must be a JSON object if provided", EXIT_USAGE)

    quotas = payload.get("quotas")
    if quotas is None:
        quotas = {}
    elif not isinstance(quotas, dict):
        raise HarnessError("'quotas' must be a JSON object if provided", EXIT_USAGE)

    top_level_quota_note = payload.get("quota_note")
    ai_credits = bool(
        ai_credits_flag
        or payload.get("ai_credits") is True
        or payload.get("ai_credits_available") is True
    )
    any_quota_note_credits = False

    seen: set[str] = set()
    unique_models: List[str] = []
    for model_id in raw_models:
        if model_id not in seen:
            seen.add(model_id)
            unique_models.append(model_id)

    excluded_models: List[Dict[str, Any]] = []
    model_meta: Dict[str, Dict[str, Any]] = {}
    usable_gemini: List[str] = []
    usable_non_gemini: List[str] = []

    for model_id in unique_models:
        if model_id.startswith("gemini-pro-orchestrator"):
            excluded_models.append(
                {"model": model_id, "reason": "composite_orchestrator_meta_model"}
            )
            continue

        is_gemini = model_id.startswith("gemini-")
        if not is_gemini and not allow_non_gemini:
            excluded_models.append({"model": model_id, "reason": "non_gemini_excluded"})
            continue

        quota_val, quota_resets, credits_covered = parse_quota_remaining(
            quotas.get(model_id), model_id, top_level_quota_note=top_level_quota_note
        )
        if credits_covered:
            any_quota_note_credits = True
        tier = quota_tier_for(quota_val)

        if tier == "exhausted" and not (ai_credits or credits_covered):
            excluded_models.append(
                {
                    "model": model_id,
                    "reason": "quota_exhausted",
                    "quota_remaining": quota_val,
                }
            )
            continue

        effective_tier = "healthy" if (tier == "exhausted" and credits_covered) else tier
        model_meta[model_id] = {
            "model": model_id,
            "display_name": str(display_names.get(model_id, model_id)),
            "family": extract_family(model_id),
            "quota_remaining": quota_val,
            "quota_tier": effective_tier,
            "credits_covered": credits_covered,
            "quota_resets": quota_resets,
            "is_gemini": is_gemini,
        }
        if is_gemini:
            usable_gemini.append(model_id)
        else:
            usable_non_gemini.append(model_id)

    warnings: List[str] = []
    roles: Dict[str, Dict[str, Any]] = {}

    def build_role_entry(
        role_name: str, ordered: List[str], low_quota_only: bool
    ) -> Dict[str, Any]:
        if not ordered:
            raise HarnessError(
                f"No usable models available for role '{role_name}'", EXIT_POLICY
            )
        selected = ordered[0]
        meta = model_meta[selected]
        if low_quota_only:
            warnings.append(
                f"Role '{role_name}' has only low-quota candidates (<20%); "
                f"selected '{selected}' ({meta['quota_remaining']:.0f}% remaining)."
            )
        if not meta["is_gemini"]:
            warnings.append(
                f"Role '{role_name}' fell back to non-Gemini model '{selected}' "
                f"because no Gemini candidate was usable."
            )
        return {
            "model": selected,
            "display_name": meta["display_name"],
            "invoke_subagent_model": invoke_subagent_model_for(selected),
            "family": meta["family"],
            "quota_remaining": meta["quota_remaining"],
            "quota_tier": meta["quota_tier"],
            "credits_covered": meta["credits_covered"],
            "quota_resets": meta["quota_resets"],
            "fallback_ladder": ordered[1:],
        }

    # Resolve primary roles first so evaluator can enforce cross-family GAN diversity vs generator.
    for role_name in ("coordinator", "planner", "generator", "generator_shard"):
        ordered, low_only = _ordered_role_pool(
            role_name,
            usable_gemini,
            usable_non_gemini,
            model_meta,
            ai_credits=ai_credits,
            allow_non_gemini=allow_non_gemini,
        )
        roles[role_name] = build_role_entry(role_name, ordered, low_only)

    # Determine generator pivot_escalation_model
    usable_all = set(usable_gemini) | (set(usable_non_gemini) if allow_non_gemini else set())
    pivot_candidates = [m for m in PIVOT_ESCALATION_LADDER if m in usable_all]
    if not ai_credits:
        pivot_healthy = [m for m in pivot_candidates if model_meta[m]["quota_tier"] == "healthy"]
        pivot_low = [m for m in pivot_candidates if model_meta[m]["quota_tier"] == "low_quota"]
        pivot_candidates = pivot_healthy + pivot_low
    roles["generator"]["pivot_escalation_model"] = (
        pivot_candidates[0] if pivot_candidates else roles["generator"]["model"]
    )

    # Resolve evaluator with cross-family GAN diversity against generator
    gen_family = roles["generator"]["family"]
    eval_ordered, eval_low_only = _ordered_role_pool(
        "evaluator",
        usable_gemini,
        usable_non_gemini,
        model_meta,
        ai_credits=ai_credits,
        allow_non_gemini=allow_non_gemini,
        diverse_against_family=gen_family,
    )
    eval_entry = build_role_entry("evaluator", eval_ordered, eval_low_only)
    gan_diverse = eval_entry["family"] != gen_family
    eval_entry["fresh_instance_required"] = True
    eval_entry["never_fork"] = True
    eval_entry["cross_family_from_generator"] = gan_diverse
    roles["evaluator"] = eval_entry

    if not gan_diverse:
        warnings.append(
            f"Cross-family GAN diversity could not be enforced: both generator and evaluator "
            f"resolved to family '{gen_family}'."
        )

    # Resolve goldfish (cross-family from planner Elephant) for headless egm audits
    planner_family = roles["planner"]["family"]
    gf_ordered, gf_low_only = _ordered_role_pool(
        "goldfish",
        usable_gemini,
        usable_non_gemini,
        model_meta,
        ai_credits=ai_credits,
        allow_non_gemini=allow_non_gemini,
        diverse_against_family=planner_family,
    )
    gf_entry = build_role_entry("goldfish", gf_ordered, gf_low_only)
    catalyst_candidates = [m for m in GOLDFISH_CATALYST_LADDER if m in usable_all]
    if not ai_credits:
        cat_healthy = [m for m in catalyst_candidates if model_meta[m]["quota_tier"] == "healthy"]
        cat_low = [m for m in catalyst_candidates if model_meta[m]["quota_tier"] == "low_quota"]
        catalyst_candidates = cat_healthy + cat_low
    catalyst_model = catalyst_candidates[0] if catalyst_candidates else gf_entry["model"]
    gf_entry["catalyst_model"] = catalyst_model
    gf_entry["catalyst_invoke_subagent_model"] = invoke_subagent_model_for(catalyst_model)
    gf_entry["cross_family_from_planner"] = gf_entry["family"] != planner_family
    gf_entry["fresh_instance_required"] = True
    gf_entry["never_fork"] = True
    roles["goldfish"] = gf_entry

    # Resolve monitor
    mon_ordered, mon_low_only = _ordered_role_pool(
        "monitor",
        usable_gemini,
        usable_non_gemini,
        model_meta,
        ai_credits=ai_credits,
        allow_non_gemini=allow_non_gemini,
    )
    roles["monitor"] = build_role_entry("monitor", mon_ordered, mon_low_only)

    # Detect optional Elephant-Goldfish Model (egm) plugin
    egm_info, egm_warning = detect_egm_installation(egm_dir_override=egm_dir, disable_egm=no_egm)
    egm_info["recommended_subagent_model"] = gf_entry["invoke_subagent_model"]
    egm_info["recommended_catalyst_subagent_model"] = gf_entry["catalyst_invoke_subagent_model"]
    if egm_warning:
        warnings.append(egm_warning)

    # Resolve execution mode
    if requested_mode in ALLOWED_MODES:
        resolved_mode = requested_mode
    else:
        gen_quota = float(roles["generator"]["quota_remaining"])
        gen_credits_covered = bool(roles["generator"].get("credits_covered", False))
        if (
            parallel_shards >= 3
            or gen_family not in FRONTIER_FAMILIES
            or (gen_quota < 20.0 and not (ai_credits or gen_credits_covered))
        ):
            resolved_mode = "sprint"
        else:
            resolved_mode = "continuous"

    effective_ai_credits = bool(ai_credits or any_quota_note_credits)
    billing_notes = {
        "personal": (
            "Personal Google accounts: inspect or enable Google One AI credits in "
            "Antigravity under Settings > Models & Usage before passing --ai-credits."
        ),
        "workspace": (
            "Google Workspace accounts: administrators configure shared or PAYG AI credits "
            "via gemini.admin.google.com (Workspace quotas do not use consumer 5-hour or "
            "weekly reset windows)."
        ),
        "ai_credits_override_active": effective_ai_credits,
        "quota_note_credits_detected": any_quota_note_credits,
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": utc_now(),
        "requested_mode": requested_mode,
        "resolved_mode": resolved_mode,
        "parallel_shards": parallel_shards,
        "ai_credits_override": effective_ai_credits,
        "allow_non_gemini": allow_non_gemini,
        "gan_diverse": gan_diverse,
        "roles": roles,
        "egm": egm_info,
        "excluded_models": excluded_models,
        "billing_notes": billing_notes,
        "warnings": warnings,
    }


def render_model_decision_md(plan: Dict[str, Any]) -> str:
    """Render human-readable MODEL_DECISION.md from model_plan.json."""
    lines: List[str] = [
        "# Pre-Subagent Gemini Model Decision",
        "",
        f"- **Generated At**: `{plan['generated_at']}`",
        f"- **Requested Mode**: `{plan['requested_mode']}` -> **Resolved Mode**: `{plan['resolved_mode']}`",
        f"- **Parallel Shards**: `{plan['parallel_shards']}`",
        f"- **Cross-Family GAN Diverse**: `{str(plan['gan_diverse']).lower()}`",
        f"- **AI Credits Override**: `{str(plan['ai_credits_override']).lower()}`",
        f"- **Allow Non-Gemini Fallback**: `{str(plan['allow_non_gemini']).lower()}`",
        "",
        "## Role Assignments",
        "",
        "| Role | Selected Model | Display Name | Family | Quota | Fallbacks |",
        "| :--- | :--- | :--- | :--- | :---: | :--- |",
    ]

    for role_name in (
        "coordinator",
        "planner",
        "generator",
        "generator_shard",
        "evaluator",
        "goldfish",
        "monitor",
    ):
        if role_name not in plan["roles"]:
            continue
        entry = plan["roles"][role_name]
        fallbacks = ", ".join(f"`{m}`" for m in entry.get("fallback_ladder", [])[:4]) or "none"
        extra = ""
        if role_name == "generator" and entry.get("pivot_escalation_model"):
            extra = f" *(PIVOT: `{entry['pivot_escalation_model']}`)*"
        elif role_name == "evaluator":
            extra = " *(fresh instance, never fork)*"
        elif role_name == "goldfish" and entry.get("catalyst_model"):
            extra = f" *(TRIZ: `{entry['catalyst_model']}`, never fork)*"
        lines.append(
            f"| **{role_name}** | `{entry['model']}`{extra} | {entry['display_name']} | "
            f"`{entry['family']}` | {entry['quota_remaining']:.0f}% ({entry['quota_tier']}) | {fallbacks} |"
        )

    egm = plan.get("egm")
    if isinstance(egm, dict) and egm.get("detected"):
        personas = ", ".join(f"`{p}`" for p in egm.get("available_personas", [])) or "none"
        standards = ", ".join(f"`{s}`" for s in egm.get("available_standards", [])) or "none"
        lines.extend(
            [
                "",
                "## Headless EGM Goldfish Integration",
                "",
                f"- **Detected Plugin**: `{egm.get('plugin_dir')}`",
                f"- **Goldfish Subagent Model**: `{egm.get('recommended_subagent_model')}`",
                f"- **TRIZ Catalyst Subagent Model**: `{egm.get('recommended_catalyst_subagent_model')}`",
                f"- **Personas**: {personas}",
                f"- **Standards**: {standards}",
                f"- **Guardrail**: {egm.get('headless_guardrail', EGM_HEADLESS_GUARDRAIL)}",
            ]
        )

    if plan.get("excluded_models"):
        lines.extend(["", "## Excluded Models", ""])
        for item in plan["excluded_models"]:
            lines.append(f"- `{item['model']}` — `{item['reason']}`")

    billing = plan.get("billing_notes", {})
    if isinstance(billing, dict):
        lines.extend(
            [
                "",
                "## Billing & Quota Guardrails",
                "",
                f"- **Personal**: {billing.get('personal', '')}",
                f"- **Workspace**: {billing.get('workspace', '')}",
            ]
        )

    if plan.get("warnings"):
        lines.extend(["", "## Warnings", ""])
        for warning in plan["warnings"]:
            lines.append(f"- {warning}")

    lines.append("")
    return "\n".join(lines)


def render_state_md(run_dir: Path, manifest: Dict[str, Any]) -> str:
    """Render concise STATE.md dashboard for coordinator & fresh replacement workers."""
    lines: List[str] = [
        f"# Swarm Harness State: {manifest.get('title', 'Untitled Run')}",
        "",
        f"- **Run Directory**: `{run_dir}`",
        f"- **Profile**: `{manifest.get('profile')}`",
        f"- **Mode**: `{manifest.get('mode')}`",
        f"- **Current Round**: `{manifest.get('current_round')}` / `{manifest.get('max_rounds')}`",
        f"- **Status**: `{manifest.get('status')}`",
        f"- **Updated At**: `{manifest.get('updated_at')}`",
        "",
        "## Locked Contracts",
        "",
    ]

    contracts = manifest.get("contracts", {})
    if contracts:
        lines.append("| Round | Path | AC Count | Approved By | SHA-256 (prefix) |")
        lines.append("| :---: | :--- | :---: | :--- | :--- |")
        for key in sorted(contracts.keys()):
            c = contracts[key]
            lines.append(
                f"| `{key}` | `{c.get('path')}` | {c.get('ac_count', 0)} | "
                f"`{c.get('approved_by')}` | `{str(c.get('sha256', ''))[:16]}` |"
            )
    else:
        lines.append("_No locked contracts yet._")

    lines.extend(["", "## Evaluations", ""])
    evaluations = manifest.get("evaluations", {})
    if evaluations:
        lines.append("| Round | Evaluator | Weighted | Verdict | Action | Triggered Gates |")
        lines.append("| :---: | :--- | :---: | :---: | :---: | :--- |")
        for key in sorted(evaluations.keys()):
            ev = evaluations[key]
            gates = ", ".join(ev.get("triggered_gates", [])) or "none"
            lines.append(
                f"| `{key}` | `{ev.get('evaluator')}` | {ev.get('weighted_score', 0.0):.2f} | "
                f"**{ev.get('verdict')}** | `{ev.get('strategic_action')}` | {gates} |"
            )
    else:
        lines.append("_No evaluations recorded yet._")

    handoffs = manifest.get("handoffs", [])
    lines.extend(["", f"## Handoffs ({len(handoffs)})", ""])
    if handoffs:
        for h in handoffs[-5:]:
            lines.append(
                f"- `{round_key(int(h['round']))}` by `{h['worker']}` "
                f"(`{h['reason']}`) -> `{h['canonical_path']}`"
            )
    else:
        lines.append("_No context-reset handoffs recorded._")

    goldfish_map = manifest.get("goldfish", {})
    if isinstance(goldfish_map, dict) and goldfish_map:
        lines.extend(["", "## Goldfish Audits", ""])
        lines.append("| Round | Stage | Status | Blockers/Majors | TRIZ | Drift | Report |")
        lines.append("| :---: | :--- | :---: | :---: | :---: | :---: | :--- |")
        for rkey in sorted(goldfish_map.keys()):
            stages = goldfish_map[rkey]
            if not isinstance(stages, dict):
                continue
            for stage in sorted(stages.keys()):
                rec = stages[stage]
                lines.append(
                    f"| `{rkey}` | `{stage}` | **{rec.get('status')}** | "
                    f"{rec.get('blocking_finding_count', 0)} | "
                    f"{rec.get('triz_count', 0)} | {rec.get('drift_count', 0)} | "
                    f"`{rec.get('report_path', '')}` |"
                )

    lines.append("")
    return "\n".join(lines)


def check_contract_status(run_dir: Path, round_num: int) -> Tuple[int, Dict[str, Any]]:
    """Verify contract existence, manifest lock entry, and exact SHA-256 hash."""
    if round_num < 1:
        raise HarnessError("--round must be >= 1", EXIT_USAGE)

    rkey = round_key(round_num)
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        return EXIT_USAGE, {
            "status": "MISSING_OR_UNLOCKED",
            "round": round_num,
            "reason": "manifest_missing",
            "path": str(manifest_path),
        }

    manifest = load_manifest(run_dir)
    contracts = manifest.get("contracts", {})
    if not isinstance(contracts, dict) or rkey not in contracts:
        return EXIT_USAGE, {
            "status": "MISSING_OR_UNLOCKED",
            "round": round_num,
            "reason": "contract_not_locked",
            "expected_key": rkey,
        }

    entry = contracts[rkey]
    rel_path = entry.get("path", f"contracts/{rkey}.md")
    contract_path = run_dir / rel_path
    if not contract_path.is_file():
        return EXIT_USAGE, {
            "status": "MISSING_OR_UNLOCKED",
            "round": round_num,
            "reason": "contract_file_missing",
            "path": rel_path,
        }

    expected_sha = str(entry.get("sha256", ""))
    actual_sha = sha256_file(contract_path)
    if actual_sha != expected_sha:
        return EXIT_POLICY, {
            "status": "TAMPERED",
            "round": round_num,
            "path": rel_path,
            "expected_sha256": expected_sha,
            "actual_sha256": actual_sha,
        }

    return EXIT_OK, {
        "status": "OK",
        "round": round_num,
        "path": rel_path,
        "sha256": actual_sha,
        "ac_count": entry.get("ac_count", len(entry.get("ac_ids", []))),
        "ac_ids": entry.get("ac_ids", []),
        "approved_by": entry.get("approved_by"),
        "locked_at": entry.get("locked_at"),
    }


def find_contract_placeholders(text: str) -> List[str]:
    """Return deduplicated list of unresolved placeholder tokens found in contract text."""
    found: List[str] = []
    seen: set[str] = set()

    for match in PLACEHOLDER_ANGLE_RE.finditer(text):
        tag_name = match.group(1)
        if tag_name.lower() not in SAFE_HTML_TAGS:
            token = match.group(0)
            if token not in seen:
                seen.add(token)
                found.append(token)

    for match in PLACEHOLDER_MARKER_RE.finditer(text):
        token = match.group(0).strip()
        if token not in seen:
            seen.add(token)
            found.append(token)

    for match in PLACEHOLDER_MUSTACHE_RE.finditer(text):
        token = match.group(0)
        if token not in seen:
            seen.add(token)
            found.append(token)

    return found


def extract_ac_ids(text: str) -> List[str]:
    """Extract distinct AC-NN identifiers from criterion lines, preserving first-seen order."""
    seen: set[str] = set()
    ids: List[str] = []
    for match in AC_LINE_RE.finditer(text):
        ac_id = match.group(1)
        if ac_id not in seen:
            seen.add(ac_id)
            ids.append(ac_id)
    return ids


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------


def cmd_resolve_models(args: argparse.Namespace) -> int:
    payload = load_json_source(args.models_file, args.models_json, "models")
    plan = resolve_models_data(
        payload,
        requested_mode=args.mode,
        parallel_shards=args.parallel_shards,
        ai_credits_flag=args.ai_credits,
        allow_non_gemini=args.allow_non_gemini,
        egm_dir=args.egm_dir,
        no_egm=args.no_egm,
    )

    if args.run_dir:
        run_dir = Path(args.run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(run_dir / "model_plan.json", plan)
        atomic_write_text(run_dir / "MODEL_DECISION.md", render_model_decision_md(plan))

    print_json(plan)
    return EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    title = (args.title or "").strip()
    if not title:
        raise HarnessError("--title must be a non-empty string", EXIT_USAGE)

    profile = args.profile
    if profile not in ALLOWED_PROFILES:
        raise HarnessError(f"Unsupported profile: {profile}", EXIT_USAGE)

    default_max_rounds = RUBRIC_PROFILES[profile]["default_max_rounds"]
    max_rounds = default_max_rounds if args.max_rounds is None else args.max_rounds
    if max_rounds < 1:
        raise HarnessError("--max-rounds must be >= 1", EXIT_USAGE)

    run_dir = Path(args.run_dir)
    if (run_dir / "manifest.json").is_file() and not args.force:
        raise HarnessError(
            f"manifest.json already exists in {run_dir}; pass --force to reinitialize",
            EXIT_POLICY,
        )
    for subdir in (
        run_dir,
        run_dir / "contracts",
        run_dir / "evaluations",
        run_dir / "handoffs",
        run_dir / "goldfish",
    ):
        subdir.mkdir(parents=True, exist_ok=True)

    model_plan: Optional[Dict[str, Any]] = None
    model_plan_path: Optional[str] = None

    if args.models_file:
        src_path = Path(args.models_file)
        loaded = load_json_source(str(src_path), None, "models-file")
        if not isinstance(loaded, dict):
            raise HarnessError("--models-file must contain a JSON object", EXIT_USAGE)

        if isinstance(loaded.get("roles"), dict):
            model_plan = loaded
            target_plan = run_dir / "model_plan.json"
            if src_path.resolve() != target_plan.resolve():
                atomic_write_json(target_plan, model_plan)
            model_plan_path = "model_plan.json"
        elif isinstance(loaded.get("models"), list):
            resolve_mode = args.mode if args.mode is not None else "auto"
            model_plan = resolve_models_data(loaded, requested_mode=resolve_mode)
            atomic_write_json(run_dir / "model_plan.json", model_plan)
            decision_path = run_dir / "MODEL_DECISION.md"
            if not decision_path.exists():
                atomic_write_text(decision_path, render_model_decision_md(model_plan))
            model_plan_path = "model_plan.json"
        else:
            raise HarnessError(
                "--models-file must be either a resolved model_plan.json ('roles') "
                "or raw swarm models JSON ('models')",
                EXIT_USAGE,
            )
    elif (run_dir / "model_plan.json").is_file():
        loaded_existing = load_json_source(
            str(run_dir / "model_plan.json"), None, "existing model_plan.json"
        )
        if isinstance(loaded_existing, dict) and isinstance(loaded_existing.get("roles"), dict):
            model_plan = loaded_existing
            model_plan_path = "model_plan.json"

    if args.mode is not None:
        resolved_mode = args.mode
    elif model_plan and model_plan.get("resolved_mode") in ALLOWED_MODES:
        resolved_mode = str(model_plan["resolved_mode"])
    else:
        resolved_mode = "continuous"

    now = utc_now()
    manifest: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "title": title,
        "profile": profile,
        "mode": resolved_mode,
        "max_rounds": max_rounds,
        "current_round": 1,
        "status": "initialized",
        "require_goldfish": bool(args.require_goldfish),
        "created_at": now,
        "updated_at": now,
        "model_plan_path": model_plan_path,
        "contracts": {},
        "evaluations": {},
        "goldfish": {},
        "handoffs": [],
    }

    save_manifest(run_dir, manifest)

    print_json(
        {
            "status": "initialized",
            "run_dir": str(run_dir),
            "title": title,
            "profile": profile,
            "mode": resolved_mode,
            "max_rounds": max_rounds,
            "model_plan_path": model_plan_path,
            "manifest_path": str(run_dir / "manifest.json"),
            "state_path": str(run_dir / "STATE.md"),
        }
    )
    return EXIT_OK


def cmd_lock_contract(args: argparse.Namespace) -> int:
    round_num = args.round
    if round_num < 1:
        raise HarnessError("--round must be >= 1", EXIT_USAGE)
    approved_by = (args.approved_by or "").strip()
    if not approved_by:
        raise HarnessError("--approved-by must be a non-empty string", EXIT_USAGE)

    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)
    rkey = round_key(round_num)
    rel_path = f"contracts/{rkey}.md"
    contract_path = run_dir / rel_path
    if not contract_path.is_file():
        raise HarnessError(f"Contract file not found: {contract_path}", EXIT_USAGE)

    try:
        text = contract_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise HarnessError(
            f"Failed to read contract file {contract_path} as UTF-8: {exc}", EXIT_USAGE
        ) from exc

    placeholders = find_contract_placeholders(text)
    if placeholders:
        raise HarnessError(
            f"Contract {rel_path} contains unresolved placeholder tokens: {', '.join(placeholders)}",
            EXIT_POLICY,
            payload={
                "status": "REJECTED",
                "reason": "unresolved_placeholders",
                "round": round_num,
                "path": rel_path,
                "placeholders": placeholders,
            },
        )

    ac_ids = extract_ac_ids(text)
    if len(ac_ids) < 3:
        raise HarnessError(
            f"Contract {rel_path} must declare at least 3 distinct AC- criteria "
            f"(found {len(ac_ids)}: {ac_ids})",
            EXIT_POLICY,
            payload={
                "status": "REJECTED",
                "reason": "insufficient_acceptance_criteria",
                "round": round_num,
                "path": rel_path,
                "ac_count": len(ac_ids),
                "ac_ids": ac_ids,
                "required_min": 3,
            },
        )

    if args.require_goldfish or manifest.get("require_goldfish") is True:
        gf_pre_lock = (
            manifest.get("goldfish", {}).get(rkey, {}).get("pre_lock")
            if isinstance(manifest.get("goldfish"), dict)
            else None
        )
        if not isinstance(gf_pre_lock, dict) or gf_pre_lock.get("status") != "CLEAN":
            current_gf_status = (
                gf_pre_lock.get("status") if isinstance(gf_pre_lock, dict) else "MISSING"
            )
            raise HarnessError(
                f"Contract {rel_path} requires a CLEAN Goldfish pre_lock audit before locking "
                f"(current status: {current_gf_status}). Run record-goldfish --round {round_num} --stage pre_lock.",
                EXIT_POLICY,
                payload={
                    "status": "REJECTED",
                    "reason": "missing_or_blocked_goldfish_pre_lock",
                    "round": round_num,
                    "path": rel_path,
                    "goldfish_pre_lock_status": current_gf_status,
                },
            )

    digest = sha256_file(contract_path)
    existing = (
        manifest.get("contracts", {}).get(rkey)
        if isinstance(manifest.get("contracts"), dict)
        else None
    )
    if isinstance(existing, dict):
        if existing.get("sha256") == digest:
            print_json({"status": "ALREADY_LOCKED", **existing})
            return EXIT_OK
        if not args.re_lock:
            raise HarnessError(
                f"Contract {rel_path} is already locked with a different SHA-256; "
                f"create the next round contract or pass --re-lock explicitly.",
                EXIT_POLICY,
                payload={
                    "status": "REJECTED",
                    "reason": "contract_already_locked_use_next_round",
                    "round": round_num,
                    "path": rel_path,
                    "existing_sha256": existing.get("sha256"),
                    "candidate_sha256": digest,
                },
            )

    locked_at = utc_now()
    entry = {
        "round": round_num,
        "path": rel_path,
        "sha256": digest,
        "ac_count": len(ac_ids),
        "ac_ids": ac_ids,
        "approved_by": approved_by,
        "locked_at": locked_at,
    }

    manifest.setdefault("contracts", {})[rkey] = entry
    manifest["current_round"] = max(int(manifest.get("current_round", 1)), round_num)
    manifest["status"] = f"contract_locked_{rkey}"
    save_manifest(run_dir, manifest)

    print_json({"status": "LOCKED", **entry})
    return EXIT_OK


def cmd_check_contract(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    code, result = check_contract_status(run_dir, args.round)
    print_json(result)
    if code != EXIT_OK:
        sys.stderr.write(
            f"check-contract failed ({result['status']}): round {args.round} — "
            f"{result.get('reason', 'sha256 mismatch')}\n"
        )
    return code


def _validate_scores_payload(
    raw: Any, profile: str
) -> Tuple[str, Dict[str, float], List[Dict[str, Any]], List[Dict[str, Any]], List[Any], List[str], str]:
    """Validate evaluate input scores payload; raises exit 2 on schema error."""
    if not isinstance(raw, dict):
        raise HarnessError("Scores input must be a JSON object", EXIT_USAGE)

    rubric = RUBRIC_PROFILES[profile]["axes"]

    verification_mode = raw.get("verification_mode", "live")
    if not isinstance(verification_mode, str) or verification_mode not in ALLOWED_VERIFICATION_MODES:
        raise HarnessError(
            f"Invalid verification_mode '{verification_mode}': must be 'live' or 'static'",
            EXIT_USAGE,
        )

    raw_scores = raw.get("scores")
    if not isinstance(raw_scores, dict):
        raise HarnessError("'scores' must be a JSON object containing all 4 profile axes", EXIT_USAGE)

    scores: Dict[str, float] = {}
    for axis in rubric:
        if axis not in raw_scores:
            raise HarnessError(
                f"Missing required axis '{axis}' in scores for profile '{profile}'", EXIT_USAGE
            )
        val = raw_scores[axis]
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise HarnessError(
                f"Axis score '{axis}' must be numeric (1.0..10.0), got {type(val).__name__}",
                EXIT_USAGE,
            )
        fval = float(val)
        if not math.isfinite(fval) or fval < 1.0 or fval > 10.0:
            raise HarnessError(
                f"Axis score '{axis}'={fval} must be a finite number in [1.0, 10.0]", EXIT_USAGE
            )
        scores[axis] = round(fval, 2)

    criteria_results = raw.get("criteria_results", [])
    if not isinstance(criteria_results, list):
        raise HarnessError("'criteria_results' must be a JSON array", EXIT_USAGE)
    seen_criteria_ids: set[str] = set()
    for idx, item in enumerate(criteria_results):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(
            item.get("passed"), bool
        ):
            raise HarnessError(
                f"criteria_results[{idx}] must be an object with string 'id' and boolean 'passed'",
                EXIT_USAGE,
            )
        crit_id = item["id"].strip()
        if not crit_id:
            raise HarnessError(
                f"criteria_results[{idx}].id must be a non-empty string", EXIT_USAGE
            )
        if crit_id in seen_criteria_ids:
            raise HarnessError(
                f"Duplicate id '{crit_id}' in criteria_results", EXIT_USAGE
            )
        seen_criteria_ids.add(crit_id)

    bugs = raw.get("bugs", [])
    if not isinstance(bugs, list):
        raise HarnessError("'bugs' must be a JSON array", EXIT_USAGE)
    for idx, bug in enumerate(bugs):
        if not isinstance(bug, dict):
            raise HarnessError(f"bugs[{idx}] must be a JSON object", EXIT_USAGE)
        sev = bug.get("severity")
        if sev not in ALLOWED_BUG_SEVERITIES:
            raise HarnessError(
                f"bugs[{idx}].severity must be one of {sorted(ALLOWED_BUG_SEVERITIES)}, got '{sev}'",
                EXIT_USAGE,
            )

    stubbed_features = raw.get("stubbed_features", [])
    if not isinstance(stubbed_features, list):
        raise HarnessError("'stubbed_features' must be a JSON array", EXIT_USAGE)

    evidence_commands = raw.get("evidence_commands", [])
    if not isinstance(evidence_commands, list) or not all(
        isinstance(cmd, str) and cmd.strip() for cmd in evidence_commands
    ):
        raise HarnessError(
            "'evidence_commands' must be a JSON array of non-empty strings", EXIT_USAGE
        )

    critique_summary = raw.get("critique_summary", "")
    if not isinstance(critique_summary, str):
        raise HarnessError("'critique_summary' must be a string", EXIT_USAGE)

    return (
        verification_mode,
        scores,
        criteria_results,
        bugs,
        stubbed_features,
        evidence_commands,
        critique_summary,
    )


def _load_previous_evaluation(run_dir: Path, manifest: Dict[str, Any], round_num: int) -> Optional[Dict[str, Any]]:
    """Load evaluation record for round_num - 1 if available."""
    if round_num <= 1:
        return None
    prev_key = round_key(round_num - 1)
    prev_file = run_dir / "evaluations" / f"{prev_key}.json"
    if prev_file.is_file():
        try:
            data = json.loads(
                prev_file.read_text(encoding="utf-8"),
                parse_constant=_reject_non_finite_json_constant,
            )
            if isinstance(data, dict):
                return data
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            pass
    prev_manifest = manifest.get("evaluations", {}).get(prev_key)
    return prev_manifest if isinstance(prev_manifest, dict) else None


def render_evaluation_md(record: Dict[str, Any]) -> str:
    """Render structured Markdown evaluation report for evaluations/round-NN.md."""
    rkey = round_key(int(record["round"]))
    lines: List[str] = [
        f"# Evaluation Report: {rkey}",
        "",
        f"- **Evaluator**: `{record['evaluator']}`",
        f"- **Profile**: `{record['profile']}`",
        f"- **Verification Mode**: `{record['verification_mode']}` (allow_static: `{str(record['allow_static']).lower()}`)",
        f"- **Contract SHA-256**: `{record['contract_sha256']}`",
        f"- **Weighted Score**: **{record['weighted_score']:.2f}** (Pass Min: {record['aggregate_pass_min']:.2f})",
        f"- **Verdict**: **{record['verdict']}**",
        f"- **Strategic Action**: `{record['strategic_action']}`",
        f"- **Evaluated At**: `{record['evaluated_at']}`",
        "",
        "## Axis Scores",
        "",
        "| Axis | Score | Weight | Hard Min | Status |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]

    rubric = RUBRIC_PROFILES[record["profile"]]["axes"]
    failed_set = set(record["failed_axes"])
    for axis, cfg in rubric.items():
        status = "FAIL" if axis in failed_set else "PASS"
        lines.append(
            f"| `{axis}` | {record['scores'][axis]:.2f} | {cfg['weight']:.2f} | "
            f"{cfg['hard_min']:.1f} | **{status}** |"
        )

    delta = record.get("delta_from_previous")
    if delta is not None:
        lines.extend(
            [
                "",
                f"## Delta From Previous (`round-{delta['previous_round']:02d}`)",
                "",
                f"- **Previous Weighted**: {delta['previous_weighted_score']:.2f}",
                f"- **Weighted Delta**: {delta['weighted_delta']:+.2f}",
            ]
        )
        for axis, adelta in delta.get("axis_deltas", {}).items():
            lines.append(f"- `{axis}`: {adelta:+.2f}")

    lines.extend(["", "## Anti-Leniency Gates", ""])
    if record["triggered_gates"]:
        for gate in record["triggered_gates"]:
            lines.append(f"- **TRIGGERED**: `{gate}` — {record['gate_details'].get(gate, '')}")
    else:
        lines.append("- All 5 anti-leniency gates passed.")

    if record.get("pivot_reasons"):
        lines.extend(["", "## Pivot Triggers", ""])
        for reason in record["pivot_reasons"]:
            lines.append(f"- `{reason}`")

    if record.get("egm_pivot_hint"):
        lines.extend(["", "## EGM TRIZ Pivot Hint", "", f"- {record['egm_pivot_hint']}"])

    lines.extend(["", "## Acceptance Criteria Results", ""])
    if record["criteria_results"]:
        for item in record["criteria_results"]:
            status = "PASS" if item["passed"] else "FAIL"
            evidence = item.get("evidence", "")
            lines.append(f"- **{item['id']}** [{status}]: {evidence}")
    else:
        lines.append("_No criteria results provided._")

    lines.extend(["", "## Bugs", ""])
    if record["bugs"]:
        for bug in record["bugs"]:
            lines.append(
                f"- **{bug.get('id', 'BUG')}** (`{bug.get('severity')}` @ `{bug.get('location', 'n/a')}`): "
                f"{bug.get('summary', '')}"
            )
    else:
        lines.append("_No bugs reported._")

    if record["stubbed_features"]:
        lines.extend(["", "## Stubbed / Placeholder Features", ""])
        for stub in record["stubbed_features"]:
            lines.append(f"- {stub}")

    lines.extend(["", "## Evidence Commands", ""])
    if record["evidence_commands"]:
        for cmd in record["evidence_commands"]:
            lines.append(f"- `{cmd}`")
    else:
        lines.append("_None recorded._")

    lines.extend(["", "## Critique Summary", "", record.get("critique_summary") or "_None._", ""])
    return "\n".join(lines)


def cmd_evaluate(args: argparse.Namespace) -> int:
    round_num = args.round
    if round_num < 1:
        raise HarnessError("--round must be >= 1", EXIT_USAGE)
    evaluator = (args.evaluator or "").strip()
    if not evaluator:
        raise HarnessError("--evaluator must be a non-empty string", EXIT_USAGE)

    run_dir = Path(args.run_dir)
    # Pre-flight contract integrity gate
    check_code, check_result = check_contract_status(run_dir, round_num)
    if check_code != EXIT_OK:
        print_json(check_result)
        sys.stderr.write(
            f"evaluate blocked by contract check ({check_result['status']}) for round {round_num}\n"
        )
        return check_code

    manifest = load_manifest(run_dir)
    profile = manifest.get("profile")
    if profile not in RUBRIC_PROFILES:
        raise HarnessError(f"Unsupported profile in manifest.json: {profile}", EXIT_USAGE)

    raw_scores = load_json_source(args.scores_file, args.scores_json, "scores")
    (
        verification_mode,
        scores,
        criteria_results,
        bugs,
        stubbed_features,
        evidence_commands,
        critique_summary,
    ) = _validate_scores_payload(raw_scores, profile)

    rubric_cfg = RUBRIC_PROFILES[profile]
    axes_cfg = rubric_cfg["axes"]
    aggregate_pass_min = float(rubric_cfg["aggregate_pass_min"])
    allow_static = bool(args.allow_static)

    # 5 Deterministic Anti-Leniency Gates
    triggered_gates: List[str] = []
    gate_details: Dict[str, str] = {}

    if not allow_static and (verification_mode != "live" or len(evidence_commands) == 0):
        triggered_gates.append("live_verification_required")
        gate_details["live_verification_required"] = (
            f"verification_mode='{verification_mode}', evidence_commands={len(evidence_commands)} "
            f"(pass --allow-static only when live execution is impossible)"
        )

    locked_ac_ids: List[str] = list(check_result.get("ac_ids", []))
    reported_ids = {item["id"] for item in criteria_results}
    missing_ac_ids = [ac_id for ac_id in locked_ac_ids if ac_id not in reported_ids]
    failed_criteria = [item["id"] for item in criteria_results if not bool(item.get("passed"))]
    if len(criteria_results) == 0 or missing_ac_ids or failed_criteria:
        triggered_gates.append("unmet_contract_criteria")
        gate_details["unmet_contract_criteria"] = (
            f"reported={len(criteria_results)}, missing={missing_ac_ids}, failed={failed_criteria}"
        )

    blocking_bugs = [b for b in bugs if b.get("severity") in {"critical", "major"}]
    if blocking_bugs:
        triggered_gates.append("open_blocking_bugs")
        gate_details["open_blocking_bugs"] = f"{len(blocking_bugs)} critical/major bug(s) open"

    if len(stubbed_features) > 0:
        triggered_gates.append("stubbed_or_placeholder_features")
        gate_details["stubbed_or_placeholder_features"] = (
            f"{len(stubbed_features)} stubbed or placeholder feature(s) reported"
        )

    if all(scores[axis] >= 9.8 for axis in axes_cfg) and (
        len(critique_summary.strip()) < 80
        or (not allow_static and len(evidence_commands) < 2)
    ):
        triggered_gates.append("rubber_stamp_leniency_suspect")
        gate_details["rubber_stamp_leniency_suspect"] = (
            "All axes >= 9.8 requires critique_summary >= 80 chars and >= 2 live evidence commands"
        )

    weighted_score = round(
        sum(scores[axis] * float(axes_cfg[axis]["weight"]) for axis in axes_cfg), 2
    )
    failed_axes = [
        axis for axis, cfg in axes_cfg.items() if scores[axis] < float(cfg["hard_min"])
    ]

    verdict = (
        "PASS"
        if weighted_score >= aggregate_pass_min
        and len(failed_axes) == 0
        and len(triggered_gates) == 0
        else "FAIL"
    )

    prev_eval = _load_previous_evaluation(run_dir, manifest, round_num)
    delta_from_previous: Optional[Dict[str, Any]] = None
    if prev_eval is not None and "weighted_score" in prev_eval and isinstance(
        prev_eval.get("scores"), dict
    ):
        prev_weighted = float(prev_eval["weighted_score"])
        prev_scores = prev_eval["scores"]
        delta_from_previous = {
            "previous_round": round_num - 1,
            "previous_weighted_score": round(prev_weighted, 2),
            "weighted_delta": round(weighted_score - prev_weighted, 2),
            "axis_deltas": {
                axis: round(scores[axis] - float(prev_scores[axis]), 2)
                for axis in axes_cfg
                if axis in prev_scores
            },
        }

    pivot_reasons: List[str] = []
    if verdict == "PASS":
        strategic_action = "PASS"
    else:
        if weighted_score < 5.50:
            pivot_reasons.append("low_absolute_score")
        if any(scores[axis] < (float(axes_cfg[axis]["hard_min"]) - 2.0) for axis in axes_cfg):
            pivot_reasons.append("catastrophic_axis_deficit")
        if (
            delta_from_previous is not None
            and float(delta_from_previous["weighted_delta"]) <= 0.15
        ):
            pivot_reasons.append("score_plateau_or_regression")
        if round_num >= 3 and prev_eval is not None:
            prev_failed_axes = set(prev_eval.get("failed_axes", []))
            if any(axis in prev_failed_axes for axis in failed_axes):
                pivot_reasons.append("persistent_axis_failure")

        strategic_action = "PIVOT" if pivot_reasons else "REFINE"

    egm_pivot_hint: Optional[str] = None
    if strategic_action == "PIVOT":
        model_plan_rel = manifest.get("model_plan_path") or "model_plan.json"
        mp_file = run_dir / model_plan_rel
        if mp_file.is_file():
            try:
                mp_data = json.loads(
                    mp_file.read_text(encoding="utf-8"),
                    parse_constant=_reject_non_finite_json_constant,
                )
                egm_meta = mp_data.get("egm") if isinstance(mp_data, dict) else None
                if isinstance(egm_meta, dict) and egm_meta.get("detected") is True:
                    cat_model = egm_meta.get("recommended_catalyst_subagent_model", "inherit")
                    egm_pivot_hint = (
                        f"egm plugin detected: dispatch egm-inventive-catalyst "
                        f"(Model='{cat_model}') to resolve underlying contradictions, then run "
                        f"`harness_ctl.py record-goldfish --round {round_num} --stage pivot_triz` "
                        f"before generating the clean-slate handoff."
                    )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                pass

    rkey = round_key(round_num)
    eval_json_rel = f"evaluations/{rkey}.json"
    eval_md_rel = f"evaluations/{rkey}.md"
    evaluated_at = utc_now()

    record: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "round": round_num,
        "evaluator": evaluator,
        "profile": profile,
        "contract_path": check_result["path"],
        "contract_sha256": check_result["sha256"],
        "verification_mode": verification_mode,
        "allow_static": allow_static,
        "scores": scores,
        "weighted_score": weighted_score,
        "aggregate_pass_min": aggregate_pass_min,
        "failed_axes": failed_axes,
        "triggered_gates": triggered_gates,
        "gate_details": gate_details,
        "verdict": verdict,
        "strategic_action": strategic_action,
        "pivot_reasons": pivot_reasons,
        "egm_pivot_hint": egm_pivot_hint,
        "delta_from_previous": delta_from_previous,
        "criteria_results": criteria_results,
        "bugs": bugs,
        "stubbed_features": stubbed_features,
        "evidence_commands": evidence_commands,
        "critique_summary": critique_summary,
        "evaluated_at": evaluated_at,
        "json_path": eval_json_rel,
        "report_path": eval_md_rel,
    }

    atomic_write_json(run_dir / eval_json_rel, record)
    atomic_write_text(run_dir / eval_md_rel, render_evaluation_md(record))

    manifest.setdefault("evaluations", {})[rkey] = {
        "round": round_num,
        "evaluator": evaluator,
        "weighted_score": weighted_score,
        "scores": scores,
        "failed_axes": failed_axes,
        "triggered_gates": triggered_gates,
        "verdict": verdict,
        "strategic_action": strategic_action,
        "pivot_reasons": pivot_reasons,
        "blocking_bug_count": len(blocking_bugs),
        "evaluated_at": evaluated_at,
        "json_path": eval_json_rel,
        "report_path": eval_md_rel,
    }
    manifest["current_round"] = max(int(manifest.get("current_round", 1)), round_num)
    manifest["status"] = (
        f"passed_{rkey}" if verdict == "PASS" else f"failed_{rkey}_{strategic_action.lower()}"
    )
    save_manifest(run_dir, manifest)

    print_json(record)
    if args.exit_on_verdict and verdict != "PASS":
        return EXIT_POLICY
    return EXIT_OK


def _sanitize_worker_slug(worker: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", worker.strip().lstrip("@")).strip("-")
    return slug.lower() or "worker"


def cmd_handoff(args: argparse.Namespace) -> int:
    round_num = args.round
    if round_num < 1:
        raise HarnessError("--round must be >= 1", EXIT_USAGE)

    worker = (args.worker or "").strip()
    completed = (args.completed or "").strip()
    next_steps = (args.next_steps or "").strip()
    if not worker or not completed or not next_steps:
        raise HarnessError(
            "--worker, --completed, and --next-steps must all be non-empty", EXIT_USAGE
        )

    git_ref = (args.git_ref or "").strip() or "none (inherit workspace)"
    reason = args.reason
    if reason not in ALLOWED_HANDOFF_REASONS:
        raise HarnessError(f"Unsupported handoff reason: {reason}", EXIT_USAGE)

    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)
    rkey = round_key(round_num)
    created_at = utc_now()

    contract_entry = manifest.get("contracts", {}).get(rkey)
    eval_entry = manifest.get("evaluations", {}).get(rkey)
    if eval_entry is None and manifest.get("evaluations"):
        latest_key = sorted(manifest["evaluations"].keys())[-1]
        eval_entry = manifest["evaluations"][latest_key]

    open_bugs: List[Dict[str, Any]] = []
    if eval_entry and eval_entry.get("json_path"):
        eval_file = run_dir / eval_entry["json_path"]
        if eval_file.is_file():
            try:
                full_eval = json.loads(
                    eval_file.read_text(encoding="utf-8"),
                    parse_constant=_reject_non_finite_json_constant,
                )
                if isinstance(full_eval, dict) and isinstance(full_eval.get("bugs"), list):
                    open_bugs = full_eval["bugs"]
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                pass

    lines: List[str] = [
        f"# Clean-Slate Context Reset Handoff: {rkey}",
        "",
        "## Metadata",
        "",
        f"- **Round**: `{round_num}` (`{rkey}`)",
        f"- **Outgoing Worker**: `{worker}`",
        f"- **Reset Reason**: `{reason}`",
        f"- **Git / Workspace Ref**: `{git_ref}`",
        f"- **Recorded At**: `{created_at}`",
        "",
        "## Locked Contract Reference",
        "",
    ]
    if contract_entry:
        lines.append(f"- **Path**: `{contract_entry['path']}`")
        lines.append(f"- **SHA-256**: `{contract_entry['sha256']}`")
        lines.append(f"- **AC Count**: `{contract_entry.get('ac_count', 0)}`")
    else:
        lines.append(f"- _No locked contract recorded yet for `{rkey}`._")

    lines.extend(["", "## Latest Evaluation Snapshot", ""])
    if eval_entry:
        lines.append(
            f"- **Round**: `round-{int(eval_entry['round']):02d}` | "
            f"**Verdict**: **{eval_entry['verdict']}** | "
            f"**Strategic Action**: `{eval_entry['strategic_action']}` | "
            f"**Weighted Score**: `{float(eval_entry['weighted_score']):.2f}`"
        )
        if open_bugs:
            lines.append("- **Open Bugs**:")
            for bug in open_bugs:
                lines.append(
                    f"  - `{bug.get('id', 'BUG')}` (`{bug.get('severity')}` @ "
                    f"`{bug.get('location', 'n/a')}`): {bug.get('summary', '')}"
                )
        else:
            lines.append("- **Open Bugs**: none recorded")
    else:
        lines.append("- _No evaluation recorded yet._")

    gf_round = (
        manifest.get("goldfish", {}).get(rkey, {})
        if isinstance(manifest.get("goldfish"), dict)
        else {}
    )
    triz_items: List[Dict[str, Any]] = []
    drift_items: List[str] = []
    if isinstance(gf_round, dict):
        for stage_name, dest in (("pivot_triz", "triz"), ("drift_audit", "drift")):
            meta = gf_round.get(stage_name)
            if not isinstance(meta, dict) or not meta.get("json_path"):
                continue
            gf_file = run_dir / meta["json_path"]
            if not gf_file.is_file():
                continue
            try:
                gf_doc = json.loads(
                    gf_file.read_text(encoding="utf-8"),
                    parse_constant=_reject_non_finite_json_constant,
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
                continue
            if dest == "triz" and isinstance(gf_doc.get("triz_contradictions"), list):
                triz_items = gf_doc["triz_contradictions"]
            elif dest == "drift" and isinstance(gf_doc.get("drift_items"), list):
                drift_items = gf_doc["drift_items"]

    if triz_items or drift_items:
        lines.extend(["", "## Goldfish & TRIZ Pivot Guidance", ""])
        if triz_items:
            lines.append("### TRIZ Contradiction Resolutions (`pivot_triz`)")
            for item in triz_items:
                lines.append(
                    f"- **{item.get('pattern', '')}**: {item.get('contradiction', '')} -> "
                    f"{item.get('resolution', '')} *(Trade-off: {item.get('secondary_tradeoffs', '')})*"
                )
        if drift_items:
            if triz_items:
                lines.append("")
            lines.append("### Static Spec-vs-Code Drift Items (`drift_audit`)")
            for ditem in drift_items:
                lines.append(f"- {ditem}")

    lines.extend(
        [
            "",
            "## Completed Deliverables",
            "",
            completed,
            "",
            "## Exact Remaining Tasks",
            "",
            next_steps,
            "",
            "## Clean-Slate Replacement Protocol",
            "",
            "1. `@coordinator` MUST kill the outgoing worker (after landing any workspace changes) "
            "and spawn a **fresh, un-forked** replacement worker via `swarm(action=\"add\")` "
            "(do **NOT** rely on in-place conversation compaction or `fork`).",
            f"2. The fresh replacement worker MUST read `spec.md`, `contracts/{rkey}.md`, and "
            f"`handoffs/{rkey}.md` first before editing files.",
            "3. Verify contract integrity (`harness_ctl.py check-contract`) and resume strictly "
            "from the Exact Remaining Tasks above.",
            "",
        ]
    )

    content = "\n".join(lines)
    worker_slug = _sanitize_worker_slug(worker)
    worker_rel = f"handoffs/{rkey}-{worker_slug}.md"
    canonical_rel = f"handoffs/{rkey}.md"

    atomic_write_text(run_dir / worker_rel, content)
    atomic_write_text(run_dir / canonical_rel, content)

    record = {
        "round": round_num,
        "worker": worker,
        "reason": reason,
        "git_ref": git_ref,
        "worker_path": worker_rel,
        "canonical_path": canonical_rel,
        "created_at": created_at,
    }
    manifest.setdefault("handoffs", []).append(record)
    manifest["status"] = f"handoff_{rkey}_{reason}"
    save_manifest(run_dir, manifest)

    print_json({"status": "HANDOFF_WRITTEN", **record})
    return EXIT_OK


def _normalize_roster_tasks(raw_roster: Any) -> Dict[str, str]:
    """Validate and normalize roster tasks into dict[worker_name, short_piece]."""
    tasks: Dict[str, str] = {}
    if isinstance(raw_roster, dict):
        items = list(raw_roster.items())
    elif isinstance(raw_roster, list):
        items = []
        for idx, entry in enumerate(raw_roster):
            if not isinstance(entry, dict):
                raise HarnessError(
                    f"Roster entry[{idx}] must be an object with 'name' and 'task'", EXIT_POLICY
                )
            name = entry.get("name")
            task = entry.get("task")
            if not isinstance(name, str) or not isinstance(task, str):
                raise HarnessError(
                    f"Roster entry[{idx}] requires string 'name' and 'task'", EXIT_POLICY
                )
            if name in dict(items):
                raise HarnessError(f"Duplicate worker name in roster: '{name}'", EXIT_POLICY)
            items.append((name, task))
    else:
        raise HarnessError(
            "Roster must be a JSON object {'worker': 'task'} or array [{'name', 'task'}]",
            EXIT_POLICY,
        )

    if not items:
        raise HarnessError("Roster tasks must not be empty", EXIT_POLICY)

    for worker_key, piece in items:
        if not isinstance(worker_key, str) or not isinstance(piece, str):
            raise HarnessError("Roster worker keys and task descriptions must be strings", EXIT_POLICY)
        if not WORKER_NAME_RE.match(worker_key):
            raise HarnessError(
                f"Invalid worker roster name '{worker_key}': must match {WORKER_NAME_RE.pattern}",
                EXIT_POLICY,
            )
        if worker_key in {"all", "coordinator"} or worker_key.startswith("coordinator-"):
            raise HarnessError(
                f"Reserved worker roster name not allowed in tasks: '{worker_key}'", EXIT_POLICY
            )
        cleaned_piece = piece.strip()
        words = cleaned_piece.split()
        if not words or len(words) > 16:
            raise HarnessError(
                f"Task description for '{worker_key}' must be 1..16 words (got {len(words)})",
                EXIT_POLICY,
            )
        tasks[worker_key] = cleaned_piece

    return tasks


def _validate_threads(
    raw_threads: Any, tasks: Dict[str, str]
) -> List[Dict[str, Any]]:
    """Validate swarm_pane outcome threads and exact worker partition."""
    if not isinstance(raw_threads, list):
        raise HarnessError("threads must be a JSON array", EXIT_POLICY)
    if not (1 <= len(raw_threads) <= 6):
        raise HarnessError(
            f"threads must contain between 1 and 6 items (got {len(raw_threads)})", EXIT_POLICY
        )

    expected_keys = {"id", "title", "goal", "tasks"}
    seen_thread_ids: set[str] = set()
    assigned_workers: List[str] = []
    normalized: List[Dict[str, Any]] = []

    for idx, thread in enumerate(raw_threads):
        if not isinstance(thread, dict):
            raise HarnessError(f"threads[{idx}] must be a JSON object", EXIT_POLICY)
        key_set = set(thread.keys())
        if key_set != expected_keys:
            extra = sorted(key_set - expected_keys)
            missing = sorted(expected_keys - key_set)
            raise HarnessError(
                f"threads[{idx}] keys must be strictly {sorted(expected_keys)} "
                f"(missing={missing}, extra={extra})",
                EXIT_POLICY,
            )

        tid = thread["id"]
        ttitle = thread["title"]
        tgoal = thread["goal"]
        ttasks = thread["tasks"]

        for field_name, field_val in (("id", tid), ("title", ttitle), ("goal", tgoal)):
            if not isinstance(field_val, str) or not field_val.strip():
                raise HarnessError(
                    f"threads[{idx}].{field_name} must be a non-empty string", EXIT_POLICY
                )
        tid_clean = tid.strip()
        if tid_clean in seen_thread_ids:
            raise HarnessError(f"Duplicate thread id: '{tid_clean}'", EXIT_POLICY)
        seen_thread_ids.add(tid_clean)

        if not isinstance(ttasks, list) or not ttasks or not all(
            isinstance(w, str) and w.strip() for w in ttasks
        ):
            raise HarnessError(
                f"threads[{idx}].tasks must be a non-empty array of worker names", EXIT_POLICY
            )

        clean_ttasks = [w.strip() for w in ttasks]
        assigned_workers.extend(clean_ttasks)
        normalized.append(
            {
                "id": tid_clean,
                "title": ttitle.strip(),
                "goal": tgoal.strip(),
                "tasks": clean_ttasks,
            }
        )

    # Exact partition check
    roster_set = set(tasks.keys())
    seen_assigned: set[str] = set()
    duplicates: List[str] = []
    unknown: List[str] = []
    for worker in assigned_workers:
        if worker not in roster_set:
            unknown.append(worker)
        elif worker in seen_assigned:
            duplicates.append(worker)
        else:
            seen_assigned.add(worker)

    unassigned = sorted(roster_set - seen_assigned)
    if unknown or duplicates or unassigned:
        raise HarnessError(
            f"threads[*].tasks must partition roster tasks exactly once "
            f"(unknown={sorted(set(unknown))}, duplicates={sorted(set(duplicates))}, "
            f"unassigned={unassigned})",
            EXIT_POLICY,
        )

    # Outcome grouping invariant: disallow 1-thread-per-agent named after roster workers
    if len(tasks) >= 2 and len(normalized) == len(tasks):
        worker_names_lower = {w.lower() for w in roster_set}
        for thread in normalized:
            if (
                thread["id"].lower() in worker_names_lower
                or thread["title"].lower() in worker_names_lower
            ):
                raise HarnessError(
                    "threads must group by outcome, never by individual agent",
                    EXIT_POLICY,
                )

    return normalized


def cmd_sync_plan(args: argparse.Namespace) -> int:
    goal_title = (args.goal_title or "").strip()
    goal_line = (args.goal_line or "").strip()

    title_words = goal_title.split()
    if not (4 <= len(title_words) <= 8):
        raise HarnessError(
            f"--goal-title must be 4 to 8 words (got {len(title_words)})", EXIT_POLICY
        )

    line_words = goal_line.split()
    if not (1 <= len(line_words) <= 12):
        raise HarnessError(
            f"--goal-line must be 1 to 12 words (got {len(line_words)})", EXIT_POLICY
        )

    raw_roster = load_json_source(args.roster_file, args.roster_json, "roster")
    tasks = _normalize_roster_tasks(raw_roster)

    if args.threads_file is not None or args.threads_json is not None:
        raw_threads = load_json_source(args.threads_file, args.threads_json, "threads")
        threads = _validate_threads(raw_threads, tasks)
    else:
        threads = [
            {
                "id": "t-main",
                "title": goal_title,
                "goal": goal_line,
                "tasks": list(tasks.keys()),
            }
        ]

    plan_doc: Dict[str, Any] = {
        "goal": {"title": goal_title, "line": goal_line},
        "tasks": tasks,
        "threads": threads,
    }

    plan_path = Path(args.plan_json)
    atomic_write_json(plan_path, plan_doc)

    run_dir = Path(args.run_dir)
    if run_dir.is_dir():
        mirror_path = run_dir / "last_plan.json"
        if plan_path.resolve() != mirror_path.resolve():
            atomic_write_json(mirror_path, plan_doc)

    print_json(plan_doc)
    return EXIT_OK


def _validate_goldfish_payload(
    raw: Any,
) -> Tuple[List[Dict[str, Any]], bool, List[Dict[str, Any]], List[Dict[str, Any]], List[str], str]:
    """Validate record-goldfish findings JSON payload; raises exit 2 on schema error."""
    if not isinstance(raw, dict):
        raise HarnessError("Goldfish findings input must be a JSON object", EXIT_USAGE)

    raw_reviewers = raw.get("reviewers")
    if not isinstance(raw_reviewers, list) or not raw_reviewers:
        raise HarnessError("'reviewers' must be a non-empty JSON array", EXIT_USAGE)

    reviewers: List[Dict[str, Any]] = []
    for idx, rev in enumerate(raw_reviewers):
        if not isinstance(rev, dict):
            raise HarnessError(f"reviewers[{idx}] must be a JSON object", EXIT_USAGE)
        persona = rev.get("persona")
        status = rev.get("status")
        model = rev.get("model", "")
        if not isinstance(persona, str) or not persona.strip():
            raise HarnessError(f"reviewers[{idx}].persona must be a non-empty string", EXIT_USAGE)
        if status not in ALLOWED_GOLDFISH_REVIEWER_STATUSES:
            raise HarnessError(
                f"reviewers[{idx}].status must be one of "
                f"{sorted(ALLOWED_GOLDFISH_REVIEWER_STATUSES)}, got '{status}'",
                EXIT_USAGE,
            )
        if not isinstance(model, str):
            raise HarnessError(f"reviewers[{idx}].model must be a string", EXIT_USAGE)
        reviewers.append(
            {"persona": persona.strip(), "status": status, "model": model.strip()}
        )

    paraphrase_verified = raw.get("paraphrase_verified", True)
    if not isinstance(paraphrase_verified, bool):
        raise HarnessError("'paraphrase_verified' must be a boolean", EXIT_USAGE)

    raw_findings = raw.get("findings", [])
    if not isinstance(raw_findings, list):
        raise HarnessError("'findings' must be a JSON array", EXIT_USAGE)

    findings: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_findings):
        if not isinstance(item, dict):
            raise HarnessError(f"findings[{idx}] must be a JSON object", EXIT_USAGE)
        fid = item.get("id", f"GF-{idx + 1:02d}")
        persona = item.get("persona", "")
        severity = item.get("severity")
        target = item.get("target", "")
        summary_txt = item.get("summary", "")
        resolution = item.get("resolution")
        rationale = item.get("rationale", "")
        if not isinstance(fid, str) or not fid.strip():
            raise HarnessError(f"findings[{idx}].id must be a non-empty string", EXIT_USAGE)
        if not isinstance(persona, str):
            raise HarnessError(f"findings[{idx}].persona must be a string", EXIT_USAGE)
        if severity not in ALLOWED_GOLDFISH_SEVERITIES:
            raise HarnessError(
                f"findings[{idx}].severity must be one of "
                f"{sorted(ALLOWED_GOLDFISH_SEVERITIES)}, got '{severity}'",
                EXIT_USAGE,
            )
        if not isinstance(target, str) or not isinstance(summary_txt, str):
            raise HarnessError(
                f"findings[{idx}].target and summary must be strings", EXIT_USAGE
            )
        if resolution not in ALLOWED_GOLDFISH_RESOLUTIONS:
            raise HarnessError(
                f"findings[{idx}].resolution must be one of "
                f"{sorted(ALLOWED_GOLDFISH_RESOLUTIONS)}, got '{resolution}'",
                EXIT_USAGE,
            )
        if not isinstance(rationale, str):
            raise HarnessError(f"findings[{idx}].rationale must be a string", EXIT_USAGE)
        findings.append(
            {
                "id": fid.strip(),
                "persona": persona.strip(),
                "severity": severity,
                "target": target.strip(),
                "summary": summary_txt.strip(),
                "resolution": resolution,
                "rationale": rationale.strip(),
            }
        )

    raw_triz = raw.get("triz_contradictions", [])
    if not isinstance(raw_triz, list):
        raise HarnessError("'triz_contradictions' must be a JSON array", EXIT_USAGE)

    triz_contradictions: List[Dict[str, str]] = []
    for idx, entry in enumerate(raw_triz):
        if not isinstance(entry, dict):
            raise HarnessError(f"triz_contradictions[{idx}] must be a JSON object", EXIT_USAGE)
        cleaned: Dict[str, str] = {}
        for field in ("contradiction", "pattern", "resolution", "secondary_tradeoffs"):
            val = entry.get(field)
            if not isinstance(val, str) or not val.strip():
                raise HarnessError(
                    f"triz_contradictions[{idx}].{field} must be a non-empty string",
                    EXIT_USAGE,
                )
            cleaned[field] = val.strip()
        triz_contradictions.append(cleaned)

    raw_drift = raw.get("drift_items", [])
    if not isinstance(raw_drift, list) or not all(
        isinstance(d, str) and d.strip() for d in raw_drift
    ):
        raise HarnessError("'drift_items' must be a JSON array of non-empty strings", EXIT_USAGE)
    drift_items = [d.strip() for d in raw_drift]

    summary_text = raw.get("summary", "")
    if not isinstance(summary_text, str):
        raise HarnessError("'summary' must be a string", EXIT_USAGE)

    return (
        reviewers,
        paraphrase_verified,
        findings,
        triz_contradictions,
        drift_items,
        summary_text.strip(),
    )


def render_goldfish_md(record: Dict[str, Any]) -> str:
    """Render Markdown audit report for goldfish/round-NN-<stage>.md."""
    rkey = round_key(int(record["round"]))
    lines: List[str] = [
        f"# Goldfish Audit Report: {rkey} (`{record['stage']}`)",
        "",
        f"- **Status**: **{record['status']}**",
        f"- **Paraphrase Verified**: `{str(record['paraphrase_verified']).lower()}`",
        f"- **Recorded At**: `{record['recorded_at']}`",
        "",
        "## Reviewer Status",
        "",
        "| Persona | Status | Model |",
        "| :--- | :---: | :--- |",
    ]
    for rev in record["reviewers"]:
        model_disp = rev.get("model") or "inherit"
        lines.append(f"| `{rev['persona']}` | `{rev['status']}` | `{model_disp}` |")

    lines.extend(["", "## Gate Check", ""])
    if record["blocking_reasons"]:
        for reason in record["blocking_reasons"]:
            lines.append(f"- **BLOCKED**: `{reason}` — {record['blocking_details'].get(reason, '')}")
    else:
        lines.append("- All Goldfish stage gates passed (`CLEAN`).")

    lines.extend(["", "## Findings", ""])
    if record["findings"]:
        for f in record["findings"]:
            rat = f" | Rationale: {f['rationale']}" if f["rationale"] else ""
            lines.append(
                f"- **{f['id']}** (`{f['severity']}` / `{f['resolution']}` @ `{f['target']}` "
                f"by `{f['persona']}`): {f['summary']}{rat}"
            )
    else:
        lines.append("_No findings reported._")

    if record["triz_contradictions"]:
        lines.extend(["", "## TRIZ Contradictions", ""])
        for t in record["triz_contradictions"]:
            lines.append(
                f"- **{t['pattern']}**: {t['contradiction']} -> {t['resolution']} "
                f"*(Trade-offs: {t['secondary_tradeoffs']})*"
            )

    if record["drift_items"]:
        lines.extend(["", "## Static Drift Items", ""])
        for d in record["drift_items"]:
            lines.append(f"- {d}")

    lines.extend(["", "## Summary", "", record.get("summary") or "_None._", ""])
    return "\n".join(lines)


def cmd_record_goldfish(args: argparse.Namespace) -> int:
    round_num = args.round
    if round_num < 1:
        raise HarnessError("--round must be >= 1", EXIT_USAGE)
    stage = args.stage
    if stage not in ALLOWED_GOLDFISH_STAGES:
        raise HarnessError(f"Unsupported Goldfish stage: {stage}", EXIT_USAGE)

    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)

    raw_payload = load_json_source(args.findings_file, args.findings_json, "goldfish findings")
    (
        reviewers,
        paraphrase_verified,
        findings,
        triz_contradictions,
        drift_items,
        summary_text,
    ) = _validate_goldfish_payload(raw_payload)

    blocking_reasons: List[str] = []
    blocking_details: Dict[str, str] = {}

    not_run = [r["persona"] for r in reviewers if r["status"] == "not_run"]
    if not_run:
        blocking_reasons.append("failed_or_missing_reviewers")
        blocking_details["failed_or_missing_reviewers"] = (
            f"Reviewer(s) recorded as not_run: {', '.join(not_run)}"
        )

    if stage == "pre_lock" and paraphrase_verified is False:
        blocking_reasons.append("paraphrase_failed")
        blocking_details["paraphrase_failed"] = (
            "Naive-reader paraphrase did not match intent in pre_lock audit."
        )

    unresolved: List[str] = []
    for f in findings:
        if f["severity"] in {"blocker", "major"} and (
            f["resolution"] not in {"fixed", "contested"} or not f["rationale"]
        ):
            unresolved.append(f"{f['id']} ({f['severity']}/{f['resolution']})")
    if unresolved:
        blocking_reasons.append("unresolved_blocking_findings")
        blocking_details["unresolved_blocking_findings"] = (
            f"Unresolved blocker/major finding(s) or missing rationale: {', '.join(unresolved)}"
        )

    if stage == "pivot_triz" and len(triz_contradictions) == 0:
        blocking_reasons.append("missing_triz_analysis")
        blocking_details["missing_triz_analysis"] = (
            "pivot_triz stage requires at least one entry in triz_contradictions."
        )

    status = "BLOCKED" if blocking_reasons else "CLEAN"
    rkey = round_key(round_num)
    json_rel = f"goldfish/{rkey}-{stage}.json"
    md_rel = f"goldfish/{rkey}-{stage}.md"
    recorded_at = utc_now()

    record: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "round": round_num,
        "stage": stage,
        "status": status,
        "paraphrase_verified": paraphrase_verified,
        "reviewers": reviewers,
        "findings": findings,
        "triz_contradictions": triz_contradictions,
        "drift_items": drift_items,
        "summary": summary_text,
        "blocking_reasons": blocking_reasons,
        "blocking_details": blocking_details,
        "recorded_at": recorded_at,
        "json_path": json_rel,
        "report_path": md_rel,
    }

    atomic_write_json(run_dir / json_rel, record)
    atomic_write_text(run_dir / md_rel, render_goldfish_md(record))

    manifest_gf = manifest.setdefault("goldfish", {})
    if not isinstance(manifest_gf, dict):
        manifest_gf = {}
        manifest["goldfish"] = manifest_gf
    manifest_gf.setdefault(rkey, {})[stage] = {
        "round": round_num,
        "stage": stage,
        "status": status,
        "blocking_reasons": blocking_reasons,
        "blocking_finding_count": sum(1 for f in findings if f["severity"] in {"blocker", "major"}),
        "triz_count": len(triz_contradictions),
        "drift_count": len(drift_items),
        "recorded_at": recorded_at,
        "json_path": json_rel,
        "report_path": md_rel,
    }
    save_manifest(run_dir, manifest)

    print_json(record)
    return EXIT_POLICY if status == "BLOCKED" else EXIT_OK


def cmd_summary(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    manifest = load_manifest(run_dir)

    gan_diverse: Optional[bool] = None
    model_plan_rel = manifest.get("model_plan_path") or "model_plan.json"
    model_plan_file = run_dir / model_plan_rel
    if model_plan_file.is_file():
        try:
            mp = json.loads(
                model_plan_file.read_text(encoding="utf-8"),
                parse_constant=_reject_non_finite_json_constant,
            )
            if isinstance(mp, dict) and "gan_diverse" in mp:
                gan_diverse = bool(mp["gan_diverse"])
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            pass

    # Re-check live SHA-256 status of every locked contract
    contracts_summary: List[Dict[str, Any]] = []
    raw_contracts = manifest.get("contracts", {})
    if isinstance(raw_contracts, dict):
        for rkey in sorted(raw_contracts.keys()):
            c = raw_contracts[rkey]
            rel_path = c.get("path", f"contracts/{rkey}.md")
            cpath = run_dir / rel_path
            expected_sha = str(c.get("sha256", ""))
            if not cpath.is_file():
                live_status = "MISSING"
                actual_sha = None
            else:
                actual_sha = sha256_file(cpath)
                live_status = "OK" if actual_sha == expected_sha else "TAMPERED"
            contracts_summary.append(
                {
                    "round": c.get("round"),
                    "key": rkey,
                    "path": rel_path,
                    "ac_count": c.get("ac_count", 0),
                    "approved_by": c.get("approved_by"),
                    "expected_sha256": expected_sha,
                    "actual_sha256": actual_sha,
                    "integrity_status": live_status,
                }
            )

    # Collect evaluation trajectory sorted by round number
    evaluations_summary: List[Dict[str, Any]] = []
    raw_evals = manifest.get("evaluations", {})
    if isinstance(raw_evals, dict):
        for rkey, ev in raw_evals.items():
            if not isinstance(ev, dict):
                continue
            evaluations_summary.append(
                {
                    "round": int(ev.get("round", 0)),
                    "key": rkey,
                    "evaluator": ev.get("evaluator"),
                    "weighted_score": float(ev.get("weighted_score", 0.0)),
                    "verdict": ev.get("verdict"),
                    "strategic_action": ev.get("strategic_action"),
                    "failed_axes": ev.get("failed_axes", []),
                    "triggered_gates": ev.get("triggered_gates", []),
                    "evaluated_at": ev.get("evaluated_at"),
                }
            )
    evaluations_summary.sort(key=lambda item: item["round"])

    best_round: Optional[Dict[str, Any]] = None
    if evaluations_summary:
        best_round = max(
            evaluations_summary,
            key=lambda ev: (
                float(ev["weighted_score"]),
                1 if ev["verdict"] == "PASS" else 0,
                int(ev["round"]),
            ),
        )

    handoffs = manifest.get("handoffs", [])
    handoff_count = len(handoffs) if isinstance(handoffs, list) else 0

    goldfish_audits = manifest.get("goldfish", {})
    if not isinstance(goldfish_audits, dict):
        goldfish_audits = {}

    summary_doc: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "title": manifest.get("title"),
        "profile": manifest.get("profile"),
        "mode": manifest.get("mode"),
        "current_round": manifest.get("current_round"),
        "max_rounds": manifest.get("max_rounds"),
        "status": manifest.get("status"),
        "gan_diverse": gan_diverse,
        "require_goldfish": bool(manifest.get("require_goldfish", False)),
        "contracts": contracts_summary,
        "evaluations": evaluations_summary,
        "goldfish_audits": goldfish_audits,
        "best_round": best_round,
        "handoff_count": handoff_count,
    }

    if args.json:
        print_json(summary_doc)
        return EXIT_OK

    lines: List[str] = [
        f"# Harness Summary: {summary_doc['title']}",
        "",
        f"- **Profile**: `{summary_doc['profile']}` | **Mode**: `{summary_doc['mode']}` | "
        f"**Round**: `{summary_doc['current_round']}/{summary_doc['max_rounds']}`",
        f"- **Status**: `{summary_doc['status']}` | **GAN Diverse**: `{gan_diverse}` | "
        f"**Handoffs**: `{handoff_count}`",
        "",
        "## Contracts",
        "",
    ]
    if contracts_summary:
        lines.append("| Round | Path | ACs | Integrity | SHA-256 (prefix) |")
        lines.append("| :---: | :--- | :---: | :---: | :--- |")
        for c in contracts_summary:
            lines.append(
                f"| `{c['key']}` | `{c['path']}` | {c['ac_count']} | "
                f"**{c['integrity_status']}** | `{str(c['expected_sha256'])[:16]}` |"
            )
    else:
        lines.append("_No locked contracts._")

    lines.extend(["", "## Evaluation Trajectory", ""])
    if evaluations_summary:
        lines.append("| Round | Evaluator | Weighted | Verdict | Action | Triggered Gates |")
        lines.append("| :---: | :--- | :---: | :---: | :---: | :--- |")
        for ev in evaluations_summary:
            gates = ", ".join(ev["triggered_gates"]) or "none"
            lines.append(
                f"| `{ev['key']}` | `{ev['evaluator']}` | {ev['weighted_score']:.2f} | "
                f"**{ev['verdict']}** | `{ev['strategic_action']}` | {gates} |"
            )
        if best_round is not None:
            lines.extend(
                [
                    "",
                    f"**Best Round**: `{best_round['key']}` "
                    f"(weighted `{best_round['weighted_score']:.2f}`, "
                    f"verdict `{best_round['verdict']}`, action `{best_round['strategic_action']}`)",
                ]
            )
    else:
        lines.append("_No evaluations recorded._")

    if goldfish_audits:
        lines.extend(["", "## Goldfish Audits", ""])
        lines.append("| Round | Stage | Status | Blockers/Majors | TRIZ | Drift |")
        lines.append("| :---: | :--- | :---: | :---: | :---: | :---: |")
        for rkey in sorted(goldfish_audits.keys()):
            stages = goldfish_audits[rkey]
            if not isinstance(stages, dict):
                continue
            for stage in sorted(stages.keys()):
                rec = stages[stage]
                lines.append(
                    f"| `{rkey}` | `{stage}` | **{rec.get('status')}** | "
                    f"{rec.get('blocking_finding_count', 0)} | "
                    f"{rec.get('triz_count', 0)} | {rec.get('drift_count', 0)} |"
                )

    lines.append("")
    sys.stdout.write("\n".join(lines))
    return EXIT_OK


# ---------------------------------------------------------------------------
# Argument parser construction
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness_ctl.py",
        description="Deterministic controller for the Antigravity swarm-harness plugin.",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # 1. resolve-models
    p_res = subparsers.add_parser(
        "resolve-models",
        help="Resolve Gemini role ladders, cross-family GAN pairing, and adaptive execution mode.",
    )
    res_src = p_res.add_mutually_exclusive_group(required=True)
    res_src.add_argument("--models-file", help="Path to swarm(action='models', all=true) JSON file.")
    res_src.add_argument("--models-json", help="Inline swarm(action='models', all=true) JSON string.")
    p_res.add_argument(
        "--mode",
        choices=ALLOWED_RESOLVE_MODES,
        default="auto",
        help="Execution mode override (default: auto).",
    )
    p_res.add_argument(
        "--parallel-shards",
        type=int,
        default=1,
        help="Number of parallel generator shards planned (default: 1).",
    )
    p_res.add_argument(
        "--ai-credits",
        action="store_true",
        default=False,
        help="Override 0%% / <20%% baseline quota exclusions when AI credits / PAYG are active.",
    )
    p_res.add_argument(
        "--allow-non-gemini",
        action="store_true",
        default=False,
        help="Allow non-Gemini fallback ONLY when zero Gemini candidates are usable for a role.",
    )
    p_res.add_argument(
        "--run-dir",
        help="Optional run directory to atomically write model_plan.json and MODEL_DECISION.md.",
    )
    egm_grp = p_res.add_mutually_exclusive_group(required=False)
    egm_grp.add_argument(
        "--egm-dir",
        help="Optional explicit path to the Elephant-Goldfish Model (egm) plugin directory.",
    )
    egm_grp.add_argument(
        "--no-egm",
        action="store_true",
        default=False,
        help="Disable automatic detection of the egm plugin.",
    )
    p_res.set_defaults(handler=cmd_resolve_models)

    # 2. init
    p_init = subparsers.add_parser(
        "init",
        help="Initialize run directory, manifest.json, and STATE.md without overwriting existing artifacts.",
    )
    p_init.add_argument("run_dir", help="Target harness run directory.")
    p_init.add_argument("--title", required=True, help="Human-readable run title.")
    p_init.add_argument(
        "--profile",
        choices=ALLOWED_PROFILES,
        default="fullstack",
        help="Evaluation rubric profile (default: fullstack).",
    )
    p_init.add_argument(
        "--mode",
        choices=ALLOWED_MODES,
        default=None,
        help="Execution mode (defaults to model_plan.json resolved_mode or 'continuous').",
    )
    p_init.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help="Maximum evaluation rounds (default: 5 for fullstack, 8 for frontend).",
    )
    p_init.add_argument(
        "--models-file",
        help="Optional path to resolved model_plan.json or raw swarm models JSON.",
    )
    p_init.add_argument(
        "--require-goldfish",
        action="store_true",
        default=False,
        help="Require a CLEAN record-goldfish --stage pre_lock audit before lock-contract succeeds.",
    )
    p_init.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Allow reinitializing a run directory that already contains manifest.json.",
    )
    p_init.set_defaults(handler=cmd_init)

    # 3. lock-contract
    p_lock = subparsers.add_parser(
        "lock-contract",
        help="Validate placeholders & AC count, then SHA-256 lock contracts/round-NN.md.",
    )
    p_lock.add_argument("run_dir", help="Target harness run directory.")
    p_lock.add_argument("--round", type=int, required=True, help="1-indexed round number.")
    p_lock.add_argument(
        "--approved-by",
        default="coordinator",
        help="Approving role or handle (default: coordinator).",
    )
    p_lock.add_argument(
        "--require-goldfish",
        action="store_true",
        default=False,
        help="Require a CLEAN record-goldfish --stage pre_lock audit before locking.",
    )
    p_lock.add_argument(
        "--re-lock",
        action="store_true",
        default=False,
        help="Explicitly replace an existing contract lock hash for the same round.",
    )
    p_lock.set_defaults(handler=cmd_lock_contract)

    # 4. check-contract
    p_chk = subparsers.add_parser(
        "check-contract",
        help="Verify contracts/round-NN.md exists, is locked, and matches its SHA-256 digest.",
    )
    p_chk.add_argument("run_dir", help="Target harness run directory.")
    p_chk.add_argument("--round", type=int, required=True, help="1-indexed round number.")
    p_chk.set_defaults(handler=cmd_check_contract)

    # 5. evaluate
    p_eval = subparsers.add_parser(
        "evaluate",
        help="Score a round against weighted rubrics, 5 anti-leniency gates, and REFINE/PIVOT rules.",
    )
    p_eval.add_argument("run_dir", help="Target harness run directory.")
    p_eval.add_argument("--round", type=int, required=True, help="1-indexed round number.")
    p_eval.add_argument("--evaluator", required=True, help="Evaluator worker name or handle.")
    eval_src = p_eval.add_mutually_exclusive_group(required=True)
    eval_src.add_argument("--scores-file", help="Path to evaluation scores JSON file.")
    eval_src.add_argument("--scores-json", help="Inline evaluation scores JSON string.")
    p_eval.add_argument(
        "--allow-static",
        action="store_true",
        default=False,
        help="Explicitly permit static verification when live runtime execution is unavailable.",
    )
    p_eval.add_argument(
        "--exit-on-verdict",
        action="store_true",
        default=False,
        help="Exit 0 on PASS and 1 on FAIL instead of always exiting 0 when recorded.",
    )
    p_eval.set_defaults(handler=cmd_evaluate)

    # 6. handoff
    p_hoff = subparsers.add_parser(
        "handoff",
        help="Write structured clean-slate context-reset handoff artifacts for round-NN.",
    )
    p_hoff.add_argument("run_dir", help="Target harness run directory.")
    p_hoff.add_argument("--round", type=int, required=True, help="1-indexed round number.")
    p_hoff.add_argument("--worker", required=True, help="Outgoing worker roster name.")
    p_hoff.add_argument(
        "--reason",
        choices=ALLOWED_HANDOFF_REASONS,
        required=True,
        help="Reason triggering the clean-slate reset.",
    )
    p_hoff.add_argument("--completed", required=True, help="Summary of completed deliverables.")
    p_hoff.add_argument("--next-steps", required=True, help="Exact remaining tasks to execute.")
    p_hoff.add_argument(
        "--git-ref",
        default=None,
        help="Optional git commit/branch reference (default: 'none (inherit workspace)').",
    )
    p_hoff.set_defaults(handler=cmd_handoff)

    # 7. sync-plan
    p_sync = subparsers.add_parser(
        "sync-plan",
        help="Validate and atomically write a swarm_pane plan.json with outcome-grouped threads.",
    )
    p_sync.add_argument("run_dir", help="Target harness run directory (mirrors last_plan.json if present).")
    p_sync.add_argument("--plan-json", required=True, help="Destination path for swarm_pane plan.json.")
    p_sync.add_argument("--goal-title", required=True, help="4-to-8-word goal title.")
    p_sync.add_argument("--goal-line", required=True, help="1-to-12-word goal subtitle.")
    roster_src = p_sync.add_mutually_exclusive_group(required=True)
    roster_src.add_argument("--roster-json", help="Inline roster tasks JSON.")
    roster_src.add_argument("--roster-file", help="Path to roster tasks JSON file.")
    threads_src = p_sync.add_mutually_exclusive_group(required=False)
    threads_src.add_argument("--threads-json", help="Optional inline outcome threads JSON.")
    threads_src.add_argument("--threads-file", help="Optional path to outcome threads JSON file.")
    p_sync.set_defaults(handler=cmd_sync_plan)

    # 8. summary
    p_sum = subparsers.add_parser(
        "summary",
        help="Print live contract integrity, evaluation trajectory, best round, and handoff count.",
    )
    p_sum.add_argument("run_dir", help="Target harness run directory.")
    p_sum.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Output structured JSON instead of Markdown.",
    )
    p_sum.set_defaults(handler=cmd_summary)

    # 9. record-goldfish
    p_gf = subparsers.add_parser(
        "record-goldfish",
        help="Record headless EGM Goldfish audit results (pre_lock, drift_audit, pivot_triz) and apply gates.",
    )
    p_gf.add_argument("run_dir", help="Target harness run directory.")
    p_gf.add_argument("--round", type=int, required=True, help="1-indexed round number.")
    p_gf.add_argument(
        "--stage",
        choices=ALLOWED_GOLDFISH_STAGES,
        required=True,
        help="Goldfish audit lifecycle stage.",
    )
    gf_src = p_gf.add_mutually_exclusive_group(required=True)
    gf_src.add_argument("--findings-file", help="Path to Goldfish findings JSON file.")
    gf_src.add_argument("--findings-json", help="Inline Goldfish findings JSON string.")
    p_gf.set_defaults(handler=cmd_record_goldfish)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_utf8_streams()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        return int(args.handler(args))
    except HarnessError as exc:
        if exc.payload is not None:
            print_json(exc.payload)
        sys.stderr.write(f"Error: {exc.message}\n")
        return exc.exit_code
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
