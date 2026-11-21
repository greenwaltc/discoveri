-- PostgREST coerces JSON scalars to typed SQL arguments. Keep the raw
-- JSON types at the HTTP boundary so invalid requests can be rejected.
ALTER FUNCTION public.search_catalog_v1(text, integer) SET SCHEMA catalog;
ALTER FUNCTION catalog.search_catalog_v1(text, integer) RENAME TO search_catalog;

CREATE FUNCTION public.search_catalog_v1(query_text jsonb, per_type_limit jsonb DEFAULT '5'::jsonb)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    requested_limit numeric;
BEGIN
    IF jsonb_typeof(query_text) IS DISTINCT FROM 'string' THEN
        RAISE EXCEPTION 'Search query must be a string' USING ERRCODE = '22023';
    END IF;
    IF jsonb_typeof(per_type_limit) IS DISTINCT FROM 'number' THEN
        RAISE EXCEPTION 'Search limit must be an integer' USING ERRCODE = '22023';
    END IF;

    requested_limit := (per_type_limit #>> '{}')::numeric;
    IF requested_limit <> trunc(requested_limit) OR requested_limit NOT BETWEEN -2147483648 AND 2147483647 THEN
        RAISE EXCEPTION 'Search limit must be a signed 32-bit integer' USING ERRCODE = '22023';
    END IF;

    RETURN catalog.search_catalog(query_text #>> '{}', requested_limit::integer);
END;
$$;

REVOKE EXECUTE ON FUNCTION public.search_catalog_v1(jsonb, jsonb)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.search_catalog_v1(jsonb, jsonb) TO anon, authenticated;

NOTIFY pgrst, 'reload schema';
