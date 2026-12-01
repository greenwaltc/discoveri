# Architecture and decomposition

Organize code around decisions that change independently. Discoveri has two execution paths. A search reads prepared documents in one published generation. An import builds a private candidate that becomes visible at publication. Keep the search path available while a snapshot downloads, a worker restarts or MusicBrainz is offline.

| Decision | Owner | Stable boundary |
|---|---|---|
| Which edit may update the screen | Flutter search state | Widgets render state and send user actions |
| How public results reach Dart | Supabase repository adapter | Typed, globally ordered hits |
| How entities match and rank | Search SQL | Versioned RPC and generation-scoped document builder |
| Which generation is visible | Catalog SQL | Validated publish, rollback and expiry operations |
| How source records enter a candidate | Python worker | Manifest, typed batches and run outcome |
| Which cloud resources exist | Pulumi | Environment and identity references |
| Which application version runs | GitOps manifests | Rendered overlay and image digests |

**Single responsibility.** Give a module one decision to own and a name that explains it. A debounce change belongs in client state, a ranking change in SQL, and a scheduling change in a CronJob. Split a module when these decisions become coupled. Keep closely related invariants together, such as switching the active pointer and recording publication success in the same transaction.

**Open/closed principle.** At a known point of variation, add an implementation behind the existing contract. For example, the widget-test repository and the Supabase repository both satisfy the same Dart interface. A new snapshot entity reader can emit typed records into the existing validation and publication flow. Test both implementations against the same observable behavior. A genuinely new public meaning calls for an explicit contract change.

**Dependency inversion and interface segregation.** Define the operations in terms of what their consumer needs. The search screen needs one search method. The import coordinator needs candidate writes and publication. Give neither consumer a general database client as its interface. Wire SDK clients, credentials, clocks and concrete adapters at the entry point. Keep pure decisions such as subset selection independently callable.

**Substitution.** An adapter or fake must preserve ordering, empty results and failure semantics. An empty result means the search succeeded. A transport failure enters the retryable error path. A fake that returns an empty result for a failure would hide a defect in the UI.

**Keep one owner for each rule.** Share examples across languages and keep the executable rule with the component that enforces it. The server bounds the query and result count for every caller. Flutter also checks short input for responsiveness. Import and query preparation use the same SQL normalization definition. Keep display values intact across both paths.

**Choose the smallest boundary that fits.** Start with functions for transformations, a module for related rules and an adapter for an actual external dependency. Extract reusable code when callers share semantics, failure handling and a reason to change. For changes involving public compatibility, data ownership or a new service, record the evidence, alternatives and recovery implications alongside the decision.

**Future backends.** Consider Typesense when representative measurements show a search-quality or capacity need. Build its index from the published catalog and prove equivalent repository behavior and safe key scoping. Consider a Go API when concrete requirements such as private aggregation or per-user quotas justify owning a service. Introduce language, deployment and testing standards for either addition when that decision is made.

Review a boundary by tracing one success and one failure through its callers. Each step should identify who makes the decision, which data crosses the interface and how an existing consumer continues to work. [Ports and adapters](https://alistair.cockburn.us/hexagonal-architecture/)

Use the [code design and configuration standard](design-and-configuration.md) when choosing how to construct, compose and configure these components.
