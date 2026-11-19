# 0006. Verify locally and promote immutable artifacts through GitOps

**Status** · Accepted  
**Recorded** · 2026-11-18

Use the local Supabase CLI stack and kind to verify a fixture import and public search. Package the Flutter web app and Python worker as separate images. GitHub Actions publishes images to GHCR. Kustomize describes environment differences, and Argo CD reconciles staging and production from Git.

Apply backward-compatible migrations before dependent workloads. Advance staging automatically and promote the same tested digests to production after explicit approval. Serve the Flutter web app's public Supabase settings at runtime so the image can be reused. Distribute initial native builds through TestFlight and Android internal testing, preserving RPC compatibility for installed builds.

[Local development plan](../../project_plan/local-development.md) · [Delivery plan](../../project_plan/delivery.md)
