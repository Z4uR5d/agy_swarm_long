# Gemini 4 Model Matrix, Quota Tiers & Billing Guardrails

This reference documents the deterministic model-resolution rules implemented in `scripts/harness_ctl.py resolve-models` for the Google Antigravity `/swarm` environment.

---

## 1. Gemini 4 Families & Role Mapping

| Family | Typical Strength | Primary Harness Role(s) |
| :--- | :--- | :--- |
| **`neon`** | Fast high-capability frontier synthesis & orchestration | `@coordinator` (`gemini-4-neon-high`), `@generator` lead (`gemini-4-neon-high`), `PIVOT` escalation (`gemini-4-neon-xhigh`) |
| **`carbon`** | Deep architectural reasoning & skeptical adversarial critique | `@planner` (`gemini-4-carbon-high`), independent `@evaluator` (`gemini-4-carbon-high`) |
| **`helium`** | Strong parallel coding throughput & low-cost watchdogs | `@gen-<slice>` shards (`gemini-helium-high`), `@monitor` watchdog (`gemini-helium-low`) |
| **`hydrogen`** | Lightweight fallback / high-efficiency utility tier | Fallback when frontier families are exhausted or unavailable; triggers `sprint` mode when selected as primary generator |

### Always-Excluded Meta-Models

- Any model ID starting with `gemini-pro-orchestrator` is **always excluded** with reason `composite_orchestrator_meta_model`. Composite orchestrators wrap opaque sub-routing and break deterministic cross-family GAN pairing.
- When `--allow-non-gemini` is omitted (`False`), any model ID not starting with `gemini-` is excluded with reason `non_gemini_excluded`.

---

## 2. Exact Preference Ladders (`harness_ctl.py`)

| Role | Ordered Gemini Preference Ladder | Notes |
| :--- | :--- | :--- |
| `coordinator` | `gemini-4-neon-high`, `gemini-4-neon-medium`, `gemini-4-carbon-medium`, `gemini-helium-high`, `gemini-4-hydrogen-high`, `gemini-4-hydrogen-medium`, `gemini-4-neon-low`, `gemini-4-hydrogen-low` | On `low_quota`-only pools without `--ai-credits`, prefers `medium` over `high`/`xhigh` within the same family. |
| `planner` | `gemini-4-carbon-high`, `gemini-4-neon-xhigh`, `gemini-4-neon-high`, `gemini-helium-xhigh`, `gemini-4-hydrogen-xhigh`, `gemini-4-carbon-medium`, `gemini-helium-high`, `gemini-4-hydrogen-high` | Prioritizes deep architecture & edge-case discovery. |
| `generator` | `gemini-4-neon-high`, `gemini-4-neon-xhigh`, `gemini-4-carbon-high`, `gemini-helium-xhigh`, `gemini-helium-high`, `gemini-4-neon-medium`, `gemini-4-hydrogen-high`, `gemini-4-hydrogen-xhigh`, `gemini-4-hydrogen-medium` | `pivot_escalation_model` picks first usable in `["gemini-4-neon-xhigh", "gemini-4-carbon-high", "gemini-helium-xhigh", "gemini-4-hydrogen-xhigh"]`. |
| `generator_shard` | `gemini-helium-high`, `gemini-helium-xhigh`, `gemini-4-neon-medium`, `gemini-4-neon-high`, `gemini-4-hydrogen-high`, `gemini-helium-medium`, `gemini-4-hydrogen-medium` | Preserves `neon` quota for lead integration when fanning out. |
| `evaluator` | `gemini-4-carbon-high`, `gemini-4-neon-xhigh`, `gemini-4-carbon-medium`, `gemini-helium-xhigh`, `gemini-4-neon-high`, `gemini-helium-high`, `gemini-4-hydrogen-xhigh`, `gemini-4-hydrogen-high` | Cross-family partition ranks healthy candidates with `family != generator.family` ahead of same-family models; always sets `fresh_instance_required: true` and `never_fork: true`. |
| `goldfish` | `gemini-helium-high`, `gemini-4-neon-medium`, `gemini-4-neon-high`, `gemini-helium-medium`, `gemini-4-hydrogen-high`, `gemini-4-hydrogen-medium`, `gemini-helium-low`, `gemini-4-hydrogen-low` | Cross-family partition ranks healthy candidates with `family != planner.family` ahead of same-family models (so `Carbon` planner pairs with `Helium High` Goldfish). Also sets `catalyst_model` from `["gemini-4-neon-high", "gemini-4-neon-xhigh", "gemini-4-carbon-high", "gemini-helium-xhigh", "gemini-helium-high", "gemini-4-hydrogen-xhigh"]`. |
| `monitor` | `gemini-helium-low`, `gemini-4-hydrogen-low`, `gemini-helium-medium`, `gemini-4-hydrogen-medium`, `gemini-4-neon-low`, `gemini-4-carbon-low` | Minimal quota footprint for stall detection. |

### `invoke_subagent_model` Display-Name Mapping

