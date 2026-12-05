# Discoveri Flutter client

Discoveri submits a catalog search when you choose **Search** or use the keyboard Search action. It combines artists, albums and songs into one list, opens each item’s MusicBrainz page, and keeps selections across searches.

Flutter uses `SearchRepository` throughout the search screen. The app entry point injects the Supabase search repository. Flutter keeps the order and identity returned by the RPC. Widget tests can supply a repository or exercise the normal adapter with fake HTTP. [Client plan](../../project_plan/flutter-client.md) · [Search plan](../../project_plan/search.md)

## Run and check

Install the Flutter version pinned in [.fvmrc](.fvmrc). Put it on PATH, set `FLUTTER_SDK`, or use FVM in this directory. Run `task dev:cold-start` from the repository root. Cold start creates the local settings file if there is no existing config file, file override, or complete Supabase environment configuration. [Local configuration inventory](../../project_plan/local-development.md#local-configuration-inventory)

```json
{
  "SUPABASE_URL": "http://127.0.0.1:54321",
  "SUPABASE_PUBLISHABLE_KEY": "<local public key beginning sb_publishable_>"
}
```

For Flutter runs and builds, exported `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and `DEPLOYMENT_ENVIRONMENT` take precedence over file values. Unset and empty variables fall back to the selected file. Supply both Supabase values when switching projects. `DEPLOYMENT_ENVIRONMENT` defaults to `development` and labels structured logs.

The default file is `.local/supabase-flutter.json`. Set `DISCOVERI_SUPABASE_DEFINES` to choose another file relative to the repository root, or pass an explicit Flutter `--dart-define-from-file`. An individual `--dart-define` is a final command-line override. Builds embed these public settings at compile time. With absent public settings, the app opens and submitting a query shows the setup error.

For repeat launches against the regular local project, run the following from the repository root.

```sh
task supabase:start
task dev:warm-start
task dev:check
```

Try submitting `Depeche Mode`, `Violator` or `Radiohead`. The checks use synthetic responses and run without credentials. Use the [Android guide](guides/android-device.md) or [iPhone guide](guides/ios-device.md) for device selection.

### Live canonical search smoke test

From the repository root, start a fresh disposable fixture with `task search:canonical:integration -- --preview-dir .local/canonical-smoke`. Keep that terminal open. The task writes `flutter.json` for desktop or iOS and `android.json` for the standard Android emulator. In a second terminal run the Flutter integration test with the selected device and the absolute path to its config file.

```sh
mise exec -- python scripts/dev/flutter_sdk.py flutter test integration_test/canonical_search_test.dart -d DEVICE_ID --dart-define-from-file=ABSOLUTE_CONFIG_PATH
```

For a manual smoke test, leave `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` unset so the launcher uses the fixture file. Launch Chrome with `DISCOVERI_SUPABASE_DEFINES=.local/canonical-smoke/flutter.json` or the Android emulator with `DISCOVERI_SUPABASE_DEFINES=.local/canonical-smoke/android.json`. Submit `Bridge Live` and select the returned `Studio Anchor`. Clear the search and submit `Studio Anchor`. The row should still be selected and the count should be one. Press Enter in the fixture terminal to stop its database.

To try the same flow with real MusicBrainz data, start the [real catalog rehearsal](../../docs/runbooks/relational-catalog-refresh.md#rehearse-with-a-real-catalog-subset) with `--preview`. Point `DISCOVERI_SUPABASE_DEFINES` at the `flutter.json` it writes. Search for `Portishead Biscuit`, select Portishead’s `Biscuit`, then clear and search for `Biscuit Portishead`. The Portishead row should still be selected with a count of one.

## Selection inference preview

The debug inference preview reuses the search project settings. Use the API base URL from `task supabase:status`, substituting `10.0.2.2` for the loopback host on the standard Android emulator. The preview accepts an HTTPS URL or local HTTP on `localhost`, `127.0.0.1`, `::1` or `10.0.2.2`, and requires a key beginning with `sb_publishable_`. Recompile a debug build to apply the values. When the public settings are missing or invalid, the selection sheet opens without the **Recommend music** action.

**Recommend music** opens the selected bucket for recommendation. Enter an optional musical direction and choose **Get recommendations**. The function receives up to 20 items with their available types, names, subtypes, performer and writing credits, and release years. The result dialog shows ranked suggestions, match strengths and listening cues. [Local function setup](../../supabase/README.md#preview-selection-inference) · [Inference contract](../../contracts/selection-inference/README.md)

## Release builds

```sh
task client:build:web
FLUTTER_TARGET=apk task client:build
FLUTTER_TARGET=ios task client:build -- --no-codesign
```

The web build lands in `apps/client/build/web`. The native release task also supports `appbundle` and `ipa`. A configured build embeds the URL and public client key. Put only public client settings in the Flutter defines file. Keep the file under the ignored `.local/` directory.
