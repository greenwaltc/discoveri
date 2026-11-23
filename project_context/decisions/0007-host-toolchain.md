# 0007. Pin project CLIs with mise and run Flutter on the host

**Status** · Accepted  
**Recorded** · 2026-11-18

Keep Flutter, native SDKs, browsers, and the container engine on the host so developers can use their normal app debugging tools. Use one mise manifest and artifact lockfile for project CLIs on Apple Silicon macOS and x86-64 Linux. Task provides project commands, and GitHub Actions installs and checks the same locked tools.

Developers install mise once and review tool changes alongside their checksums. Supabase and kind can still use containers for local services and Kubernetes nodes. Flutter tracks its exact SDK and bundled Dart independently of backend tooling.

[Setup and host prerequisites](../../project_plan/local-development.md) · [Tool manifest](../../mise.toml) · [Flutter SDK selection](0012-flutter-sdk-selection.md)
