-- Build join indexes after COPY. Uniqueness checks catch repeated upstream identities.
CREATE UNIQUE INDEX ON mb.artist (id);
CREATE UNIQUE INDEX ON mb.artist (gid);
CREATE UNIQUE INDEX ON mb.artist_gid_redirect (gid);
CREATE UNIQUE INDEX ON mb.artist_type (id);
CREATE UNIQUE INDEX ON mb.recording (id);
CREATE UNIQUE INDEX ON mb.recording (gid);
CREATE UNIQUE INDEX ON mb.release_group (id);
CREATE UNIQUE INDEX ON mb.release_group (gid);
CREATE UNIQUE INDEX ON mb.release_group_primary_type (id);
CREATE UNIQUE INDEX ON mb.artist_credit_name (artist_credit, position);
CREATE INDEX ON mb.artist_alias (artist);
CREATE INDEX ON mb.recording_alias (recording);
CREATE INDEX ON mb.release_group_alias (release_group);
CREATE UNIQUE INDEX ON mb.medium (id);
CREATE UNIQUE INDEX ON mb.release (id);
CREATE UNIQUE INDEX ON mb.release_status (id);
