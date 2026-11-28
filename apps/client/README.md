# Discoveri client

Discoveri searches songs, albums, EPs and artists through Supabase. Focusing the field fades the intro and moves the field to the top. Clearing the query dismisses the keyboard and animates the intro and field back into place. The list shows up to 15 globally ranked matches from `search_catalog_v1`, with the entity type in each row’s subtitle. Visible songs, albums and EPs load available release covers. Artist rows and missing covers show an icon. Select a match to open its MusicBrainz page.

Use **Flutter 3.50.0** with its bundled **Dart 3.14.0**. Extract the SDK to `.local/flutter/` at the repository root, or run `fvm use 3.50.0` in `apps/client/` to create FVM's local SDK link. For a manual installation elsewhere, set `FLUTTER_SDK` to the SDK directory that contains `bin/`. [Flutter SDK archive](https://docs.flutter.dev/install/archive) · [FVM project SDK setup](https://fvm.app/documentation/guides/android-studio)

Client tasks check the version in [`.fvmrc`](.fvmrc) before running Flutter or Dart. They look for `FLUTTER_SDK`, the project's FVM link, the repository's `.local/flutter/` installation, then Flutter on PATH, in that order. Each uses Dart from the same SDK. Install the pinned Task CLI as part of the [project toolchain setup](../../project_plan/local-development.md#install-the-project-clis).

```sh
task client:setup
task client:doctor
task supabase:start
task client:run:web
task client:check
task client:test
```

Run these from the repository root. Use `task client:format` to apply formatting or `task client:build:web` to generate `apps/client/build/web/`.

The web and virtual mobile run tasks read the API URL and publishable key from the running local stack. They use the host loopback address on Chrome and iOS Simulator and `10.0.2.2` on Android emulators. Try `Kid A` against the checked-in seed. [Local Supabase setup](../../supabase/README.md)

To run against another Supabase project, export both `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in your shell before running Task. Direct Flutter launches can pass those same names with `--dart-define`. Use a publishable key and an HTTPS project URL for nonlocal projects.

For a hosted web build, serve a public `config.json` beside `index.html` with the two settings shown below. `task client:build:web` includes an empty object as a placeholder. Supply the file at deployment, set its cache policy to revalidate, and reload the page to pick up changes. Explicit Dart defines take precedence as a pair. Missing or invalid configuration leaves the screen available with search disabled.

```json
{"SUPABASE_URL": "https://project.example", "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_example"}
```

## Choose a mobile device

Install an AVD with Android Studio or an iOS simulator runtime and device with Xcode. Android tools are resolved from `ANDROID_HOME`, `ANDROID_SDK_ROOT`, PATH, or the default macOS Android SDK directory. iOS uses the selected Xcode on macOS.

If the simulator boots but Xcode rejects it as a build destination, install the platform component named by Xcode in **Settings → Components**, then rerun `client:doctor`.

If Android reports `INSTALL_FAILED_INSUFFICIENT_STORAGE`, choose an AVD with more free internal storage or free space on that AVD in Android Studio.

```sh
task client:mobile:list PLATFORM=android
task client:mobile:list PLATFORM=ios

task client:run:mobile PLATFORM=android DEVICE=Pixel_7
task client:run:mobile PLATFORM=ios DEVICE=YOUR_SIMULATOR_UDID
```

Copy the exact AVD name, simulator UDID, or physical device ID from the list. `client:run:mobile` boots virtual devices as needed and attaches Flutter for hot reload. Press `q` in the Flutter terminal to quit the session.

### Run on a physical phone

Pair your iPhone in Xcode, enable Developer Mode and select a signing team for Runner. Enable USB or wireless debugging and authorize the Mac on Android. After pairing, use the device list to confirm that Flutter can reach the unlocked phone over USB or Wi-Fi. For wireless iOS hot reload, grant Discoveri Local Network access when prompted. [Flutter iOS setup](https://docs.flutter.dev/platform-integration/ios/setup#set-up-an-ios-device) · [Flutter Android setup](https://docs.flutter.dev/platform-integration/android/setup#set-up-an-android-device) · [Flutter iOS debugging](https://docs.flutter.dev/platform-integration/ios/ios-debugging)

#### Use local Supabase on an iPhone

Install Caddy with `brew install caddy` if needed. Connect the Mac and iPhone to the same Wi-Fi network, then run these from the repo root. Use the physical device ID from `task client:mobile:list PLATFORM=ios`.

```sh
task supabase:start
task client:run:mobile PLATFORM=ios DEVICE=YOUR_IPHONE_DEVICE_ID
```

Leave both Supabase overrides unset. The run task discovers the local publishable key and the Mac’s Wi-Fi address, verifies the catalog RPC through Caddy, and launches Flutter with the HTTPS base URL. The proxy binds port 8443 on the Wi-Fi address and stops when the Flutter session ends. After the first start, reuse the running Supabase stack and run just the mobile command.

To check certificate trust, open the URL printed by the task in Safari on the iPhone while the task is running. If Safari shows a certificate warning, AirDrop `.local/Discoveri-Caddy.mobileconfig` from the Mac to the phone. Install it under **Settings → General → VPN & Device Management**, then enable full trust for **Caddy Local Authority** under **Settings → General → About → Certificate Trust Settings**. Safari should load the URL without a certificate warning. Trust usually needs to be configured once per Mac and phone. Deleting Caddy’s certificate storage generates a new root. [Apple certificate trust](https://support.apple.com/en-us/102390)

With Apple Configurator, you can add the same profile over USB using **Actions → Add → Profiles**. Apple Configurator configures SSL trust, and an unsupervised iPhone may still ask you to approve the install. The Task workflow prepares the profile for either installation method. [Apple Configurator profiles](https://support.apple.com/guide/apple-configurator-mac/add-or-remove-configuration-profiles-cadb67fcd4f/mac)

If port 8443 is occupied, stop the process that serves the old manual proxy before launching the task. If Safari cannot connect at all, check the Mac’s firewall and whether the Wi-Fi network allows devices to reach one another. If Safari works, grant Discoveri Local Network access when prompted and search for `Kid A` against the local seed.

#### Use an existing HTTPS endpoint

Pass both public settings as Task arguments or export them in your shell. Use the Supabase project’s base URL, without `/rest/v1`. Use this workflow for a physical Android phone or an iPhone pointed at a hosted project.

```sh
task client:run:mobile PLATFORM=ios DEVICE=YOUR_IPHONE_DEVICE_ID \
  SUPABASE_URL='https://your-supabase-endpoint' \
  SUPABASE_PUBLISHABLE_KEY='sb_publishable_REPLACE_ME'
```

Set `PLATFORM=android` and use the listed serial for a physical Android phone.

### Manage the app and virtual devices

| Task | Effect on the selected device |
|---|---|
| `client:mobile:boot` | Start an emulator or simulator and wait until it is ready |
| `client:mobile:close` | Terminate Discoveri on a physical or virtual device |
| `client:mobile:clean` | Uninstall Discoveri and delete its app data on a physical or virtual device |
| `client:mobile:shutdown` | Stop an emulator or simulator and retain its data |

Supply the same `PLATFORM` and `DEVICE` to these tasks. Close and clean target `com.example.discoveri` by default. If your Xcode signing setup uses a different bundle ID, pass `APP_ID=your.bundle.id` to either task. [Taskfile](../../Taskfile.yml)
