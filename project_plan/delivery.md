# Build and delivery

Build the MusicBrainz prototype for web, Android and iOS with pinned Flutter. Configured artifacts embed the destination Supabase project URL and its public client key. `task client:build:web` produces static web files and `FLUTTER_TARGET` selects a native artifact for `task client:build`. Apply signing and verification through the platform tools. [Build commands](../apps/client/README.md#release-builds)

Put private credential exchange behind a service before distributing a dependent build. [Elasticsearch pilot qualification](elasticsearch-roadmap.md#6-qualify-the-full-catalog-for-a-pilot)
