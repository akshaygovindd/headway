{#
  GTFS time to UTC. Per the GTFS rule, times are measured from "noon minus 12h"
  on the service date: local noon on service_date, minus 12 hours of absolute
  time, plus the HH:MM:SS offset (hours may exceed 24).
#}
{% macro gtfs_time_to_utc(service_date, hhmmss) -%}
(
    (cast({{ service_date }} as date) + interval 12 hour) at time zone '{{ var("timezone") }}'
    - interval 12 hour
    + to_seconds(
        cast(split_part({{ hhmmss }}, ':', 1) as bigint) * 3600
        + cast(split_part({{ hhmmss }}, ':', 2) as bigint) * 60
        + cast(split_part({{ hhmmss }}, ':', 3) as bigint)
    )
)
{%- endmacro %}

{#
  Service date of a timestamp: the local date, minus one day before the cutoff hour.
#}
{% macro service_date_from_ts(ts) -%}
cast(({{ ts }} at time zone '{{ var("timezone") }}') - interval {{ var("service_day_cutoff_hour") }} hour as date)
{%- endmacro %}

{#
  Rolling window over the hive `dt` partition column of a realtime source. Emits nothing
  unless the lookback_days var is set, so local and replay builds read everything.
  A staging_days var (a map from staging model to ISO dates, "*" for the others) replaces the window
  with those `dt` partitions, none at all when empty: a backfill of one service day (rebuild_facts)
  reads only what that day needs.
  Used only in staging models of realtime sources (never static tables).
#}
{% macro lookback_filter() -%}
{%- set staged = var('staging_days', none) -%}
{%- if staged is not none -%}
{%- set days = staged[this.name] if this.name in staged else staged['*'] -%}
{%- if days | length == 0 -%}
where false
{%- else -%}
where cast(dt as date) in ({% for d in days %}date '{{ d }}'{{ ', ' if not loop.last }}{% endfor %})
{%- endif -%}
{%- elif var('lookback_days', none) is not none -%}
where cast(dt as date) >= cast(now() at time zone 'UTC' as date) - {{ var('lookback_days') | int }}
{%- endif -%}
{%- endmacro %}

{#
  Time band of a UTC timestamp by its local clock time: am_peak 06:30-09:00, midday 09:00-15:30,
  pm_peak 15:30-18:30, evening 18:30-24:00, otherwise 'other' (night and early morning).
#}
{% macro time_band(ts) -%}
case
    when (extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') * 60
        + extract(minute from {{ ts }} at time zone '{{ var("timezone") }}')) >= 1110 then 'evening'
    when (extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') * 60
        + extract(minute from {{ ts }} at time zone '{{ var("timezone") }}')) >= 930 then 'pm_peak'
    when (extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') * 60
        + extract(minute from {{ ts }} at time zone '{{ var("timezone") }}')) >= 540 then 'midday'
    when (extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') * 60
        + extract(minute from {{ ts }} at time zone '{{ var("timezone") }}')) >= 390 then 'am_peak'
    else 'other'
end
{%- endmacro %}

{#
  Service date of a local (naive) timestamp: the date, minus one day before the cutoff hour.
#}
{% macro service_date_naive(ts) -%}
cast(({{ ts }} - interval {{ var("service_day_cutoff_hour") }} hour) as date)
{%- endmacro %}

{#
  Hour bucket of a timestamp for the dwell table (reconstruction_dwell): night 0-4, am 5-8,
  mid 9-14, pm 15-18, eve 19-23, by the local hour. scripts/fit_reconstruction_dwell.py has the
  same expression.
#}
{% macro dwell_hour_bucket(ts) -%}
case
    when extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') < 5 then 'night'
    when extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') < 9 then 'am'
    when extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') < 15 then 'mid'
    when extract(hour from {{ ts }} at time zone '{{ var("timezone") }}') < 19 then 'pm'
    else 'eve'
end
{%- endmacro %}

{#
  The first instant the staged capture manifests cover completely, as a timestamptz expression.
  It follows lookback_filter: with a staging_days var the earliest staged `dt` date (at 00:00 UTC),
  with lookback_days the date that many days before today (UTC), otherwise everything is staged.
  A service day that starts before this instant is only partly in the manifests: its SLO figures
  come from history (ADR-015) or were cut by the window, and a test of the manifests alone cannot
  recompute them.
#}
{% macro manifest_window_start() -%}
{%- set staged = var('staging_days', none) -%}
{%- if staged is not none -%}
{%- set days = (staged['stg_manifest_entries'] if 'stg_manifest_entries' in staged else staged['*']) | sort -%}
{%- if days | length == 0 -%}timestamptz 'infinity'{%- else -%}timestamptz '{{ days[0] }} 00:00:00+00'{%- endif -%}
{%- elif var('lookback_days', none) is not none -%}
(cast(cast(now() at time zone 'UTC' as date) - {{ var('lookback_days') | int }} as timestamp) at time zone 'UTC')
{%- else -%}timestamptz '-infinity'
{%- endif -%}
{%- endmacro %}
