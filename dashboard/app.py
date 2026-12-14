"""Streamlit dashboard for the health data warehouse.

Run:  streamlit run dashboard/app.py
"""

import sys
from pathlib import Path

import streamlit as st
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hdw.analytics import run_query  # noqa: E402
from hdw.etl import get_engine  # noqa: E402

st.set_page_config(page_title="Hospital Analytics", layout="wide")
st.title("Hospital Analytics Dashboard")
st.caption("Synthetic FHIR R4 data loaded into a star schema. No real patient data.")


@st.cache_resource
def engine():
    return get_engine()


@st.cache_data
def query(name: str):
    return run_query(engine(), name)


with engine().connect() as conn:
    totals = conn.execute(text(
        "SELECT (SELECT COUNT(*) FROM dim_patient), COUNT(*), "
        "SUM(CASE WHEN encounter_class = 'IMP' THEN 1 ELSE 0 END), "
        "AVG(CASE WHEN encounter_class = 'IMP' THEN length_of_stay_days END), "
        "100.0 * SUM(readmitted_within_30d) / NULLIF(SUM(CASE WHEN encounter_class = 'IMP' THEN 1 ELSE 0 END), 0) "
        "FROM fact_encounter")).one()

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Patients", f"{totals[0]:,}")
c2.metric("Encounters", f"{totals[1]:,}")
c3.metric("Inpatient stays", f"{totals[2]:,}")
c4.metric("Avg length of stay", f"{totals[3]:.1f} days")
c5.metric("30-day readmission rate", f"{totals[4]:.1f} %")

st.subheader("Encounters per month")
monthly = query("monthly_admissions").set_index("year_month")
st.bar_chart(monthly, stack=True)

left, right = st.columns(2)
with left:
    st.subheader("Inpatient KPIs by department")
    st.dataframe(query("department_kpis"), hide_index=True, width="stretch")
with right:
    st.subheader("Encounters by age band and gender")
    st.bar_chart(query("age_gender_profile").set_index("age_band"), stack=False)

left, right = st.columns(2)
with left:
    st.subheader("Top 10 diagnoses (ICD-10)")
    st.dataframe(query("top_diagnoses"), hide_index=True, width="stretch")
with right:
    st.subheader("Type 2 diabetes: latest HbA1c control")
    st.dataframe(query("diabetes_hba1c_control"), hide_index=True, width="stretch")
