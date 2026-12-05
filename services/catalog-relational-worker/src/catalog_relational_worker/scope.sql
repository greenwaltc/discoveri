-- Select searchable entities before resolving collaborator credits or edition metadata.
CREATE TEMP TABLE selected_credits AS
SELECT DISTINCT c.artist_credit
FROM mb.artist_credit_name AS c
JOIN selected_artists AS a ON a.id = c.artist;
CREATE UNIQUE INDEX ON selected_credits (artist_credit);
ANALYZE selected_credits;

CREATE TEMP VIEW selected_recordings AS
SELECT r.id, r.gid, r.name, r.artist_credit
FROM mb.recording AS r
WHERE (SELECT full_mode FROM scope)
   OR r.artist_credit IN (SELECT artist_credit FROM selected_credits)
   OR r.gid IN (SELECT mbid FROM canonical_scope_targets);

CREATE TEMP VIEW selected_release_groups AS
SELECT g.id, g.gid, g.name, g.artist_credit, t.name AS subtype
FROM mb.release_group AS g
JOIN mb.release_group_primary_type AS t ON t.id = g.type
WHERE t.name IN ('Album', 'EP')
  AND ((SELECT full_mode FROM scope) OR g.artist_credit IN (SELECT artist_credit FROM selected_credits));
