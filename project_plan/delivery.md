# Build and delivery

Use the pinned Flutter toolchain to build the Spotify-backed prototype for web, Android and iOS. Configured artifacts embed the development app’s credentials and are for local use. `task client:build:web` produces static web files and `FLUTTER_TARGET` selects a native artifact for `task client:build`. Apply signing and verification through the platform tools. [Build commands](../apps/client/README.md#release-builds)

Move credential exchange to the service before distributing a build that needs private app credentials. The Elasticsearch path has its own pilot qualification. [Credential migration](spotify-credential-migration.md) [Elasticsearch roadmap](elasticsearch-roadmap.md#6-qualify-the-full-catalog-for-a-pilot)
