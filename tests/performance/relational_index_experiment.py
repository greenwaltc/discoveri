"""Build the partition variant from canonical migrations in a disposable project."""

import re
from pathlib import Path

TABLES = ("search_documents", "search_keys", "short_prefix_winners")
PRIVATE = "catalog_relational_build"


def migrations(
    source: Path, target: Path, *, heap_first: bool = False, credit_index: bool = False
) -> None:
    """Generate a fresh destination variant. The serving migration files stay canonical."""
    target.mkdir(parents=True)
    first = min(source.glob("*.sql"))
    baseline = first.read_text()
    for table in TABLES:
        pattern = rf"(CREATE TABLE catalog\.{table} \(.*?\n\));"
        baseline, count = re.subn(
            pattern, r"\1 PARTITION BY LIST (generation_id);", baseline, flags=re.DOTALL
        )
        assert count == 1, table
    builder_pattern = (
        r"(CREATE FUNCTION catalog.build_search_documents\(.*?AS \$\$\n)"
        r"(.*?)(\n\$\$;)"
    )
    match = re.search(builder_pattern, baseline, re.DOTALL)
    assert match
    header, body, footer = match.groups()
    first_insert = body.index("    INSERT INTO catalog.search_documents")
    last = body.rindex("END;")
    inserts = body[first_insert:last]
    for table in TABLES:
        inserts = inserts.replace(f"catalog.{table}", f"{PRIVATE}.{table}")
    guard = body[: body.index("    -- Deleting the documents")]
    # Build equivalent heap/keys off the serving parents, then build GIN in bulk.
    create = """
    started := clock_timestamp();
    FOREACH base IN ARRAY ARRAY['search_documents', 'search_keys', 'short_prefix_winners'] LOOP
        EXECUTE format('CREATE TABLE catalog_relational_build.%I (LIKE catalog.%I INCLUDING ALL)', base, base);
        EXECUTE format('ALTER TABLE catalog_relational_build.%I ADD CHECK (generation_id = %L)', base, candidate_id);
    END LOOP;
    FOR idx IN
        SELECT c.relname FROM pg_catalog.pg_index AS i
        JOIN pg_catalog.pg_class AS c ON c.oid = i.indexrelid
        JOIN pg_catalog.pg_am AS am ON am.oid = c.relam
        WHERE i.indrelid = 'catalog_relational_build.search_documents'::regclass AND am.amname = 'gin'
    LOOP
        EXECUTE format('DROP INDEX catalog_relational_build.%I', idx);
    END LOOP;
"""
    finish = """
    CREATE INDEX ON catalog_relational_build.search_documents USING gin (search_vector);
    CREATE INDEX ON catalog_relational_build.search_documents USING gin (search_text extensions.gin_trgm_ops);
    attach_started := clock_timestamp();
    FOREACH base IN ARRAY ARRAY['search_documents', 'search_keys', 'short_prefix_winners'] LOOP
        child := base || '_' || candidate_id;
        EXECUTE format('ANALYZE catalog_relational_build.%I', base);
        EXECUTE format('ALTER TABLE catalog_relational_build.%I RENAME TO %I', base, child);
        EXECUTE format('ALTER TABLE catalog.%I ATTACH PARTITION catalog_relational_build.%I FOR VALUES IN (%L)',
                       base, child, candidate_id);
    END LOOP;
    IF EXISTS (
        SELECT FROM pg_catalog.pg_inherits AS p
        CROSS JOIN LATERAL (
            SELECT count(*) AS expected
            FROM pg_catalog.pg_index AS i WHERE i.indrelid = p.inhparent
        ) AS parent_indexes
        CROSS JOIN LATERAL (
            SELECT count(*) AS ready
            FROM pg_catalog.pg_index AS i
            JOIN pg_catalog.pg_inherits AS inheritance ON inheritance.inhrelid = i.indexrelid
            WHERE i.indrelid = p.inhrelid AND i.indisready AND i.indisvalid
        ) AS child_indexes
        WHERE p.inhparent IN ('catalog.search_documents'::regclass, 'catalog.search_keys'::regclass,
                             'catalog.short_prefix_winners'::regclass)
          AND ready <> expected
    ) THEN
        RAISE EXCEPTION 'A catalog partition has missing or invalid indexes';
    END IF;
    INSERT INTO catalog_relational_build.trials VALUES (candidate_id, started, attach_started, clock_timestamp());
END;"""
    if heap_first:
        create = create[: create.index("    FOR idx IN")].replace(
            "INCLUDING ALL", "INCLUDING ALL EXCLUDING INDEXES"
        )
        finish = finish[finish.index("    attach_started :="):]
        finish = """
    -- Recreate constraints with their supporting indexes, then recreate standalone indexes.
    FOREACH base IN ARRAY ARRAY['search_documents', 'search_keys', 'short_prefix_winners'] LOOP
        parent := to_regclass(format('catalog.%I', base));
        FOR definition IN
            SELECT pg_get_constraintdef(oid)
            FROM pg_catalog.pg_constraint
            WHERE conrelid = parent AND contype IN ('p', 'u')
        LOOP
            EXECUTE format('ALTER TABLE catalog_relational_build.%I ADD %s', base, definition);
        END LOOP;
        FOR definition IN
            SELECT substring(pg_get_indexdef(i.indexrelid) FROM ' USING .*')
            FROM pg_catalog.pg_index AS i
            WHERE i.indrelid = parent AND NOT EXISTS (
                SELECT FROM pg_catalog.pg_constraint WHERE conindid = i.indexrelid
            )
        LOOP
            EXECUTE format('CREATE INDEX ON catalog_relational_build.%I%s', base, definition);
        END LOOP;
    END LOOP;
""" + finish
        finish = finish.replace(
            "        EXECUTE format('ALTER TABLE catalog.%I ATTACH",
            """        parent := to_regclass(format('catalog.%I', base));
        child_table := to_regclass(format('catalog_relational_build.%I', child));
        SELECT array_agg(indexrelid ORDER BY indexrelid) INTO prebuilt
        FROM pg_catalog.pg_index WHERE indrelid = child_table;
        EXECUTE format('ALTER TABLE catalog.%I ATTACH""",
        ).replace(
            "                       base, child, candidate_id);",
            """                       base, child, candidate_id);
        -- PostgreSQL matches index definitions at attach. A new OID would mean a rebuild.
        IF prebuilt IS DISTINCT FROM (
            SELECT array_agg(indexrelid ORDER BY indexrelid)
            FROM pg_catalog.pg_index WHERE indrelid = child_table
        ) THEN
            RAISE EXCEPTION 'Partition % did not reuse its prebuilt indexes', child;
        END IF;
        IF EXISTS (
            SELECT FROM pg_catalog.pg_constraint AS expected
            WHERE expected.conrelid = parent AND expected.contype = 'f' AND expected.conparentid = 0
                AND NOT EXISTS (
                    SELECT FROM pg_catalog.pg_constraint AS actual
                    WHERE actual.conrelid = child_table AND actual.convalidated
                        AND actual.conparentid = expected.oid
                )
        ) THEN
            RAISE EXCEPTION 'Partition % is missing a validated foreign key', child;
        END IF;""",
        )
    guard = guard.replace(
        "BEGIN\n",
        "DECLARE\n    base text; child text; idx text;\n"
        "    parent regclass; child_table regclass; definition text; prebuilt oid[];\n"
        "    started timestamptz; attach_started timestamptz;\nBEGIN\n",
        1,
    )
    baseline = (
        baseline[: match.start()]
        + f"""CREATE SCHEMA {PRIVATE};
CREATE TABLE {PRIVATE}.trials (
    generation_id bigint PRIMARY KEY, build_started timestamptz NOT NULL,
    attach_started timestamptz NOT NULL, attach_finished timestamptz NOT NULL
);
"""
        + header
        + guard
        + create
        + inserts
        + finish
        + footer
        + baseline[match.end() :]
    )
    removal = (
        "        DELETE FROM catalog.search_documents WHERE generation_id = expired;"
    )
    drop = """
        IF to_regclass(format('catalog_relational_build.search_documents_%s', expired)) IS NOT NULL THEN
            EXECUTE format('DROP TABLE catalog_relational_build.%I', 'short_prefix_winners_' || expired);
            EXECUTE format('DROP TABLE catalog_relational_build.%I', 'search_keys_' || expired);
            -- Detach removes references created by the parent foreign keys before dropping the child.
            EXECUTE format('ALTER TABLE catalog.search_documents DETACH PARTITION catalog_relational_build.%I',
                           'search_documents_' || expired);
            EXECUTE format('DROP TABLE catalog_relational_build.%I', 'search_documents_' || expired);
        END IF;"""
    assert baseline.count(removal) == 1
    baseline = baseline.replace(removal, drop)
    if credit_index:
        baseline += (
            "\nCREATE INDEX artist_credits_artist_idx "
            "ON catalog.artist_credits (generation_id, artist_mbid);\n"
        )
    (target / first.name).write_text(baseline)
    for path in sorted(source.glob("*.sql"))[1:]:
        (target / path.name).write_bytes(path.read_bytes())

    # This disposable variant times the original one-shot prepare with private heaps.
    recovery = target / "20261129000200_relational_preparation.sql"
    if recovery.exists():
        with recovery.open("a") as migration:
            migration.write("""
CREATE OR REPLACE FUNCTION ingestion.step_relational(candidate bigint, batch_size integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    expected jsonb;
BEGIN
    PERFORM ingestion.check_relational_candidate(candidate);
    DELETE FROM ingestion.relational_preparation WHERE generation_id = candidate
        RETURNING counts INTO STRICT expected;
    PERFORM ingestion.prepare_untracked(candidate, expected);
    RETURN jsonb_build_object('phase', 'ready', 'counts', expected);
END;
$$;
""")
