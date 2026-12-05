# Discoveri agent instructions

## Agent settings

```yaml
development_mode: Prototype
verification_scope: Targeted
review_detail: Brief
```

Explicit requests override defaults.

| Setting | Default | Alternative |
|---|---|---|
| Development | **Prototype**. Implement the requested behavior with a direct path, correctness checks and failure handling. Defer speculative features and hardening. | **Production**. Include deployment and operations needs. Explain and verify hardening for concrete risks such as duplicate writes, unbounded use or unsafe rollout. |
| Verification | **Targeted**. Run applicable standards checks and verify through the normal entry point. | **Full**. Also run the full local workflow and affected suites it omits. Report checks you could not run. |
| Review | **Brief**. Report outcome, verification and limits. | **Walkthrough**. Trace execution with file references, from configuration to resource for infrastructure. |

Both modes require reproducible infrastructure, environment-specific configuration, least privilege, external secrets and a local workflow using the same app configuration contract. Deployment requires target authorization. Log changed runtime behavior so developers can trace operations and diagnose failures. [Local](standards/platform/local-and-images.md) · [Cloud](standards/platform/cloud.md) · [Logging](standards/quality/logging.md)

## Find the owning code or document

Check the working tree before editing. Use the closest authoritative source and expand when evidence can change the outcome.

| Task | Read first | Expand to |
|---|---|---|
| Question or docs | Owning source and evidence for changed claims | Prior decisions, rollout or live state when relevant. Verify prose and links. |
| Component | Owning code, nearest tests, applicable standard | Affected callers, interfaces, configuration, stored data and boundary tests. |
| Shared contract or workflow | Contract or task, callers, plan or decision | Every affected entry point and dependency. |
| Resume or hand off | Checkpoint or [handoff](project_context/STATUS.md) and diff | Code or live evidence that validates recorded claims. |

- Update the owning README for contributor changes and the plan, contract or standard when its promises change. Record durable decisions in ADRs and link superseded records to their successors.
- Update the handoff for consequential milestones, blockers and verification. Keep routine history in Git and credentials outside it.
- Trace changed composed tasks, prerequisites, scripts and resource lifetimes. Maintain recipes and docs together, retire obsolete tasks, and verify startup, upgrade or cleanup as affected. [Composed workflows](standards/platform/local-and-images.md#maintain-composed-workflows)
- Review identifiers for meaning at the point of use. [Naming](standards/engineering/design-and-configuration.md#name-things-for-the-work-they-do)
- Maintain the [configuration inventory](project_plan/local-development.md#local-configuration-inventory) for changed developer-supplied settings. Record source, consumer and read location. Use ignored local inputs and support runtime secret injection without feature changes.

[Project map](project_plan/README.md) · [Standards](standards/README.md) · [Decisions](project_context/decisions/README.md)

## Adjust investigation depth

Scale work within the selected reasoning effort. For direct, low-impact requests, use the owning source and targeted verification. For uncertainty or failure, run the smallest check that distinguishes plausible causes. For shared interfaces, security, persistent data or hard-to-reverse changes, trace callers, failure and recovery, then verify the consequential behavior at the entry point. Stop expanding once further evidence would leave the decision unchanged.

## Reduce token use during implementation

Preserve requested behavior, readable code, error handling, docs and verification. Retrieve any missing detail that could change the patch or a check.

- **Read narrowly.** Use `rg -n` for the symbol, task or error in the likely directory. Read the enclosing unit once, or the whole short file. Reuse verified context until code, instructions or state change.
- **Filter at source.** Select relevant fields, counts or examples with a parser or SQL. Skip bulk fixtures in general scans, including historical `scripts/data/search-surface.json`.
- **Preserve evidence.** Capture noisy logs with the original exit status. Read the summary or failing stage and relevant error context. Expand if needed and confirm actual check status.
- **Reuse results.** Review the focused diff, reopen surrounding code if needed and rerun affected checks after relevant changes. Hand off decisions, paths, evidence and the next unresolved question.
- **Use Caveman by default in chat.** Lead with results. Cut filler and repetition. Preserve exact commands, identifiers, numbers and quotes. Report findings or blockers as they arise, then outcome, verification and limits. Link evidence unless the full artifact is requested. Use full sentences for approvals, irreversible actions and nuanced explanations. Honor normal-prose or walkthrough requests. Use ordinary project language in code, comments, docs, commits and pull requests. [Caveman](https://github.com/JuliusBrussee/caveman/blob/main/skills/caveman/SKILL.md)

## Waiting for builds and jobs

- **Gating check:** Use a bounded blocking wait. Inspect exit status and relevant output. Diagnose actionable failures.
- **Independent start:** Confirm startup, report job ID, status command and remaining checks, then end the turn. Verify a catalog publication later against the target database's active generation.
- **Routine status:** Check once. Investigate further if the job failed or evidence conflicts.
- **Monitor through completion:** Use bounded waits or sparse checks. Report meaningful changes and verify the requested outcome.
