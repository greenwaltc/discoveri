# Design patterns

Prefer an established design pattern when its intent matches a concrete need in the code. Choose the smallest implementation that clarifies who owns state, what varies independently, or how callers use a boundary. Reuse the project's existing abstractions and the language or framework primitives that already express the pattern. A callable can implement Strategy, a Python generator can implement Iterator, and Flutter's `Listenable` can implement Observer.

Wire service dependencies at the entry point and make resource ownership explicit. Prefer composition for independently varying behavior. When a pattern introduces an interface, test the behavior callers rely on, including error handling and cleanup where applicable. Name modules and types for the work they do in Discoveri. [Code design and configuration](design-and-configuration.md) · [Architecture and decomposition](architecture.md)

## Object creation

| Pattern | Prefer it when |
|---|---|
| Singleton | One instance per application scope is a real invariant. Create it at the entry point, inject it into consumers, and name the owner responsible for disposal. |
| Prototype | A configured instance provides the starting point for variants. Copy the fields that vary, make shared state immutable, and document the ownership of any copied mutable state. |
| Abstract Factory | A backend or platform choice creates a family of collaborators that must work together. Select the family at the entry point and expose the interfaces its consumers need. |
| Factory Method | A stable workflow needs a subtype to choose the object it creates. Keep the hook narrow and define the returned object's contract and ownership. For standalone construction, use the existing factory guidance. |
| Builder | Construction spans several steps or has interdependent options. Validate the completed configuration before exposing the object. |
| Object Pool | Acquiring a scarce or expensive resource has a measured cost and instances can be safely reused. Prefer an existing bounded pool that defines acquisition, return, reset and disposal. |

## Structure and composition

| Pattern | Prefer it when |
|---|---|
| Adapter | An external interface or representation differs from the one a consumer needs. Translate at the boundary and preserve ordering, empty results and failures. |
| Bridge | Two dimensions of a feature vary independently and each has concrete implementations. Put each dimension behind its own boundary and assemble them with composition. |
| Facade | Callers need a stable, task-oriented entry point into a subsystem. Surface the outcomes and errors callers need to act on. |
| Proxy | Access to an object needs lazy initialization, remote forwarding or access control through the same contract. Make any added latency and failure modes visible. |
| Composite | A hierarchy contains leaves and groups that callers should use through the same operations. Define how groups combine the outcomes of their children. |
| Decorator | An optional behavior such as tracing wraps an operation without changing the interface. Make wrapper order explicit when it affects results or failures. |
| Flyweight | Many instances repeat the same immutable data and sharing it would measurably reduce memory use. Keep each instance's changing context with its owner. |
| Private Class Data | Related fields need restricted access to preserve invariants across operations. Group them in a private data object and expose only the reads and updates that preserve those invariants. |

The Supabase adapter translates RPC responses at the Flutter data boundary. The search screen consumes the repository interface. [Supabase adapter](../../apps/client/lib/data/supabase_search_repository.dart) · [Repository interface](../../apps/client/lib/data/search_repository.dart)

## Behavior and coordination

| Pattern | Prefer it when |
|---|---|
| Chain of Responsibility | An ordered set of handlers can each handle a request or pass it on. Define the handler order and the outcome when the chain is exhausted. |
| Iterator | Callers need to traverse a collection or stream through a common interface. Use native iterables or generators and document ordering and resource ownership. |
| Mediator | Several collaborators need coordination that has a clear owner. Keep the shared interaction in the mediator and each collaborator's own policy with that collaborator. |
| State | An object's behavior varies substantially with its state. Put state-specific behavior behind common operations and keep legal transitions with the state owner. |
| Command | A request needs to be queued, scheduled or replayed separately from its execution. Define the inputs and result, and specify idempotency for commands that may run again. |
| Interpreter | The app needs to evaluate a small, stable grammar. Define the grammar and keep parsing, validation and evaluation explicit. |
| Memento | Undo or recovery needs a snapshot of state. Have the state owner capture and validate the snapshot, including compatibility when snapshots outlive the process. |
| Null Object | An optional collaborator has a well-defined neutral behavior. Use that behavior for genuine absence and preserve a distinct error path for failures. |
| Strategy | A policy or algorithm varies independently of its callers. Pass it as a callable or small interface and verify that each implementation honors the same contract. |
| Observer | Independent consumers need to react to state changes. Define when notifications occur and let the owner manage subscriptions and disposal. |
| Visitor | A stable set of types supports several operations that evolve independently. Give each operation a visitor that dispatches on the visited type and handles every supported variant. |
| Template Method | An inherited workflow has a fixed sequence and a few well-defined steps that vary by subtype. Keep sequencing and shared invariants in the base implementation and define each hook's contract. |

The Flutter selection controller uses Observer through `ChangeNotifier`. The import worker uses a Python generator to project track rows as they are read. [Selection controller](../../apps/client/lib/features/search/selection_controller.dart) · [Track projection](../../services/catalog-relational-worker/src/catalog_relational_worker/scratch.py)

## Related patterns

| Pattern | Prefer it when |
|---|---|
| Dependency Injection | A class or function relies on a service, clock or policy whose construction or lifetime belongs to the caller. Wire the concrete dependencies at the entry point. |
| Repository | Domain code needs a stable data access contract while storage or transport evolves independently. Define it in terms of the consumer's operations and domain values. |
| Value Object | A domain value has validation rules and equality by content. Model it as immutable and validate its invariants on construction. |
| Specification | Eligibility rules need to be combined or reused in several places. Express each rule as a named predicate with clear inputs and keep the policy with its owner. |
