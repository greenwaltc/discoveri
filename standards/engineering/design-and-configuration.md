# Code design and application configuration

## Choose a unit of responsibility

Apply the **single responsibility principle** to decisions. A unit should have one reason to change. For example, a change to MusicBrainz archive handling belongs in the reader, a change to eligibility belongs in catalog selection, and a change to publication belongs in the worker’s publication coordinator. Keep steps together when they enforce a single invariant, such as switching the active generation and recording the switch in one transaction. In review, name the decision each unit owns and trace one failure across its boundary. [Component ownership](architecture.md)

| Design choice | Rule for Discoveri |
|---|---|
| Composition | Assemble behavior from collaborators with explicit inputs. A search page takes a repository and a link-opening function. Each can change independently. |
| Dependency injection | Create platform and service adapters at the application or command entry point. Pass long-lived dependencies through constructors and operation-specific inputs through function parameters. Give the creator responsibility for closing owned connections, clients and files, or document an ownership transfer. A process-lifetime dependency can live at the entry point. |
| Abstraction | Describe the operations the consumer needs. A function suffices for opening a URI or reading an archive. Use a small interface or protocol when a meaningful contract spans operations or implementations. Keep pure transformations directly callable. |
| Inheritance | Extend a class for a genuine subtype or a documented framework lifecycle, such as Flutter’s State. Every subtype must accept the base contract’s valid inputs and preserve its outputs, failure semantics and invariants. Prefer composition for shared implementation. Use a mixin only for a cohesive behavior whose state and lifecycle requirements are explicit. |
| Factory methods | Use ordinary constructors for straightforward initialization. Use a named constructor, Python class method or standalone factory when parsing external data, selecting an implementation, or managing creation or reuse. Make inputs and failure behavior explicit. Inject a factory when a consumer needs a fresh resource per operation. Specify who releases the resulting resource. Use an overridable factory method only when a stable workflow genuinely delegates creation to subtypes. A callable factory is sufficient when creation varies independently. |
| Encapsulation | Keep mutable state with the unit that enforces its invariants. Expose operations or immutable values. Introduce an extension point when there is a real alternative, external dependency or lifecycle need. |
| State lifetime | Give independently changing state separate owners. Keep short-lived request state separate from session state shared by multiple views. Use domain identifiers across refreshes and dispose owned state at the boundary that created it. |

Review substitutions with the same observable examples. A repository fake must preserve the distinction between an empty response and a failed request. A factory that reads ambient state inside business logic makes the dependency harder to replace. [Flutter architecture recommendations](https://docs.flutter.dev/app-architecture/recommendations) · [Effective Dart design](https://dart.dev/effective-dart/design) · [Dart constructors](https://dart.dev/language/constructors)

Prefer a design pattern when it addresses the specific point of variation or coordination you identified. Keep the implementation proportional to that need. [Design patterns](design-patterns.md)

## Name things for the work they do

Choose names that tell a reader what an object represents or what an operation does at its point of use. Apply this to types, interfaces, files, functions, fields, parameters, constants, and local variables. Use domain terms consistently and follow the language’s casing conventions.

- Name types for their responsibility and routines for their action. Use `SelectionInferenceService` for the API-backed capability and `analyzeSelection` for the operation. Name the adapter for the external system it calls when that distinction matters, as in `SupabaseSelectionInferenceService`.
- Name values for their content, state, or units. Prefer `releaseYear`, `writerNames`, `selectionSnapshot`, and `requestTimeoutMs` where the distinction matters. Use predicates that read as conditions, such as `isAnalyzing`. Short local names can work when their meaning is clear from the immediate expression.
- Make names agree across declarations, call sites, tests, and docs. Review naming in each changed path. For published fields, environment variables, and routes, preserve the existing spelling unless the change intentionally revises the contract.

## Decide where a value belongs

**Do not hard-code deployment values in application logic.** Hosts, credentials, deployment paths and settings an operator needs to tune enter through the component’s documented configuration boundary. Give shared product rules and implementation defaults a single owner and a descriptive name with units. Keep protocol identifiers, migration history, framework conventions, individual layout literals and deterministic fixture expectations beside the code or data that defines their meaning. A test can assert a literal contract limit independently so changing the implementation cannot silently change the expectation.

| Example | Owner |
|---|---|
| RPC name, accepted query length and response fields | Versioned search contract. Each implementation enforces its boundary and uses the shared examples to verify compatibility. |
| Catalog publication and rollback rules | Catalog SQL and migrations. Change deployed behavior through a new migration. |
| Expected MBIDs, search titles and outcomes | Test fixtures. For disposable integration services, allow the runner to select host ports. |

## Load, validate and operate configuration

1. Document each setting in the component README with its source, units, defaults or required status, valid values, precedence and when a change takes effect. Update the local configuration inventory when developers must obtain, provide, or rotate a value. Keep configuration scoped to its consuming component. [Local configuration inventory](../../project_plan/local-development.md#local-configuration-inventory)
2. Read external strings at startup. Parse once, validate ranges and related settings together, then pass typed values to consumers. Reject invalid or partial operator settings with an actionable diagnostic before side effects. Document intentional degraded modes, such as the Flutter shell with search unavailable.
3. Give each secret a single configuration boundary at the entry point of the component that consumes it. Local files can supply development values. In production, let the runtime inject secrets from its secret store under the component’s configuration contract. Mobile and web builds expose embedded values to users. Keep any credentials embedded for the local prototype in local builds and move the associated call to a server boundary before distributing a client that requires those credentials to stay private. Omit secrets from source, command arguments, object representations, logs and error messages.
4. Verify the normal entry point with defaults and an override. Exercise missing or invalid input and confirm failure leaves previously published data intact. Use injected collaborators or a local fixture for unit tests and run a separate integration check against the real adapter.
