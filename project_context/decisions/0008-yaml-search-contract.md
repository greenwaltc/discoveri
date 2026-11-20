# 0008. Store the search contract in YAML

**Status** · Accepted  
**Recorded** · 2026-11-19

Use YAML for the checked-in search request and response schemas, synthetic catalog and test cases. This lets contributors edit examples with less punctuation and add comments around cases where they clarify intent.

The checker loads the YAML and applies JSON Schema Draft 2020-12 validation. Supabase RPC arguments and responses use JSON as described by the versioned search contract. Quote strings that could be read as another type, including numeric SQLSTATE codes.

[Search contract](../../contracts/search/README.md) · [Supabase RPC decision](0002-supabase-search.md)