`swarm(action="add", model=...)` uses canonical model IDs (e.g., `gemini-helium-high`), whereas `invoke_subagent(TypeName="egm-*", Model=...)` requires exact display names. Every role in `model_plan.json` includes `"invoke_subagent_model"` (and `roles.goldfish` adds `"catalyst_invoke_subagent_model"`):

| Canonical ID Pattern | `invoke_subagent_model` Enum |
| :--- | :--- |
| `gemini-4-neon-{low,medium,high,xhigh}` | `Gemini Neon (Low)`, `Gemini Neon (Medium)`, `Gemini Neon (High)`, `Gemini Neon (XHigh)` |
| `gemini-4-carbon-{low,medium,high}` | `Gemini Carbon (Low)`, `Gemini Carbon (Medium)`, `Gemini Carbon (High)` |
| `gemini-helium-{low,medium,high,xhigh}` | `Gemini Helium (Low)`, `Gemini Helium (Medium)`, `Gemini Helium (High)`, `Gemini Helium (XHigh)` |
| `gemini-4-hydrogen-{low,medium,high,xhigh}` | `Gemini Hydrogen (Low)`, `Gemini Hydrogen (Medium)`, `Gemini Hydrogen (High)`, `Gemini Hydrogen (XHigh)` |
| Unmapped / custom ID | `inherit` |

When `--allow-non-gemini` is explicitly passed, `["claude-opus-5-5-high", "claude-sonnet-5-5-high", "claude-sonnet-5-5-medium", "claude-sonnet-5-5-low"]` (reversed for `monitor`) are appended **after** all Gemini candidates and used only if zero Gemini candidates qualify.

---

## 3. Cross-Family GAN Diversity Rule

To minimize correlated blind spots and self-evaluation leniency:

- Primary build pairing: **`neon` / `helium` generator** vs **`carbon` evaluator**.
- `resolve-models` sets `"gan_diverse": evaluator.family != generator.family` in `model_plan.json`.
- If healthy cross-family candidates exist, they strictly outrank same-family candidates for `evaluator` regardless of ladder position.
- If no healthy cross-family candidate exists, low-quota cross-family candidates are preferred before falling back to same-family models (with a recorded warning).

---

## 4. Quota Tiers, `--ai-credits` & Adaptive Mode Selection

`resolve-models` parses `quotas[model_id].quota_remaining` (e.g., `"92%"` -> `92.0`; missing/`None` defaults to `100.0`).

| Tier | Condition | Behavior Without `--ai-credits` | Behavior With `--ai-credits` |
| :--- | :--- | :--- | :--- |
| **`healthy`** | `q >= 20.0` | Normal ladder order | Normal ladder order |
| **`low_quota`** | `0.0 < q < 20.0` | Ranked below all `healthy` candidates; `coordinator` / `generator` prefer `medium` within family if only `low_quota` remains; warning added | Treated as eligible without penalty; `ai_credits_override: true` recorded |
| **`exhausted`** | `q <= 0.0` | Excluded from selection unless `quota_note` indicates AI-credit or PAYG coverage (`"credit"` / `"pay"`) | Remains eligible under credit/PAYG override |

### Automatic Mode Resolution (`--mode auto`)

Selects **`sprint`** (V1) if **any** of the following hold:
- `--parallel-shards >= 3`
- Selected `generator.family` is not in `{"neon", "carbon", "helium"}` (e.g., `hydrogen`)
- Selected `generator.quota_remaining < 20.0` and `--ai-credits` is `False`

Otherwise selects **`continuous`** (V2 default on 512K frontier Gemini). Pass `--mode continuous` or `--mode sprint` to override.

### Exact Invocation

```bash
python -B skills/swarm-harness/scripts/harness_ctl.py resolve-models \
  --models-file run-dir/live_models.json \
  --mode auto \
  --parallel-shards 2 \
  --run-dir run-dir
```

Optional flags: `--models-json JSON_STR` (instead of `--models-file`), `--ai-credits`, `--allow-non-gemini`, `--egm-dir PATH` (explicit `egm` plugin path), or `--no-egm` (disable `egm` auto-detection). Mutually exclusive pairs: `--models-file`/`--models-json`, and `--egm-dir`/`--no-egm`.

---

## 5. Personal vs Google Workspace Billing Guardrails

Always distinguish account types accurately when emitting quota guidance or billing warnings:

| Account Type | Credits / Overage Control | Reset Semantics | Prohibited Guidance |
| :--- | :--- | :--- | :--- |
| **Personal Google Account** | `Settings > Models & Usage` (Google One AI credits when enabled) | Consumer 5-hour / weekly rolling quotas apply to baseline allowance | Never promise enterprise shared pools |
| **Google Workspace (Team Standard / Team Premium / Enterprise)** | `gemini.admin.google.com` shared organization AI credits or PAYG billing | **No consumer 5-hour / weekly resets** — managed by org pool & admin policy | **NEVER** direct Workspace users to `one.google.com/ai/credits` or consumer `/credits` flows |

If `resolve-models` detects `low_quota` or `exhausted` models, surface `billing_notes` from `model_plan.json` verbatim rather than assuming a Personal account.
