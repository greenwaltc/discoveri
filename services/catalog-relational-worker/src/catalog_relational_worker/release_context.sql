-- Official membership uses all editions, including singles and editions skipped for artwork.
CREATE TEMP TABLE official_editions AS
SELECT r.id, r.release_group
FROM mb.release AS r JOIN mb.release_status AS s ON s.id = r.status
WHERE s.name = 'Official';
CREATE UNIQUE INDEX ON official_editions (id);
ANALYZE official_editions;

CREATE TEMP TABLE official_songs AS
SELECT selected.id AS source_id, selected.gid AS mbid
FROM selected_recordings AS selected
JOIN (
    SELECT DISTINCT t.recording
    FROM mb.track AS t JOIN mb.medium AS m ON m.id = t.medium
    JOIN official_editions AS r ON r.id = m.release
) AS recorded ON recorded.recording = selected.id;
CREATE UNIQUE INDEX ON official_songs (source_id);
ANALYZE official_songs;

CREATE TEMP TABLE official_albums AS
SELECT selected.id AS source_id, selected.gid AS mbid
FROM selected_release_groups AS selected
WHERE EXISTS (SELECT FROM official_editions AS r WHERE r.release_group = selected.id);
CREATE UNIQUE INDEX ON official_albums (source_id);
ANALYZE official_albums;
