-- MusicBrainz schema sequence 31. Preserve physical COPY column order.

-- Columns outside the Discoveri projection are accepted as text.

CREATE SCHEMA mb;

CREATE UNLOGGED TABLE mb.artist (
    id integer,
    gid uuid,
    name text,
    sort_name text,
    begin_date_year text,
    begin_date_month text,
    begin_date_day text,
    end_date_year text,
    end_date_month text,
    end_date_day text,
    type integer,
    area text,
    gender text,
    comment text,
    edits_pending text,
    last_updated text,
    ended text,
    begin_area text,
    end_area text
);

CREATE UNLOGGED TABLE mb.artist_type (
    id integer,
    name text,
    parent text,
    child_order text,
    description text,
    gid text
);

CREATE UNLOGGED TABLE mb.artist_alias (
    id integer,
    artist integer,
    name text,
    locale text,
    edits_pending text,
    last_updated text,
    type text,
    sort_name text,
    begin_date_year text,
    begin_date_month text,
    begin_date_day text,
    end_date_year text,
    end_date_month text,
    end_date_day text,
    primary_for_locale text,
    ended text
);

CREATE UNLOGGED TABLE mb.artist_gid_redirect (
    gid uuid,
    new_id integer,
    created text
);

CREATE UNLOGGED TABLE mb.recording (
    id integer,
    gid uuid,
    name text,
    artist_credit integer,
    length text,
    comment text,
    edits_pending text,
    last_updated text,
    video text
);

CREATE UNLOGGED TABLE mb.recording_alias (
    id integer,
    recording integer,
    name text,
    locale text,
    edits_pending text,
    last_updated text,
    type text,
    sort_name text,
    begin_date_year text,
    begin_date_month text,
    begin_date_day text,
    end_date_year text,
    end_date_month text,
    end_date_day text,
    primary_for_locale text,
    ended text
);

CREATE UNLOGGED TABLE mb.release_group (
    id integer,
    gid uuid,
    name text,
    artist_credit integer,
    type integer,
    comment text,
    edits_pending text,
    last_updated text
);

CREATE UNLOGGED TABLE mb.release_group_alias (
    id integer,
    release_group integer,
    name text,
    locale text,
    edits_pending text,
    last_updated text,
    type text,
    sort_name text,
    begin_date_year text,
    begin_date_month text,
    begin_date_day text,
    end_date_year text,
    end_date_month text,
    end_date_day text,
    primary_for_locale text,
    ended text
);

CREATE UNLOGGED TABLE mb.release_group_primary_type (
    id integer,
    name text,
    parent text,
    child_order text,
    description text,
    gid text
);

CREATE UNLOGGED TABLE mb.artist_credit_name (
    artist_credit integer,
    position smallint,
    artist integer,
    name text,
    join_phrase text
);

CREATE UNLOGGED TABLE mb.track (
    id text,
    gid text,
    recording integer,
    medium integer,
    position text,
    number text,
    name text,
    artist_credit text,
    length text,
    edits_pending text,
    last_updated text,
    is_data_track text
);

CREATE UNLOGGED TABLE mb.medium (
    id integer,
    release integer,
    position text,
    format text,
    name text,
    edits_pending text,
    last_updated text,
    track_count text,
    gid text
);

CREATE UNLOGGED TABLE mb.release (
    id integer,
    gid uuid,
    name text,
    artist_credit text,
    release_group text,
    status integer,
    packaging text,
    language text,
    script text,
    barcode text,
    comment text,
    edits_pending text,
    quality text,
    last_updated text
);

CREATE UNLOGGED TABLE mb.release_status (
    id integer,
    name text,
    parent text,
    child_order text,
    description text,
    gid text
);

CREATE UNLOGGED TABLE mb.release_country (
    release integer,
    country text,
    date_year smallint,
    date_month smallint,
    date_day smallint
);

CREATE UNLOGGED TABLE mb.release_unknown_country (
    release integer,
    date_year smallint,
    date_month smallint,
    date_day smallint
);
