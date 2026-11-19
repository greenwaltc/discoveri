# discoveri

Flutter starter for Android, iOS, and web. The generated mobile bundle ID is `com.example.discoveri`.

Use **Flutter 3.50.0** with its bundled **Dart 3.14.0** on your PATH for the root Taskfile. Confirm the versions with `flutter --version`. The Flutter version is recorded in [`.fvmrc`](.fvmrc) for FVM, and [`pubspec.yaml`](pubspec.yaml) declares the SDK constraints.

```sh
task client:setup
task client:run:web
task client:check
```

Run these from the repository root. Use `task client:format` to apply formatting and `task client:build:web` to generate `apps/client/build/web/`. If you use FVM, you can run `fvm install` and the equivalent `fvm flutter` and `fvm dart` commands from the client directory. [Taskfile](../../Taskfile.yml) · [Client plan](../../project_plan/flutter-client.md)
