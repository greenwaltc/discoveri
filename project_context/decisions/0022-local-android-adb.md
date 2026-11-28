# 0022. Use ADB port forwarding for physical Android debug runs

**Accepted · November 28, 2026**

Flutter already deploys to an authorized Android device over USB or paired wireless ADB. When both Supabase overrides are absent, the launcher uses that connection to forward an available device loopback port to the host’s local Supabase API. It gives Flutter the resulting URL and public key for the debug run and removes its own rule on exit. Allocating the device port per session avoids collisions with other forwarding rules.

This uses the client’s existing debug-only HTTP loopback support and requires no LAN proxy or CA installation. Explicit phone settings still require a reachable HTTPS project URL and publishable key. The iPhone workflow continues to use Caddy.

[Android device guide](../../apps/client/guides/android-device.md) · [ADB reverse reference](https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/user/adb.1.md) · [iPhone HTTPS decision](0021-local-iphone-https.md)
