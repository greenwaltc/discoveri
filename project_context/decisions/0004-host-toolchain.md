# 0004. Pin project CLIs with mise and run Flutter on the host

**Accepted · 2026-11-18**

Run Flutter, native SDKs, browsers and the container engine on the host for native debugging. Run local Supabase in containers.

Use one mise manifest and artifact lockfile for Apple Silicon macOS and x86-64 Linux. Install mise once. Review pins and checksums together. Task and GitHub Actions use the same tools. Flutter pins its SDK and bundled Dart separately.

[Setup and host prerequisites](../../project_plan/local-development.md) · [Tool manifest](../../mise.toml) · [Flutter SDK selection](0006-flutter-sdk-selection.md)
