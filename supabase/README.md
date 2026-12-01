# Supabase catalog baseline

The [single baseline migration](migrations/20261201000000_initial_catalog.sql) defines the private MusicBrainz catalog and retains existing tables, constraints, indexes, and data privileges. It retires the legacy search and worker routines by name. The baseline uses the indexes already present on the populated catalog. The populated local `discoveri` database holds the MusicBrainz source for the representative search subset. Pin reads to a specific generation so records and credits refer to the same snapshot. [Catalog plan](../project_plan/catalog.md)

## Start and inspect

Use `task supabase:start` to start the local stack, `task supabase:status` to locate Studio or PostgreSQL, and `task supabase:stop` to stop the stack with its volumes intact. A fresh database can load the [development seed](seed.sql) with editions, credits, and recordings. Flutter uses bundled mock results.

## Migration history

The populated local `discoveri` database has baseline version `20261201000000` applied. Its 15 previous history rows were replaced in the same transaction as the baseline. `task supabase:migrate` applies later pending migrations.

For another database with the retired migration history, confirm its identity and compare the catalog schema with the baseline. Pause any legacy writers and back up its migration history. Rehearse the migration on a disposable copy, then apply the baseline and replace only the retired ledger entries in a transaction. Check that the active generation, table and index storage, and effective privileges match before committing. Reserve database resets for disposable databases. [Supabase migration history](https://supabase.com/docs/guides/deployment/database-migrations)
