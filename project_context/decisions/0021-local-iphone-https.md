# 0021. Use a session-scoped HTTPS proxy for local iPhone debugging

**Accepted · 2026-11-28**

For physical iOS debugging without public overrides, discover local Supabase and run Caddy on the Mac’s Wi-Fi address for the Flutter session. Expose the search RPC and REST root connectivity probe. Retain explicit HTTPS settings for hosted and Android use.

Export the public root of the Mac’s reused Caddy authority as an iOS profile. Install through Apple Configurator or approve in Settings. Verify TLS on both Mac and iPhone.

[Configuration decision](0014-component-configuration.md) · [Local iPhone workflow](../../apps/client/guides/ios-device.md)
