# GitHub Actions, GHCR and mobile delivery

| Stage | Required evidence and effect |
|---|---|
| Pull request | Format, analyze and test changed components. Validate migrations, render overlays and run the fixture import and public search through `task relational:integration -- --kind`. Keep diagnostics for failures. |
| Passing merge | Build the web and worker images, publish them to GHCR and record the source revision and resulting immutable digests. Use the tested source and lockfiles. Advance the staging overlay automatically. |
| Staging | Argo CD runs the release migration before dependent workloads. Verify a deployed web search over HTTPS, expected fixture or known catalog MBID and correct external link. Record the environment, migration revision and tested digests. |
| Production | Obtain explicit approval for promotion of the tested digests. Update Git, use production runtime configuration and reconcile through Argo CD. Verify health, RPC compatibility and a known result after sync. |

## Workflow and registry conventions

- Group jobs by trust and artifact ownership. Pull-request jobs need read access and disposable credentials. Grant package write only to the publishing job and identity-token permissions only to jobs using federation. Bind release jobs to protected refs and environments. Keep signing secrets inaccessible to untrusted contributions. Pin external actions to reviewed full commit SHAs and review their updates. [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
- Give named steps bounded timeouts and propagate failures. Put shared procedures in project scripts called by both CI and developers. Bind the build to the triggering revision and serialize promotions per environment so an older workflow cannot replace an approved newer release.
- Tag images for human lookup and deploy by digest. Record the GHCR repository, digest and source revision for both images. Retain previously promoted digests through the recovery window and ensure cluster pull credentials have read-only scope where required. [GHCR documentation](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

## Mobile artifacts

Build signed iOS artifacts on macOS with a pinned compatible Flutter/Xcode toolchain and Android artifacts on a compatible pinned SDK/JDK toolchain. Give every upload an identifiable version and build number. Scope signing material to trusted release jobs and clean up temporary keychains or keystores. Record source revision, target Supabase environment, build version and test results.

Distribute initial iOS builds through TestFlight and Android builds through the Play internal testing track. Install the distributed build, search, retry and open an entity on each platform. Keep compatible RPC versions available for installed builds throughout server rollouts and recovery. [Apple TestFlight](https://developer.apple.com/testflight/) · [Google Play internal testing](https://support.google.com/googleplay/android-developer/answer/9845334)

Recover a workload by restoring a known-good digest in Git. Rehearse the previous client against the migrated schema. Use the catalog pointer for data rollback. Apply a reviewed forward migration when a schema fix is needed. A routine app promotion and a weekly catalog refresh run independently. [Recovery and operational evidence](../quality/operations.md)
