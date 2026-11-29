{{ config(tags=['r2'], severity='error') }}
-- No reconstructed arrival at an interior station of an active line-scope shuttle or detour
-- stretch, while the alert named that station and after its settle margins (int_alert_interior_spans):
-- a train cannot arrive where shuttle buses replace service. Delay and reduced-service alerts are
-- left out (trains still run), and so are the stations at the edge of the stretch (trains turn
-- back there) and arrivals before the alert lists its stations or after service is back.
select
    r.line,
    r.service_date,
    hour(r.arrival_ts at time zone '{{ var("timezone") }}') as hour_local,
    sp.alert_id,
    st.station_id,
    sp.effect,
    sp.header_text,
    min(r.arrival_ts) as first_arrival,
    count(*) as n_arrivals
from {{ ref('fct_reconstructed_arrivals') }} r
join {{ ref('int_stop_stations') }} st on st.stop_id = r.stop_id
join {{ ref('int_alert_interior_spans') }} sp
    on sp.line = r.line
    and sp.station_id = st.station_id
    and r.arrival_ts between sp.violation_from and sp.violation_to
group by 1, 2, 3, 4, 5, 6, 7
