# Implementation and code review

## Code and dependencies

- Use names from the domain. Distinguish a recording MBID, release-group MBID, generation ID and import run ID even if several use the same storage type. Include units in durations and byte counts.
- Write the normal path in execution order. Validate untyped input at the boundary, use typed values internally and handle expected failures where recovery is possible. Preserve diagnostic context when translating a dependency error. Emit one actionable failure at the owning boundary.
- Prefer explicit parameters and return values. Limit mutable state to its owner, keep resource lifetimes visible and separate computation from network, database and filesystem effects.
- Use the language formatter and project configuration in development and CI. Keep generated files and lockfiles reproducible through a documented command. Keep formatting-only changes separate from behavioral changes when mixing them would obscure review.
- Add a dependency for a concrete capability. Check platform support, maintenance, license, security updates and transitive cost. Pin compatible toolchains, commit application dependency locks and review updates with the same tests as application changes. Track database extension availability on both local and managed Supabase.

## Code comments

- Document a public entry point when callers need to know a precondition, side effect, failure mode or resource lifetime. Use a Python docstring, a Dart `///` comment, or a PostgreSQL `COMMENT ON` for a database interface. Add database comments for applied migrations in a new migration.
- Place an inline comment beside the choice it explains. Give the reason a future edit must preserve, such as why the artist scan runs last or why a retry must use the same snapshot. In tests, explain any deliberately incomplete data or synchronization that makes a failure reproducible.
- Let names, types and assertions describe ordinary operations. Keep setup instructions in the component README and durable rationale in the decision record. Review comments with the code they describe and remove any that have become redundant.

## Python across the worker and Pulumi

Use four-space indentation, `snake_case` for modules, functions and variables, `CapWords` for classes and uppercase names for module constants. Group standard library, third-party and local imports. Annotate boundary functions, generators and resource inputs. Express optional values explicitly and validate external JSON before constructing typed records. Use a context manager for owned resources and catch specific exceptions at the level that can act on them. [PEP 8](https://peps.python.org/pep-0008/) · [PEP 484](https://peps.python.org/pep-0484/)

Declare supported Python versions, direct dependencies and formatter, lint and type-checker configuration in the relevant package's `pyproject.toml`. Choose and pin a consistent toolset when implementing each Python project. Keep the worker and infrastructure independently installable so a provider upgrade cannot change the import image. [Python packaging guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/)

## Change and review

1. Describe one observable outcome and its owner. Use a focused Git commit or pull request that can be reviewed and reverted coherently. Include migrations, contract examples and tests needed for the outcome. [Google engineering practices on small changes](https://google.github.io/eng-practices/review/developer/small-cls.html)
2. State which callers and stored data the change must support, including installed mobile versions. Describe retry, concurrency and partial failure behavior for writes. For a fix, capture the failing case at the lowest layer that reproduces it.
3. Run formatting, static analysis and the relevant component tests. Exercise changed boundaries through the public entry point. Include a rendered overlay, query plan, UI evidence or benchmark when that is what demonstrates correctness.
4. A reviewer checks ownership, compatibility, least privilege, error paths and whether the change can be operated and recovered. Resolve differences that affect a public contract in its examples and tests before merge. Update the owning development guide if a contributor's commands or prerequisites change.

## Evaluating changes to agent instructions

When evaluating a routing change, run the same representative task in two fresh sessions against the same starting revision, with the same model, reasoning effort, tools, and acceptance criteria. Give one session the previous instructions and the other the proposed instructions. For a broader trial, include a small documentation edit and a change that crosses a component boundary.

Compare total input tokens across all calls, cached input tokens and actual credits where reported, elapsed time, and corrections needed to meet the same acceptance criteria. A long file read can contribute input on subsequent calls while its text remains in context. File counts alone miss that effect, and time spent compiling or waiting can dominate elapsed time. Report unavailable usage figures as unknown. Use this comparison when evaluating the instructions themselves.
