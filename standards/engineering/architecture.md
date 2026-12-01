# Architecture and decomposition

Organize code around decisions that change independently. Flutter owns interaction, selection, and result rendering. `SearchRepository` defines the data interface the screen needs. The composition entry point wires a concrete repository and widgets consume typed results.

Keep catalog extraction and future indexing separate from the client. Use module boundaries for transport, presentation, and data lifecycles so each can change independently. [Design patterns](design-patterns.md) · [Project map](../../project_plan/README.md)
