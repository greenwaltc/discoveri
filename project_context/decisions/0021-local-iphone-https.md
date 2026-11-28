# 0021. Use a session-scoped HTTPS proxy for local iPhone debugging

**Accepted · November 28, 2026**

A physical iPhone needs a Supabase URL reachable over Wi-Fi. When a physical iOS debug run omits both public overrides, the launcher reads the local API settings and runs Caddy on the Mac’s Wi-Fi address for the duration of the Flutter session. The proxy exposes the public search RPC and the REST root used to check connectivity. Explicit HTTPS configuration still supports hosted projects and physical Android.

Caddy reuses the Mac’s local authority and the launcher exports its public root as an iOS configuration profile. A developer can install it with Apple Configurator or approve it in iOS Settings. TLS verification remains in effect on both the host check and the phone.

[Configuration decision](0014-component-configuration.md) · [Local iPhone workflow](../../apps/client/README.md#use-local-supabase-on-an-iphone)
