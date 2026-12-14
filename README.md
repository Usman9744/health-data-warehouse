# Health Data Warehouse: FHIR R4 → Star Schema → Hospital Analytics

An end-to-end clinical data pipeline. It generates synthetic patient records as **HL7 FHIR R4** resources, loads them into a **star-schema data warehouse** (PostgreSQL or SQLite), and answers typical hospital controlling questions with **SQL** and a **Streamlit** dashboard.

All data is synthetic. No real patient information is used.

## What it shows

| Area | Implementation |
|------|----------------|
| Interoperability | FHIR R4 transaction Bundles with `Patient`, `Encounter`, `Condition` and `Observation` resources. Uses ICD-10 diagnosis codes, LOINC observation codes, UCUM units and HL7 v3 encounter classes (`IMP`, `AMB`, `EMER`) |
| Data modelling | Star schema with 4 dimensions (patient, date, department, diagnosis) and 2 fact tables (encounters, observations) |
| ETL | Python and SQLAlchemy. Resolves `urn:uuid` references and computes length of stay, age at admission and 30-day readmissions |
| Analytics | Portable SQL using CTEs and window functions (`ROW_NUMBER() OVER`); the same queries run on PostgreSQL and SQLite |
| Quality | pytest suite covering readmission logic, age and length-of-stay edge cases, FHIR reference integrity and orphan checks |
| CI | GitHub Actions runs the tests and the full pipeline against both SQLite and a PostgreSQL 16 service container |

## Architecture

```
hdw/generate.py          hdw/etl.py                          sql/*.sql + dashboard/app.py
┌──────────────────┐    ┌──────────────────────────────┐    ┌──────────────────────────┐
│ Synthetic FHIR R4 │ →  │ Extract → Transform → Load    │ →  │ KPIs, charts, tables     │
│ Bundles (JSON)    │    │ star schema in PostgreSQL /   │    │ (Streamlit)              │
└──────────────────┘    │ SQLite                        │    └──────────────────────────┘
                        └──────────────────────────────┘
```

### Star schema

```
                 dim_date
                    │
dim_patient ── fact_encounter ── dim_department
                    │      └──── dim_diagnosis (ICD-10, chapter)
                    │
             fact_observation (LOINC code, value, unit)
```

## Quick start

```sh
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m hdw.generate --patients 500   # writes data/fhir/*.json
python -m hdw.etl                       # loads data/warehouse.db (SQLite)
streamlit run dashboard/app.py          # opens the dashboard
pytest                                  # runs the tests
```

### Using PostgreSQL

```sh
docker compose up -d
set DATABASE_URL=postgresql+psycopg://hdw:hdw@localhost:5432/hdw   # macOS/Linux: export DATABASE_URL=...
python -m hdw.etl
```

## Analytics questions answered

| Query | Question |
|-------|----------|
| `sql/monthly_admissions.sql` | How many inpatient, emergency and ambulatory encounters happen each month? |
| `sql/department_kpis.sql` | What are case volume, average length of stay and 30-day readmission rate per department? |
| `sql/top_diagnoses.sql` | Which ICD-10 diagnoses are most frequent, and in how many patients? |
| `sql/age_gender_profile.sql` | How do encounters split by age band and gender? |
| `sql/diabetes_hba1c_control.sql` | How many type 2 diabetes patients have their latest HbA1c above the 7 % target? |

## Project layout

```
hdw/generate.py      synthetic FHIR R4 Bundle generator (seeded, reproducible)
hdw/etl.py           FHIR → star schema ETL
hdw/schema.sql       warehouse DDL
hdw/analytics.py     runs the SQL files and returns DataFrames
sql/                 analytics queries
dashboard/app.py     Streamlit dashboard
tests/               pytest suite
```
