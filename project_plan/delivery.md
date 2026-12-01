# Build and delivery

Use the pinned Flutter toolchain to build the mock-backed client for web, Android, and iOS. `task client:build:web` produces static web files and `FLUTTER_TARGET` selects a native artifact for `task client:build`. Apply signing and verification through the platform tools. [Build commands](../apps/client/README.md#release-builds)

Future search delivery will qualify the full Elasticsearch index and its refresh and recovery process before a pilot. [Elasticsearch roadmap](elasticsearch-roadmap.md#6-qualify-the-full-catalog-for-a-pilot)
