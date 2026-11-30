"""About & methodology: what the numbers mean and where the details live."""

import streamlit as st

import ui

REPO = "https://github.com/akshaygovindd/headway"
DOCS = f"{REPO}/blob/main/docs"

ui.page_header("About & methodology")

st.markdown(
    "Headway measures near-real-time reliability of Boston subway lines from public MBTA "
    "GTFS and GTFS-realtime feeds. Every number is a Headway approximation, not an official "
    "MBTA metric, and is shown with its coverage and freshness."
)

st.subheader("How to read the numbers")
st.markdown(
    "- **Predicted deviation** compares the feed's last prediction before a scheduled arrival "
    "with the timetable. It is a prediction, not an observed arrival.\n"
    "- **Coverage** is the share of observable trip stops that have an eligible prediction. "
    "Below 50% values are withheld; lines are only ranked against each other where coverage is "
    "comparable.\n"
    "- **Freshness** is shown separately from the data period: *metrics as of* is the hour the "
    "metrics describe, *feed freshness* is how recently the gold tables and live snapshot were "
    "produced.\n"
    "- **Accuracy and headway views** (Release 2, shown only when the deployment has enabled them) "
    "compare predictions and the timetable with arrivals reconstructed from vehicle positions. "
    "Only high and medium confidence arrivals are used, hours with data outages are left out, "
    "and hours with an active detour, suspension or shuttle alert are labelled service disruption.\n"
    "- **Pipeline health** reports missed runs, duplicate deliveries and quarantined rows, so a "
    "gap in the data is not mistaken for a transit disruption."
)

st.subheader("Measured numbers")
st.markdown(
    "- Transform run (scheduled, 24-30 Nov): median 124 s on 24 Nov to 356 s on 30 Nov, "
    "longest 453 s; the first 23 Nov manual runs took 46-54 s on a much smaller window\n"
    "- Cost, measured (Cost Explorer, 24-29 Nov): $0.017 to $0.021 per 1,000 captures; "
    "the monthly figure is not measured yet\n"
    "- Ingest: 1 missed run in the first 1,562 minutes (22-23 Nov); capture completeness "
    "99.86 % over 22-30 Nov\n"
    f"- Status of each feature: [STATUS.md]({DOCS}/STATUS.md)\n"
    f"- Details and method: [MEASUREMENTS.md]({DOCS}/MEASUREMENTS.md)"
)

st.subheader("Documentation")
st.markdown(
    f"- [METRICS.md]({DOCS}/METRICS.md): definitions, grain and inclusion rules of the Release 1 "
    "metrics and, when enabled, the Release 2 metrics (prediction accuracy, actual deviation, "
    "headway adherence, ETT approximation)\n"
    f"- [SLO.md]({DOCS}/SLO.md): service level objectives of the pipeline (Release 2)\n"
    f"- [INCIDENTS.md]({DOCS}/INCIDENTS.md): production incidents and what now prevents them\n"
    f"- [MEASUREMENTS.md]({DOCS}/MEASUREMENTS.md): measured runtimes, volumes, reliability and cost\n"
    f"- [Source repository]({REPO})"
)
