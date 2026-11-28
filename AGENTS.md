# Discoveri agent instructions

- Start with the [project context](project_context/README.md) and [current status](project_context/STATUS.md). Check the working tree and relevant code before relying on the recorded status.
- Read the affected component's [project plan](project_plan/README.md), [development standards](standards/README.md), and any linked [decision records](project_context/decisions/README.md). Check the contracts and tests at the boundary you are changing.
- When an agreed change alters a durable decision, add a decision record and update the affected plan, contract, and standards as applicable. Link replaced decisions to their successors so the earlier rationale remains traceable.
- Update the status when a milestone, blocker, or verification result changes what the next chat needs to know. Keep routine work in Git and keep credentials outside the repository.
- Maintain the root [Taskfile](Taskfile.yml) as development and deployment workflows evolve. Create or update tasks for supported workflows, and trim or remove tasks that have become redundant or obsolete.
- For every change, check which composed Taskfile workflows it affects, including cold start, warm start, shutdown, and cleanup. Trace shared child tasks and update affected recipes and documentation in the same change. Verify the changed behavior through the affected workflow entry points. [Composed workflow standard](standards/platform/local-and-images.md#maintain-composed-workflows)
- Review each project README when work changes its context. Update setup instructions, commands, links, and descriptions to match the current project, and trim stale or redundant content.
