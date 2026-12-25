# Long-Running Swarm Harness Rules

## Activation Scope (No-Op Outside `/swarm`)

These rules apply **ONLY** inside an active `/swarm` session (when the user explicitly invoked `/swarm` or a native swarm board is already active) for multi-step application builds, frontend design builds, or multi-file engineering tasks.

- Outside `/swarm`, these rules are a complete **no-op**: follow normal single-agent behavior and **NEVER** call `swarm` tools (`status`, `models`, `add`, `title`, `model`, `kill`) unprompted.
- Yield immediately to explicit user overrides specifying custom models, roles, single-pass execution, or an alternate skill/workflow.

## Active `/swarm` Guardrails

When orchestrating a long-running build inside `/swarm`:

1. **Load the Harness Skill First**: Read `skills/swarm-harness/SKILL.md` and drive lifecycle state through `skills/swarm-harness/scripts/harness_ctl.py` (never invent flags or ad-hoc score math).
2. **Pre-Subagent Gemini Model Resolution**: Before adding any subagent, call `swarm(action="models", all=true)`, persist the output, and run `harness_ctl.py resolve-models`.
   - Always exclude composite `gemini-pro-orchestrator*` meta-models.
   - Maintain cross-family GAN diversity (`Neon`/`Helium` generators vs `Carbon` evaluator) when healthy candidates exist.
   - Respect quota tiers and apply `--ai-credits` only when AI credits or PAYG overage are confirmed active; note Workspace vs Personal billing differences accurately.
3. **Locked Contracts Before Generation**:
   - Have `@planner` author `spec.md` and concrete, placeholder-free `contracts/round-NN.md` (>= 3 `AC-` criteria).
   - Run `harness_ctl.py lock-contract` to record the SHA-256 hash before releasing build briefs to `@generator` or `@gen-*`.
   - Require `harness_ctl.py check-contract` to exit `0` (`OK`) before accepting any QA verdict.
4. **Independent Fresh `@evaluator`**:
   - **NEVER** pass `fork` when spawning `@evaluator`; it must start cold with zero generator/planner history bias.
   - Require live runtime evidence (browser/Playwright MCP, CLI, HTTP/RPC, DB, test suites) and anti-leniency gate checks via `harness_ctl.py evaluate`.
   - On `FAIL`, route `REFINE` to targeted fixes and `PIVOT` to strategic re-architecture (optionally escalating to `pivot_escalation_model`) plus a clean-slate handoff.
5. **Clean-Slate Context Resets**: On `context_anxiety`, `stall`, `quota`, or `sprint_boundary`, record `harness_ctl.py handoff` and spawn a fresh un-forked replacement worker reading `spec.md`, `contracts/round-NN.md`, and `handoffs/round-NN.md`.
6. **UI Visibility (`swarm_pane`)**: Keep the swarm status plan synchronized with `harness_ctl.py sync-plan` (4-8 word goal title, <= 12 word goal line, outcome-grouped threads strictly partitioning active workers).
7. **Workspace & Cleanup Hygiene**: Assign strictly disjoint file ownership on `workspace="inherit"`; on `workspace="share"`, land branches/changes before killing workers.
8. **Headless `egm` Goldfish Audits (When `egm` Is Detected)**: Never invoke interactive `/egm-draft`, `/egm-review`, or `/egm-resolve` modal workflows inside an autonomous `/swarm` run. Dispatch stateless read-only Goldfish personas directly via `invoke_subagent` (using `roles.goldfish.invoke_subagent_model` / `catalyst_invoke_subagent_model`), log outcomes with `harness_ctl.py record-goldfish`, and keep live runtime QA on `@evaluator`.
