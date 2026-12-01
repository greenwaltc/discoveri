# 0022. Use ADB port forwarding for physical Android debug runs

**Accepted · 2026-11-28**

With no overrides, use authorized USB or paired wireless ADB to reverse a free per-session device loopback port to the host API. Pass its URL and publishable key to Flutter, then remove only that rule. Debug-only HTTP loopback avoids LAN proxy and CA setup. Explicit settings require a reachable HTTPS URL and publishable key. iPhone uses Caddy.

[Android device guide](../../apps/client/guides/android-device.md) · [ADB reverse reference](https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/user/adb.1.md) · [iPhone HTTPS decision](0021-local-iphone-https.md)
