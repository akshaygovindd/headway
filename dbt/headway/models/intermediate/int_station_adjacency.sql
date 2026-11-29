-- Stations that follow each other on a line: consecutive stops of a trip in the static GTFS, both
-- ways, every feed version. A station with a neighbour that an alert does not name is at the edge of
-- the alert's stretch (int_alert_interior_spans).
with ordered as (
    select
        t.route_id as line,
        coalesce(nullif(s.parent_station, ''), st.stop_id) as station_id,
        lead(coalesce(nullif(s.parent_station, ''), st.stop_id)) over (
            partition by st.feed_version, st.trip_id order by st.stop_sequence
        ) as next_station_id
    from {{ ref('stg_gtfs__stop_times') }} st
    join {{ ref('stg_gtfs__trips') }} t on t.feed_version = st.feed_version and t.trip_id = st.trip_id
    left join {{ ref('dim_stop') }} s on s.stop_id = st.stop_id
),

pairs as (
    select line, station_id, next_station_id as neighbor_station_id from ordered
    where next_station_id is not null and next_station_id <> station_id
    union
    select line, next_station_id, station_id from ordered
    where next_station_id is not null and next_station_id <> station_id
)

select line, station_id, neighbor_station_id from pairs
