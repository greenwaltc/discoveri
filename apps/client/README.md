# discoveri

Flutter starter for Android, iOS, and web. The generated mobile bundle ID is `com.example.discoveri`.

Use **Flutter 3.50.0** with its bundled **Dart 3.14.0** on your host PATH. Confirm the versions with `flutter --version`. The Flutter version is recorded in [`.fvmrc`](.fvmrc) for FVM, and [`pubspec.yaml`](pubspec.yaml) declares the SDK constraints. Install the pinned Task CLI as part of the [project toolchain setup](../../project_plan/local-development.md#install-the-project-clis).

```sh
mise exec -- task client:setup
mise exec -- task client:run:web
mise exec -- task client:check
```

Run these from the repository root. Use `mise exec -- task client:format` to apply formatting or `mise exec -- task client:build:web` to generate `apps/client/build/web/`. If you use FVM, run `fvm install` and the equivalent `fvm flutter` and `fvm dart` commands from the client directory. [Taskfile](../../Taskfile.yml) · [Client plan](../../project_plan/flutter-client.md)
