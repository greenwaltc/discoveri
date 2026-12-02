# Move Spotify credentials out of Flutter

## Assumptions for Cameron to review

1. This is a future implementation guide. The [Flutter prototype](spotify-search-implementation.md) makes direct requests with embedded app credentials. Begin this migration when a distributed build needs to keep the app secret private.
2. Search remains an app-only catalog feature. A Discoveri service will hold the Spotify credentials and forward catalog searches. Flutter will receive search data and keep its existing provider mapping, proxy and text ranker. Introducing listener accounts would warrant a separate decision about Spotify’s PKCE flow. [Spotify authorization flows](https://developer.spotify.com/documentation/web-api/concepts/authorization)
3. The target host and access policy depend on the deployment audience. Use the project’s accepted infrastructure and an environment-specific secret store. Local development should use the same service contract with locally injected secrets and a configurable base URL. The migration includes rotation of every secret embedded in a distributed client. Old direct-search builds using those credentials will need an update.

## Migration checkpoints

Update each row with status, paths or revision, last successful check, blockers and next action. Resume at the first unfinished row after verifying its evidence against the current tree. Record deployment and rotation evidence without secret values.

| Checkpoint | Status | Exit evidence / next action |
|---|---|---|
| 1. Service contract | Pending | Agree on caller access, quota controls and deployment target. Test the contract locally. |
| 2. Server-side credentials | Pending | Verify upstream token lifecycle, search, sanitized errors and logs. |
| 3. Flutter cutover | Pending | Run identical client interaction and ranking checks through the service with no Spotify credentials supplied to Flutter. |
| 4. Distribution and rotation | Pending | Record authorized rollout, credential replacement, artifact inspection and retirement of direct builds. |

### 1. Define one bounded endpoint

Expose a single catalog search operation, for example `POST /v1/catalog/search` with JSON `{"query":"night signals"}`. The server validates the reviewed Unicode length bounds and fixes the upstream host, path, market, kinds and limit. Return the three search buckets consumed by the existing Flutter decoder, or a documented equivalent with an adapter test. Return sanitized error categories and retry timing. A successful empty result retains its own shape. Raw upstream errors, arbitrary upstream URLs and Spotify access tokens stay behind the service boundary.

Decide how the intended audience accesses the endpoint and how to bound aggregate usage of Spotify’s shared quota. For a private pilot, scope access to that pilot. If web and API origins differ, configure the intended origins and test preflight from the actual web client. CORS governs browser access and cannot establish caller identity. Define a local service start/stop workflow and verify it alongside the normal Flutter launch. [Local workflow standard](../standards/platform/local-and-images.md) · [Cloud standard](../standards/platform/cloud.md) · [Spotify quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)

### 2. Move the credential exchange

Provision the service reproducibly. Inject an environment-specific client ID and secret into the running service with least-privilege access. Keep values external to source, images and deployment manifests. Exchange credentials there, cache the token in process until shortly before expiry, and share concurrent refreshes. Send the same bounded Spotify Search request as the prototype. Preserve its timeout, one-time 401 refresh, 429 cooldown and quota error semantics. Confirm a normal result and a representative failure against a fake upstream, then do a live search in the authorized environment. Check HTTP access logs as well as application events for query, body or header leakage. [Client credentials](https://developer.spotify.com/documentation/web-api/tutorials/client-credentials-flow) · [Rate limits](https://developer.spotify.com/documentation/web-api/concepts/rate-limits) · [Logging standard](../standards/quality/logging.md)

### 3. Switch the client and its build configuration

Change the transport inside the Spotify provider to call the Discoveri endpoint. Supply only its public base URL and any separately agreed caller authentication. Remove the token exchange, Spotify credential declarations, local define-file handling for those secrets, and direct-call fallback from the Flutter run/build paths, tests and setup docs. Preserve the independent research collector’s credential configuration if it still needs access.

Run the proxy and widget suite against fixed service responses. Confirm identical mixed order, selection identity, links, submit behavior and error recovery. Build web and native clients from a clean environment with no Spotify credentials. With safe test markers, inspect generated bundles, packaged assets and build logs, and check a browser network trace for calls only to the Discoveri search service during retrieval. Artwork and user-initiated entity links can still reach provider hosts. Verify Android and iOS reach the local or test service through their normal launchers. Update the Taskfile, setup and cleanup guidance together. [Client workflows](../apps/client/README.md) · [Taskfile](../Taskfile.yml)

### 4. Roll out and retire embedded credentials

After authorization for the target environment, enable and smoke-test the service, distribute the service-backed client, and confirm searches through the new version. Plan the cutover for users of older builds. Where possible use separate service credentials so the old app secret can be revoked independently. If the same Spotify app must be reused, coordinate secret rotation with the service secret update and verify it can mint a fresh token immediately afterward.

Revoke or rotate every previously embedded secret even if it was supplied from a gitignored file. Verify the retired credential can no longer obtain a token and the service can still complete a catalog search. Account for tokens already issued until expiry. Remove downloadable old bundles where controlled, retire old build inputs, and update any separately authorized collector that shared the rotated secret. A rollback should target a working service-backed release. Reintroducing the retired secret into a client would expose it again. Record the accepted architecture, verification and outstanding old-client limitations in the [decision index](../project_context/decisions/README.md) and [handoff](../project_context/STATUS.md).
