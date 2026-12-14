"""Tests for the generator, the ETL and the analytics queries.

The database comes from DATABASE_URL (PostgreSQL in CI) or a temporary SQLite file.
"""

import os
import random
from pathlib import Path

import pytest
from sqlalchemy import text

from hdw import etl
from hdw.analytics import query_names, run_query
from hdw.generate import generate, generate_patient_bundle


@pytest.fixture
def engine(tmp_path):
    url = os.environ.get("DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    return etl.get_engine(url)


def _bundle(*resources):
    return {"resourceType": "Bundle", "type": "transaction",
            "entry": [{"fullUrl": f"urn:uuid:{r['id']}", "resource": r} for r in resources]}


def _encounter(enc_id, start, end, enc_class="IMP"):
    return {"resourceType": "Encounter", "id": enc_id, "status": "finished",
            "class": {"code": enc_class}, "serviceType": {"text": "Cardiology"},
            "subject": {"reference": "urn:uuid:p1"}, "period": {"start": start, "end": end},
            "reasonCode": [{"coding": [{"code": "I50.9", "display": "Heart failure, unspecified"}]}]}


PATIENT = {"resourceType": "Patient", "id": "p1", "gender": "female", "birthDate": "1950-06-15"}


def test_generator_is_deterministic(tmp_path):
    a = generate(3, tmp_path / "a", seed=7)
    b = generate(3, tmp_path / "b", seed=7)
    assert [p.read_text() for p in a] == [p.read_text() for p in b]


def test_generated_bundle_is_valid_fhir_transaction():
    bundle = generate_patient_bundle(random.Random(1))
    assert bundle["resourceType"] == "Bundle" and bundle["type"] == "transaction"
    ids = {e["resource"]["id"] for e in bundle["entry"]}
    for entry in bundle["entry"]:
        res = entry["resource"]
        assert entry["fullUrl"] == f"urn:uuid:{res['id']}"
        assert entry["request"]["url"] == res["resourceType"]
        for key in ("subject", "encounter"):
            if key in res:
                assert etl._ref_id(res[key]["reference"]) in ids, "reference must resolve inside the bundle"


def test_readmission_within_30_days_is_flagged():
    wh = etl.transform([_bundle(
        PATIENT,
        _encounter("e1", "2025-01-01T08:00:00", "2025-01-05T12:00:00"),
        _encounter("e2", "2025-01-20T09:00:00", "2025-01-22T10:00:00"),  # 15 days after e1
        _encounter("e3", "2025-04-01T09:00:00", "2025-04-03T10:00:00"),  # 69 days after e2
    )])
    flags = {r["fhir_id"]: r["readmitted_within_30d"] for r in wh.fact_encounter}
    assert flags == {"e1": 1, "e2": 0, "e3": 0}


def test_outpatient_visits_do_not_count_as_readmissions():
    wh = etl.transform([_bundle(
        PATIENT,
        _encounter("e1", "2025-01-01T08:00:00", "2025-01-05T12:00:00"),
        _encounter("e2", "2025-01-10T09:00:00", "2025-01-10T09:30:00", enc_class="AMB"),
    )])
    assert all(r["readmitted_within_30d"] == 0 for r in wh.fact_encounter)


def test_length_of_stay_and_age():
    wh = etl.transform([_bundle(PATIENT, _encounter("e1", "2025-06-14T22:00:00", "2025-06-17T10:00:00"))])
    row = wh.fact_encounter[0]
    assert row["length_of_stay_days"] == 3
    assert row["length_of_stay_hours"] == 60.0
    assert row["age_at_admission"] == 74  # birthday on 15 June is one day after admission


def test_encounter_ending_before_start_is_rejected():
    with pytest.raises(ValueError):
        etl.transform([_bundle(PATIENT, _encounter("e1", "2025-01-05T08:00:00", "2025-01-01T08:00:00"))])


def test_icd10_chapter_lookup():
    assert etl.icd10_chapter("I21.9") == "Circulatory system"
    assert etl.icd10_chapter("S72.0") == "Injury and poisoning"
    assert etl.icd10_chapter("C34.9") == "Neoplasms and blood"


def test_end_to_end_load_and_analytics(tmp_path: Path, engine):
    generate(40, tmp_path / "fhir", seed=3)
    counts = etl.run(tmp_path / "fhir", str(engine.url.render_as_string(hide_password=False)))
    assert counts["dim_patient"] == 40
    assert counts["fact_encounter"] >= 40

    with engine.connect() as conn:
        orphans = conn.execute(text(
            "SELECT COUNT(*) FROM fact_observation o "
            "LEFT JOIN fact_encounter e ON e.encounter_key = o.encounter_key "
            "WHERE e.encounter_key IS NULL")).scalar()
        assert orphans == 0
        assert conn.execute(text("SELECT COUNT(*) FROM fact_encounter")).scalar() == counts["fact_encounter"]

    for name in query_names():
        df = run_query(engine, name)
        assert not df.empty, f"{name} returned no rows"
