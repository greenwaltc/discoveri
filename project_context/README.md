# Discoveri project context

Use this directory to carry project knowledge between chats. [AGENTS.md](../AGENTS.md) points agents here from the repository root.

| Source | What to look for |
|---|---|
| [Current status](STATUS.md) | The latest milestone, verification evidence, open choices, and where to resume |
| [Decision records](decisions/README.md) | Significant choices, their rationale, tradeoffs, and what would justify changing them |
| [Project plan](../project_plan/README.md) | Intended product behavior, component boundaries, and build order |
| [Development standards](../standards/README.md) | Engineering and verification conventions for each component |
| Code, contracts, tests, and Git history | What is implemented and the revisions that changed it |

For a fresh chat, read the current status, inspect the working tree, and follow the links for the component in scope. Treat a planned capability as verified only when the relevant code and evidence support it. If a record and implementation disagree, identify the discrepancy and use the latest agreed direction to resolve it.

Update the status at meaningful handoffs. Record the observed outcome, how it was checked, and anything that changes how work should resume. Keep it short and replace stale status. Record durable changes in the [decision records](decisions/README.md), with links to code, tests, or commits when available.
