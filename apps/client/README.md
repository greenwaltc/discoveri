# Discoveri Flutter client

Flutter uses a bundled `MockSearchRepository` on web, Android, and iOS. Try `Depeche Mode`, `Violator Dep`, or `Radiohead`. Optional artwork and MusicBrainz links use the network when available.

The search controller consumes `SearchRepository` and typed `SearchHit` values. `DiscoveriApp` injects the repository through its constructor, so widget tests and a future search service can supply their own implementation. [Design patterns](../../standards/engineering/design-patterns.md) · [Client plan](../../project_plan/flutter-client.md)

## Run and check

Install the Flutter version pinned in [.fvmrc](.fvmrc). Put it on PATH, set `FLUTTER_SDK`, or use FVM in this directory. From the repository root, run:

```sh
task client:setup
task dev:warm-start
task dev:check
```

Use the [Android guide](guides/android-device.md) or [iPhone guide](guides/ios-device.md) for mobile development.

## Release builds

```sh
task client:build:web
FLUTTER_TARGET=apk task client:build
FLUTTER_TARGET=ios task client:build -- --no-codesign
```

The web build lands in `apps/client/build/web`. The general release task also supports `appbundle` and `ipa` using the normal Flutter signing and platform tooling.
