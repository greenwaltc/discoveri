# Discoveri client

Discoveri searches songs, albums, EPs and artists through Supabase. Focusing the field fades the intro and pins the field to the top. Clearing the query restores the intro. The list shows up to 15 globally ranked matches from `search_catalog_v2`, with the entity type in each row’s subtitle. Song and album rows share the same cover when their artwork refers to the same release group. Older song results can use an edition cover. Artist rows and missing covers show an icon.

The results list and selection sheet use the same two-line title renderer. If a recording title overflows, the renderer keeps its source “Live” or “Remix” words visible and exposes the full title to assistive technology.

Tap a row to open its MusicBrainz page. Use the plus to add an item and the checkmark to remove it. **Selected** opens the list in the order you added items. Use the remove control on a row or **Remove all** at the bottom of the sheet. The selection survives new searches and clearing the query. It resets on a fresh app launch.

Configured debug builds offer **Analyze selection** in the selection sheet. It sends a snapshot of up to 20 items through Supabase and displays a short model-generated summary of possible musical connections. The preview works without signing in. [Local inference setup](../../supabase/README.md#preview-selection-inference)

Use **Flutter 3.50.0** with its bundled **Dart 3.14.0**. Extract the SDK to `.local/flutter/` at the repository root, or run `fvm use 3.50.0` in `apps/client/` to create FVM's local SDK link. For a manual installation elsewhere, set `FLUTTER_SDK` to the SDK directory that contains `bin/`. [Flutter SDK archive](https://docs.flutter.dev/install/archive) · [FVM project SDK setup](https://fvm.app/documentation/guides/android-studio)

Client tasks check the version in [`.fvmrc`](.fvmrc) before running Flutter or Dart. They look for `FLUTTER_SDK`, the project's FVM link, the repository's `.local/flutter/` installation, then Flutter on PATH, in that order. Each uses Dart from the same SDK. Install the pinned Task CLI as part of the [project toolchain setup](../../project_plan/local-development.md#install-the-project-clis).

```sh
task client:doctor
task dev:cold-start
```

Run these from the repository root. Use `task dev:warm-start` for later sessions with the same dependencies. Use `task dev:check` for verification and `task client:format` to apply formatting. [Local development workflows](../../project_plan/local-development.md#local-development-workflows)

The web and virtual mobile run tasks read the API URL and publishable key from local `discoveri` Supabase. They use the host loopback address on Chrome and iOS Simulator and `10.0.2.2` on Android emulators. Try `Kid A` against the seed or the active MusicBrainz import. [Local Supabase setup](../../supabase/README.md)

To run against another Supabase project, export both `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in your shell before running Task. Direct Flutter launches can pass those same names with `--dart-define`. Use a publishable key and an HTTPS project URL for nonlocal projects.

## Build by environment

Run the release tasks from the repository root. Export the public Supabase settings for your target environment or fill them in under `config/`. The checked-in profiles have empty defaults so each checkout or CI environment can supply its own project. Before distributing the updated client, apply the search migrations and verify anonymous `search_catalog_v2` results against the target catalog. [Search rollout](../../project_plan/search.md#public-contract)

For example, build an Android app bundle against staging.

```sh
export SUPABASE_URL='https://your-staging-project.supabase.co'
export SUPABASE_PUBLISHABLE_KEY='sb_publishable_REPLACE_ME'
APP_ENV=staging FLUTTER_TARGET=appbundle task client:build
```

For a production iOS archive, supply the production project's URL and key, then run `APP_ENV=prod FLUTTER_TARGET=ipa task client:build`. In CI, set the same variables on the build job for the target environment.

| Variable | Accepted values and default |
|---|---|
| `APP_ENV` | `dev` (default), `staging` or `prod`. Selects `config/<environment>.json`. |
| `FLUTTER_TARGET` | `web` (default), `apk`, `appbundle`, `ios` or `ipa`. The `client:build:web` task always builds web. |
| `SUPABASE_URL` | HTTPS project base URL without `/rest/v1`. Defaults to the selected profile's value. |
| `SUPABASE_PUBLISHABLE_KEY` | The same project's public `sb_publishable_…` key. Defaults to the selected profile's value. |

Exported Supabase variables override the profile independently, including explicit empty values. The resolved pair must be complete when supplied. Use only public client settings. Forward target-specific Flutter options after `--`, such as `--base-href=/discoveri/` for web or `--no-codesign` for an unsigned `ios` build. The task manages Dart defines and the web output path.

- **Web** writes `apps/client/build/web/` and puts the resolved pair in `config.json` beside `index.html`. With both values empty, the file is `{}` and the bundle can be promoted to any environment. Supply the target pair in that file at deployment, use a cache policy that revalidates, and reload the page to pick up changes. Missing or invalid runtime settings leave search unavailable.
- **Android and iOS** require the pair during the build. Flutter embeds it as Dart defines, so switching projects requires a rebuild. Android needs the Android SDK and iOS needs Xcode on macOS. The platform projects control app identifiers and signing. Android currently uses debug signing. Set up release signing before distribution.

## Choose a mobile device

For setup, pairing and a first search on a phone, follow the [physical Android guide](guides/android-device.md) or the [physical iPhone guide](guides/ios-device.md).

### Run an emulator or simulator

Install an AVD with Android Studio or an iOS simulator runtime and device with Xcode. Android tools are resolved from `ANDROID_HOME`, `ANDROID_SDK_ROOT`, PATH, or the default macOS Android SDK directory. iOS uses the selected Xcode on macOS.

If the simulator boots but Xcode rejects it as a build destination, install the platform component named by Xcode in **Settings → Components**, then rerun `client:doctor`.

If Android reports `INSTALL_FAILED_INSUFFICIENT_STORAGE`, choose an AVD with more free internal storage or free space on that AVD in Android Studio.

```sh
task client:mobile:list PLATFORM=android
task client:mobile:list PLATFORM=ios

task dev:warm-start PLATFORM=android DEVICE=Pixel_7
task dev:warm-start PLATFORM=ios DEVICE=YOUR_SIMULATOR_UDID
```

Copy the exact AVD name, simulator UDID, or physical device ID from the list. The launcher boots virtual devices as needed and attaches Flutter for hot reload. Press `q` in the Flutter terminal to quit the session.

### Use a hosted Supabase project on a phone

Pass both public settings as Task arguments or export them in your shell. Use the project's HTTPS base URL without `/rest/v1`. Supplying these settings skips local Supabase discovery and the device tunnel or proxy.

```sh
task client:run:mobile PLATFORM=android DEVICE='YOUR_ANDROID_ID' \
  SUPABASE_URL='https://your-project.supabase.co' \
  SUPABASE_PUBLISHABLE_KEY='sb_publishable_REPLACE_ME'
```

For iPhone, set `PLATFORM=ios` and use its listed device ID.

### Manage the app and virtual devices

| Task | Effect on the selected device |
|---|---|
| `client:mobile:boot` | Start an emulator or simulator and wait until it is ready |
| `client:mobile:close` | Terminate Discoveri on a physical or virtual device |
| `client:mobile:clean` | Uninstall Discoveri and delete its app data on a physical or virtual device |
| `client:mobile:shutdown` | Stop an emulator or simulator and retain its data |

Supply the same `PLATFORM` and `DEVICE` to these tasks. Close and clean target `com.example.discoveri` by default. If your Xcode signing setup uses a different bundle ID, pass `APP_ID=your.bundle.id` to either task. [Taskfile](../../Taskfile.yml)
