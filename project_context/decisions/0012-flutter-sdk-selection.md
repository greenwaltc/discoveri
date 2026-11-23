# 0012. Use the client SDK pin in Task workflows

**Status** · Accepted  
**Recorded** · 2026-11-22

Client tasks previously resolved Flutter and Dart independently from PATH. A global Flutter install with older Dart could boot a simulator and then fail dependency resolution.

Use one launcher to verify Flutter against `apps/client/.fvmrc` and resolve Dart from that SDK. Support an explicit `FLUTTER_SDK` directory, FVM's project link, a Git-ignored repository installation and a matching SDK on PATH. Check the version before booting a device for an app launch. Keep Flutter and the native toolchains on the host.

[Host toolchain decision](0007-host-toolchain.md) · [Client setup](../../apps/client/README.md)
