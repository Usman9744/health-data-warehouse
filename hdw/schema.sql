-- Star schema for encounter and observation analytics.
-- Written in portable SQL so it runs on both PostgreSQL and SQLite.

DROP TABLE IF EXISTS fact_observation;
DROP TABLE IF EXISTS fact_encounter;
DROP TABLE IF EXISTS dim_patient;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_department;
DROP TABLE IF EXISTS dim_diagnosis;

CREATE TABLE dim_patient (
    patient_key   INTEGER PRIMARY KEY,
    fhir_id       VARCHAR(64) NOT NULL UNIQUE,
    gender        VARCHAR(16) NOT NULL,
    birth_date    DATE NOT NULL,
    city          VARCHAR(64)
);

CREATE TABLE dim_date (
    date_key      INTEGER PRIMARY KEY,      -- YYYYMMDD
    full_date     DATE NOT NULL,
    year          INTEGER NOT NULL,
    quarter       INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    year_month    VARCHAR(7) NOT NULL,       -- YYYY-MM
    weekday       VARCHAR(9) NOT NULL
);

CREATE TABLE dim_department (
    department_key INTEGER PRIMARY KEY,
    name           VARCHAR(64) NOT NULL UNIQUE
);

CREATE TABLE dim_diagnosis (
    diagnosis_key  INTEGER PRIMARY KEY,
    icd10_code     VARCHAR(16) NOT NULL UNIQUE,
    display        VARCHAR(128) NOT NULL,
    icd10_chapter  VARCHAR(64) NOT NULL
);

CREATE TABLE fact_encounter (
    encounter_key         INTEGER PRIMARY KEY,
    fhir_id               VARCHAR(64) NOT NULL UNIQUE,
    patient_key           INTEGER NOT NULL REFERENCES dim_patient (patient_key),
    department_key        INTEGER NOT NULL REFERENCES dim_department (department_key),
    diagnosis_key         INTEGER NOT NULL REFERENCES dim_diagnosis (diagnosis_key),
    admit_date_key        INTEGER NOT NULL REFERENCES dim_date (date_key),
    discharge_date_key    INTEGER NOT NULL REFERENCES dim_date (date_key),
    encounter_class       VARCHAR(8) NOT NULL,   -- IMP, AMB, EMER (HL7 v3 ActCode)
    age_at_admission      INTEGER NOT NULL,
    length_of_stay_hours  REAL NOT NULL,
    length_of_stay_days   INTEGER NOT NULL,
    readmitted_within_30d INTEGER NOT NULL      -- 1 if an inpatient stay is followed by another within 30 days
);

CREATE TABLE fact_observation (
    observation_key  INTEGER PRIMARY KEY,
    fhir_id          VARCHAR(64) NOT NULL UNIQUE,
    patient_key      INTEGER NOT NULL REFERENCES dim_patient (patient_key),
    encounter_key    INTEGER NOT NULL REFERENCES fact_encounter (encounter_key),
    date_key         INTEGER NOT NULL REFERENCES dim_date (date_key),
    loinc_code       VARCHAR(16) NOT NULL,
    display          VARCHAR(128) NOT NULL,
    value            REAL NOT NULL,
    unit             VARCHAR(16) NOT NULL
);

CREATE INDEX ix_encounter_patient ON fact_encounter (patient_key);
CREATE INDEX ix_encounter_admit ON fact_encounter (admit_date_key);
CREATE INDEX ix_observation_loinc ON fact_observation (loinc_code);
