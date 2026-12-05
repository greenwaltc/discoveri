# Discoveri agent instructions

## Agent settings

```yaml
development_mode: Prototype
verification_scope: Targeted
review_detail: Brief
```

Edit the values above to change the project defaults. An explicit request can override a setting for one task. The descriptions below list the supported values and fallback defaults.

### Development mode

- **Prototype** (default). Implement only what the requested behavior needs to work. Keep the path from entry point to result easy to trace. Include the checks and failure handling needed for correctness. Defer speculative abstractions, optional features and hardening for hypothetical workloads.
- **Production**. Design the feature for deployment and ongoing operation. You may harden existing code on the affected path when a concrete deployment risk warrants it, such as duplicate writes on retry, unbounded resource use or an unsafe rollout. Explain the risk and verify the fix.

In **both modes**, build required infrastructure with reproducible definitions, environment-specific configuration, least-privilege access and external secret injection. Keep the local workflow runnable with the same application configuration contract and local resources. The mode controls implementation scope. Deployment still requires authorization for the target environment. [Local infrastructure](standards/platform/local-and-images.md) · [Cloud infrastructure](standards/platform/cloud.md)

In **both modes**, apply the structured logging standard when adding or changing runtime behavior. Choose events that let a developer follow the operation and diagnose failures. [Logging standard](standards/quality/logging.md)

### Verification scope

- **Targeted** (default). Run the checks required by the affected standards and verify the changed behavior through its normal entry point.
- **Full**. Also run the repository's full local verification workflow and any affected component suites it omits. Report checks that could not run.

### Review detail

- **Brief** (default). Summarize the outcome, verification and any unresolved limits.
- **Walkthrough**. Also trace the changed path in execution order with file references. For infrastructure, trace from configuration to the running resource.

## Find the owning code or document

Start with the row that fits the request. Check the working tree before editing. Search for the relevant heading, symbol, or task and read the surrounding section. Reuse context already verified in this session unless the code, instructions, or live state may have changed.

| Request | Start with | Expand when |
|---|---|---|
| Question or documentation edit | The source that owns the answer and evidence for claims you change | The answer depends on rollout status, a prior decision, or live behavior. Verify prose edits against their sources and links. |
| Component change | Affected code, nearest tests, and applicable standard | A caller, public interface, configuration, or stored data is affected. Check its contract, callers, and boundary tests. |
| Shared contract or workflow change | The contract or task, its callers, and the relevant plan or decision | Trace dependencies to each affected entry point and verify the changed behavior there. |
| Resuming or handing off work | The relevant checkpoint or [status entry](project_context/STATUS.md) and current diff | Verify recorded claims against code or live state before relying on them. |

Once you know the owner, affected callers, and how to verify the outcome, proceed. Follow another link when it resolves a specific uncertainty. Use the indexes to locate unfamiliar material. [Project map](project_plan/README.md) · [Standards](standards/README.md) · [Decisions](project_context/decisions/README.md)

- For `scripts/data/search-surface.json`, use a local parser to extract only the records or counts needed for the task. Skip the fixture during general repository scans.
- Update the owning README when contributor commands or expectations change. Update plans, contracts, and standards when their documented promises or rules change. Record a new or revised durable decision in an ADR and link any superseded record to its successor.
- Update the handoff when a milestone, blocker, or verification result changes what the next contributor needs to know. Keep routine work in Git and credentials outside the repository.
- Trace composed tasks when a change affects workflow commands, prerequisites, shared scripts, resources, or verification steps. Maintain the owning Taskfile recipes and docs together, remove obsolete tasks, and verify through the affected workflow. Include shutdown and cleanup when resource lifetimes change. [Composed workflow standard](standards/platform/local-and-images.md#maintain-composed-workflows)
- Review names on changed code paths and name identifiers for the value, action or responsibility they represent. [Naming standard](standards/engineering/design-and-configuration.md#name-things-for-the-work-they-do)
- Maintain the [local configuration inventory](project_plan/local-development.md#local-configuration-inventory) when an integration adds, changes or retires a developer-supplied value. Record where to obtain it, where the local stack reads it, and which component owns it. Keep local setup usable through ignored inputs. Design configuration at entry points so production can supply secrets through its secret store or runtime injection without changing feature logic.

## Adjust investigation depth

Scale the depth of each step within the reasoning effort selected in the client.

- **Clear request, direct evidence, and limited impact.** Use the closest authoritative source, take the direct path, and run a targeted check if making a change. Finish when the requested outcome is verified.
- **Unexpected failure, conflicting evidence, or uncertainty that could change the outcome.** Identify the most plausible explanations and use the smallest check that can distinguish them. Inspect the relevant error, log excerpt, or caller. Expand the investigation only when the result gives you a reason to.
- **Shared interfaces, security boundaries, persistent data, or hard-to-reverse changes.** Think through affected callers, failure modes, and recovery before acting. Verify the consequential behavior through the affected entry point.
- **Uncertainty resolved.** Return to the direct path. Before opening another file, rerunning a check, or polling again, identify what new result could change the next action or the conclusion.

## Reduce token use during implementation

Save tokens in repository reads, tool output, and repeated explanations. Preserve the requested behavior, readable code, error handling, documentation, and verification scope. When a missing detail could change the patch or a check, retrieve it before proceeding.

- **Locate, then read.** Start with an exact symbol, task name, or error string in the likely directory using `rg -n`. Read the enclosing function, recipe, or section in one pass. Expand to callers and tests when they determine behavior. A whole short file is cheaper than repeated overlapping excerpts.
- **Filter bulk data at the source.** Use a parser or SQL query to select the fields, counts, or example rows needed for the decision. For example, to investigate a missing catalog result, extract the matching search fixture case and its expected identity. Keep unrelated cases and database rows out of tool output.
- **Keep verification evidence.** For a noisy build or test, capture its output in a temporary log and preserve the command’s exit status. On success, read the summary. On failure, inspect the failing test or stage, the first relevant error, and surrounding lines. Expand the excerpt when the cause is unclear. A successful filter or a truncated log cannot establish that the check passed.
- **Reuse results while valid.** Review a focused diff after editing. Reopen the surrounding implementation if the diff leaves behavior unclear. Rerun affected checks after a relevant change. At a handoff, retain decisions, paths or symbols, checks and their outcomes, and the next unresolved question so the next session can resume without replaying the transcript.
- **Use Caveman by default in agent chat.** Lead with the result. Use short clauses, drop filler and repeated context, and preserve exact commands, identifiers, numbers, and quoted errors. Report findings or blockers as they arise. Close with the outcome, verification, and remaining limits. Link to evidence unless the user requests the full artifact. Use complete sentences for approvals, irreversible actions, and explanations where compression could obscure meaning. Honor requests for normal prose or a detailed walkthrough. Write readable code and use ordinary project language in comments, documentation, commits, and pull requests. [Caveman methodology](https://github.com/JuliusBrussee/caveman/blob/main/skills/caveman/SKILL.md)

## Waiting for builds and jobs

- When a result gates the current task, use a blocking wait with a bounded timeout. Inspect the exit status and relevant output, and diagnose actionable failures.
- When asked to start a long job that can run independently after the turn ends, confirm it started, report its job ID and status command, state what remains to verify, and end the turn. For a catalog refresh, verify publication later by checking the active generation in the target database.
- For a routine status request, check the current state once and report it. If the job is still running and the evidence is consistent, end the turn. Investigate further if the job fails or the evidence conflicts.
- When asked to monitor through completion, use bounded waits or sparse status checks. Report meaningful changes and verify the requested outcome before ending the turn.
