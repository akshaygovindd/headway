-- Hours the pipeline was observing each feed. capture_minutes counts distinct
-- minutes with a successful, non-duplicate capture.
--
-- The hour still in progress is not an observed hour yet: the hour of the latest capture, while any
-- feed's window in it is incomplete, is left out here, so every hourly table, every rolling window
-- and every flag ends at the last complete hour. Before this, that hour had fewer than 55 capture
-- minutes, was flagged a data outage and was counted as "our own capture had a gap" (the site
-- review of 2026-12-01). An hour that is not the latest and is incomplete is still an outage. The
-- latest hour is kept when it is complete (a replay that ends on the hour), and a capture that stops
-- mid-hour is held out until a later capture arrives, then flagged an outage as any closed hour.
with per_hour as (
    select
        service_date,
        hour_local,
        feed,
        count(distinct capture_minute) as capture_minutes,
        count(distinct capture_minute) >= 55 as window_complete
    from {{ ref('int_captures') }}
    where status = 'ok' and not is_duplicate_capture
    group by service_date, hour_local, feed
),

latest as (
    select service_date, hour_local
    from {{ ref('int_captures') }}
    where status = 'ok' and not is_duplicate_capture
    order by capture_minute desc
    limit 1
),

marked as (
    select
        p.*,
        l.service_date is not null
            and not bool_and(p.window_complete) over (partition by p.service_date, p.hour_local) as is_open_hour
    from per_hour p
    left join latest l on l.service_date = p.service_date and l.hour_local = p.hour_local
)

select service_date, hour_local, feed, capture_minutes, window_complete
from marked
where not is_open_hour
