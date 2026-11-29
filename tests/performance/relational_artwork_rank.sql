-- Experiment for the existing artwork block in projection.sql. Requires edition_dates.
CREATE TEMP TABLE edition_priority AS
SELECT r.id, r.gid,
       row_number() OVER (
           ORDER BY (s.name IS DISTINCT FROM 'Official'), d.date_year NULLS LAST,
                    d.date_month NULLS FIRST, d.date_day NULLS FIRST, r.gid
       ) AS priority
FROM mb.release AS r
LEFT JOIN mb.release_status AS s ON s.id = r.status
LEFT JOIN edition_dates AS d ON d.release = r.id
WHERE (SELECT full_mode FROM scope);
CREATE UNIQUE INDEX ON edition_priority (id);
CREATE UNIQUE INDEX ON edition_priority (priority);
ANALYZE edition_priority;

CREATE TEMP TABLE artwork AS
SELECT winners.recording, edition.gid
FROM (
    SELECT t.recording, min(r.priority) AS priority
    FROM mb.track AS t
    JOIN mb.medium AS m ON m.id = t.medium
    JOIN edition_priority AS r ON r.id = m.release
    WHERE (SELECT full_mode FROM scope)
    GROUP BY t.recording
) AS winners
JOIN edition_priority AS edition USING (priority);

INSERT INTO artwork
SELECT DISTINCT ON (t.recording) t.recording, r.gid
FROM mb.track AS t
JOIN selected_recordings AS selected ON selected.id = t.recording
JOIN mb.medium AS m ON m.id = t.medium
JOIN mb.release AS r ON r.id = m.release
LEFT JOIN mb.release_status AS s ON s.id = r.status
LEFT JOIN edition_dates AS d ON d.release = r.id
WHERE NOT (SELECT full_mode FROM scope)
ORDER BY t.recording, (s.name IS DISTINCT FROM 'Official'), d.date_year NULLS LAST,
         d.date_month NULLS FIRST, d.date_day NULLS FIRST, r.gid;
