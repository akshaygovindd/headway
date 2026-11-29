-- Where and when a line-scope shuttle or detour alert really took trains off a station: one row per
-- alert, line, station and unbroken run of captures that named the station, with the window in
-- which a reconstructed arrival there contradicts the alert (violation_from .. violation_to).
--   * per capture, not per hour: only captures inside the alert's active period, with a station
--     entity, two or more stations in that capture (a section, not one closed station) and a
--     DETOUR or NO_SERVICE effect or shuttle or suspension text. An announcement before its
--     stations are listed (effect OTHER_EFFECT, no stop entity) names nothing and opens no span.
--   * interior stations only: a station with a neighbour on the line that the capture does not name
--     is the edge of the stretch, where trains turn back, and is left out.
--   * settle margin at both ends of a span (`shuttle_settle_minutes`): trains already on the stretch
--     keep arriving after the alert lists its stations, and an alert stays in the feed after service
--     is back. Measured on the Blue Line shuttle of 28 Nov 2026: stretch listed 17:45, trains ran
--     again from about 21:50, alert withdrawn 22:10 (DATA_QUALITY.md).
-- A gap of more than `shuttle_span_gap_minutes` between captures that name the station starts a new span.
with named as (
    select
        a.capture_id,
        a.fetched_at,
        a.route_id as line,
        a.alert_id,
        a.effect,
        a.header_text,
        coalesce(nullif(s.parent_station, ''), a.stop_id) as station_id
    from {{ ref('stg_service_alerts') }} a
    left join {{ ref('dim_stop') }} s on s.stop_id = a.stop_id
    where a.route_id is not null
        and a.stop_id is not null
        and (a.active_start is null or a.active_start <= a.fetched_at)
        and (a.active_end is null or a.fetched_at <= a.active_end)
),

disrupting as (
    select distinct capture_id, fetched_at, line, alert_id, effect, header_text, station_id
    from (
        select *, count(distinct station_id) over (partition by capture_id, alert_id, line) as n_stations
        from named
    )
    where n_stations >= 2
        and (effect in ('DETOUR', 'NO_SERVICE') or regexp_matches(coalesce(header_text, ''), 'shuttle|suspen', 'i'))
),

interior as (
    select capture_id, fetched_at, line, alert_id, effect, header_text, station_id
    from (
        select
            d.capture_id, d.fetched_at, d.line, d.alert_id, d.effect, d.header_text, d.station_id,
            -- an edge: some neighbour on the line is not named (no known neighbour counts as an edge)
            bool_or(j.neighbor_station_id is null or n.station_id is null) as is_edge
        from disrupting d
        left join {{ ref('int_station_adjacency') }} j on j.line = d.line and j.station_id = d.station_id
        left join disrupting n
            on n.capture_id = d.capture_id and n.alert_id = d.alert_id and n.line = d.line
            and n.station_id = j.neighbor_station_id
        group by 1, 2, 3, 4, 5, 6, 7
    )
    where not is_edge
),

runs as (
    select
        *,
        sum(case when prev is null or fetched_at - prev > interval '{{ var("shuttle_span_gap_minutes") }} minutes' then 1 else 0 end)
            over (partition by line, alert_id, station_id order by fetched_at) as run_no
    from (
        select *, lag(fetched_at) over (partition by line, alert_id, station_id order by fetched_at) as prev
        from interior
    )
)

select
    line,
    alert_id,
    station_id,
    min(fetched_at) as span_start,
    max(fetched_at) as span_end,
    min(fetched_at) + interval '{{ var("shuttle_settle_minutes") }} minutes' as violation_from,
    max(fetched_at) - interval '{{ var("shuttle_settle_minutes") }} minutes' as violation_to,
    count(distinct capture_id) as n_captures,
    arg_max(effect, fetched_at) as effect,
    arg_max(header_text, fetched_at) as header_text
from runs
group by line, alert_id, station_id, run_no
