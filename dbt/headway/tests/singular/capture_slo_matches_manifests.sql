{{ config(tags=['r2'], severity='error') }}
-- The capture-completeness objective counts the same minutes as the manifests do. Per service
-- date, good_events of capture_completeness in agg_slo_daily (minutes in which poll 0 of all three
-- feeds was captured ok) against the minutes in which the curated manifests hold an ok poll-0
-- entry of all three feeds, read from the entries without the staging dedupe. Tolerance: one
-- minute, or 0.1% of the day's minutes. Closed days come from history, so a day written before a
-- fix fails here until it is rebuilt (DEPLOY.md, rebuild_history). The SLO measures a day only up
-- to its end of measurement (the slo_as_of var, else the latest captured minute: the transform
-- passes now minus 30 minutes), so the manifest minutes are cut at the same minute; without the
-- cut the day in progress fails by the minutes curated after that point. Only the service days the
-- staged manifests cover completely are compared (manifest_window_start): the transform stages a
-- window of lookback_days, while closed days stay in history for good, so the oldest days of the
-- SLO table are either gone from the manifests or cut by the window (22 Nov: 924 good minutes in
-- history, 480 in the dt=23 Nov manifests that were inside the window). A closed day that is
-- inside the window is still compared against history, so a wrong history figure still fails.
with as_of as (
    select date_trunc('minute', {% if var('slo_as_of', none) is not none %}cast('{{ var("slo_as_of") }}' as timestamptz){% else %}(select max(scheduled_at) from {{ ref('stg_manifests') }}){% endif %}) as minute
),

manifest_minutes as (
    select date_trunc('minute', scheduled_at) as minute
    from {{ ref('stg_manifest_entries') }}
    where poll_index = 0 and status = 'ok'
        and date_trunc('minute', scheduled_at) <= (select minute from as_of)
    group by 1
    having count(distinct feed) = 3
),

manifest_days as (
    select {{ service_date_from_ts('minute') }} as service_date, count(*) as good_minutes
    from manifest_minutes
    group by 1
)

select
    s.service_date,
    s.total_events as minutes,
    s.good_events as slo_good_minutes,
    coalesce(m.good_minutes, 0) as manifest_good_minutes
from {{ ref('agg_slo_daily') }} s
left join manifest_days m on m.service_date = s.service_date
where s.slo_name = 'capture_completeness'
    and (cast(s.service_date as timestamp) + to_hours({{ var('service_day_cutoff_hour') }}))
        at time zone '{{ var("timezone") }}' >= {{ manifest_window_start() }}
    and abs(s.good_events - coalesce(m.good_minutes, 0)) > greatest(1, 0.001 * s.total_events)
