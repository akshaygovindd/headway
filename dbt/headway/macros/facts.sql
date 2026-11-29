{#
  Closed-day facts (ADR-024): the heavy facts of a service day that has closed are computed once,
  persisted as immutable Parquet, and read back on later runs.

  The transform sets three vars when it has persisted days to load:
    facts_plan     per table, `compute`: service dates (ISO) with no persisted partition (open
                   days AND closed days not yet persisted), and `persisted`: dates whose partition
                   is read from state instead of being computed. Unset (or a table missing from
                   it) computes every day (local builds, replay, kill switch).
    facts_root / fact_versions   where the partitions are and the version of each table.
  Per table, compute and persisted partition the window, so the union is exactly a full build.
#}
{% macro compute_days_filter(col, table) -%}
{%- set plan = var('facts_plan', none) -%}
{%- if plan is none or table not in plan -%}
true
{%- elif plan[table]['compute'] | length == 0 -%}
false
{%- else -%}
{{ col }} in ({% for d in plan[table]['compute'] %}date '{{ d }}'{{ ', ' if not loop.last }}{% endfor %})
{%- endif -%}
{%- endmacro %}

{#
  Ends a fact whose body is the CTE `computed`: the computed days plus the persisted days.
#}
{% macro fact_union(name) -%}
{%- set plan = var('facts_plan', {}) -%}
{%- set persisted = plan[name]['persisted'] if name in plan else [] -%}
{%- if var('facts_root', none) is not none and persisted | length > 0 and name in var('fact_versions', {}) -%}
select * from computed
union all by name
select * from read_parquet([
    {% for d in persisted -%}
    '{{ var("facts_root") }}/{{ name }}/metric_version={{ var("fact_versions")[name] }}/service_date={{ d }}/part.parquet'{{ ',' if not loop.last }}
    {% endfor -%}
], hive_partitioning = false)
{%- else -%}
select * from computed
{%- endif -%}
{%- endmacro %}
