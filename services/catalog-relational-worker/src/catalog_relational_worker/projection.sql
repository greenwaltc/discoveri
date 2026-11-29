-- Resolve selection once. Collaborators are included only after selecting songs and albums.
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
   OR r.artist_credit IN (SELECT artist_credit FROM selected_credits);

CREATE TEMP VIEW selected_release_groups AS
SELECT g.id, g.gid, g.name, g.artist_credit, t.name AS subtype
FROM mb.release_group AS g
JOIN mb.release_group_primary_type AS t ON t.id = g.type
WHERE t.name IN ('Album', 'EP')
  AND ((SELECT full_mode FROM scope) OR g.artist_credit IN (SELECT artist_credit FROM selected_credits));

CREATE TEMP VIEW needed_credit AS
SELECT artist_credit FROM selected_recordings
UNION SELECT artist_credit FROM selected_release_groups;

CREATE TEMP TABLE credits AS
SELECT c.artist_credit,
       array_agg(a.gid ORDER BY c.position) AS mbids,
       array_agg(c.name ORDER BY c.position) AS names,
       array_agg(c.join_phrase ORDER BY c.position) AS join_phrases
FROM mb.artist_credit_name AS c LEFT JOIN mb.artist AS a ON a.id = c.artist
WHERE (SELECT full_mode FROM scope) OR c.artist_credit IN (SELECT artist_credit FROM needed_credit)
GROUP BY c.artist_credit;
CREATE UNIQUE INDEX ON credits (artist_credit);
ANALYZE credits;

-- MusicBrainz selects the first event with missing date parts sorted last within an edition.
CREATE TEMP TABLE edition_dates AS
SELECT DISTINCT ON (events.release) release, date_year, date_month, date_day
FROM (
    SELECT release, date_year, date_month, date_day FROM mb.release_country
    UNION ALL
    SELECT release, date_year, date_month, date_day FROM mb.release_unknown_country
) AS events
WHERE date_year IS NOT NULL
ORDER BY release, date_year, date_month NULLS LAST, date_day NULLS LAST;
CREATE UNIQUE INDEX ON edition_dates (release);
ANALYZE edition_dates;

-- Compare edition dates as the JSON worker compares their ISO strings. A known partial
-- date precedes longer dates with the same prefix. An entirely unknown date sorts last.
CREATE TEMP TABLE artwork AS
SELECT DISTINCT ON (t.recording) t.recording, r.gid
FROM mb.track AS t
JOIN selected_recordings AS selected ON selected.id = t.recording
JOIN mb.medium AS m ON m.id = t.medium
JOIN mb.release AS r ON r.id = m.release
LEFT JOIN mb.release_status AS s ON s.id = r.status
LEFT JOIN edition_dates AS d ON d.release = r.id
ORDER BY t.recording, (s.name IS DISTINCT FROM 'Official'), d.date_year NULLS LAST,
         d.date_month NULLS FIRST, d.date_day NULLS FIRST, r.gid;
CREATE UNIQUE INDEX ON artwork (recording);
ANALYZE artwork;

CREATE TEMP VIEW artists AS
SELECT 'artists'::text AS group_name, a.gid AS mbid, a.name, coalesce(t.name, 'Unknown') AS subtype,
       ARRAY(SELECT x.name FROM mb.artist_alias AS x WHERE x.artist = a.id
             GROUP BY x.name ORDER BY min(x.id)) AS aliases,
       NULL::uuid AS artwork_release_mbid, ARRAY[]::uuid[] AS mbids, ARRAY[]::text[] AS names,
       ARRAY[]::text[] AS join_phrases
FROM mb.artist AS a LEFT JOIN mb.artist_type AS t ON t.id = a.type
WHERE (SELECT full_mode FROM scope) OR a.id IN (SELECT id FROM selected_artists)
    OR a.gid IN (SELECT unnest(mbids) FROM credits);

CREATE TEMP VIEW albums
    (group_name, mbid, name, subtype, aliases, artwork_release_mbid, mbids, names, join_phrases) AS
SELECT 'albums'::text, g.gid, g.name, g.subtype,
       ARRAY(SELECT x.name FROM mb.release_group_alias AS x WHERE x.release_group = g.id
             GROUP BY x.name ORDER BY min(x.id)),
       NULL::uuid, c.mbids, c.names, c.join_phrases
FROM selected_release_groups AS g LEFT JOIN credits AS c USING (artist_credit);

CREATE TEMP VIEW songs
    (group_name, mbid, name, subtype, aliases, artwork_release_mbid, mbids, names, join_phrases) AS
SELECT 'songs'::text, r.gid, r.name, 'Recording'::text,
       ARRAY(SELECT x.name FROM mb.recording_alias AS x WHERE x.recording = r.id
             GROUP BY x.name ORDER BY min(x.id)),
       a.gid AS artwork_release_mbid, c.mbids, c.names, c.join_phrases
FROM selected_recordings AS r
LEFT JOIN credits AS c USING (artist_credit)
LEFT JOIN artwork AS a ON a.recording = r.id;
