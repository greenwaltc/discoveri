# Discoveri Flutter client

Discoveri submits a catalog search when you choose **Search** or use the keyboard Search action. It combines artists, albums and songs into one list, opens each item in Spotify, and keeps selections across searches.

Flutter uses `SearchRepository` throughout the search screen. The app entry point injects a proxy with the Spotify adapter and a text ranker. Widget tests inject their own repository or use fake HTTP through the same proxy. [Client plan](../../project_plan/flutter-client.md) · [Search plan](../../project_plan/search.md)

## Run and check

Install the Flutter version pinned in [.fvmrc](.fvmrc). Put it on PATH, set `FLUTTER_SDK`, or use FVM in this directory. For live search, create `.local/spotify-flutter.json` at the repository root with the development app’s credentials. The research collector uses the same pair of values. [Local configuration inventory](../../project_plan/local-development.md#local-configuration-inventory)

```json
{
  "SPOTIFY_CLIENT_ID": "<development app client ID>",
  "SPOTIFY_CLIENT_SECRET": "<development app client secret>"
}
```

Both values are required for live search. The launchers read that file for Flutter runs and builds. Set `DISCOVERI_SPOTIFY_DEFINES` to override its path. Relative paths resolve from the repository root. An explicit Flutter `--dart-define-from-file` takes precedence. An optional `DEPLOYMENT_ENVIRONMENT` value in the same file controls the environment field in structured logs and defaults to `development`. All values take effect when the app is next compiled. With absent credentials, the app opens and submitting a query shows the setup error.

From the repository root:

```sh
task client:setup
task dev:warm-start
task dev:check
```

Try submitting `Depeche Mode`, `Violator` or `Radiohead`. The checks use synthetic responses and run without credentials. Use the [Android guide](guides/android-device.md) or [iPhone guide](guides/ios-device.md) for device selection.

## Selection inference preview

Add `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` to the same local Flutter defines file used for Spotify. Use the API base URL from `task supabase:status`, substituting `10.0.2.2` for the loopback host on the standard Android emulator. The preview accepts an HTTPS URL or local HTTP on `localhost`, `127.0.0.1`, `::1` or `10.0.2.2`, and requires a key beginning with `sb_publishable_`. Recompile a debug build to apply the values. When the public settings are missing or invalid, the selection sheet opens without the **Recommend music** action.

**Recommend music** opens the selected bucket for recommendation. Enter an optional musical direction and choose **Get recommendations**. The function receives up to 20 items with their available types, names, subtypes, performer and writing credits, and release years. The result dialog shows ranked suggestions, match strengths and listening cues. [Local function setup](../../supabase/README.md#preview-selection-inference) · [Inference contract](../../contracts/selection-inference/README.md)

## Release builds

```sh
task client:build:web
FLUTTER_TARGET=apk task client:build
FLUTTER_TARGET=ios task client:build -- --no-codesign
```

The web build lands in `apps/client/build/web`. The native release task also supports `appbundle` and `ipa`. A build with the local credentials embeds them where a recipient can recover them. Use those artifacts for local development. Keep the JSON under the ignored `.local/` directory and use dummy credentials when checking packaging. [Credential migration plan](../../project_plan/spotify-credential-migration.md)
