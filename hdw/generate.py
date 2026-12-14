"""Generate synthetic patients as FHIR R4 transaction Bundles.

Every patient is written to its own JSON file. The data is random but seeded,
so the same seed always produces the same patients. No real patient data is
used anywhere in this project.

Usage:
    python -m hdw.generate --patients 500 --out data/fhir --seed 42
"""

from __future__ import annotations

import argparse
import json
import random
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

CITIES = ["Munich", "Nuremberg", "Regensburg", "Passau", "Deggendorf", "Augsburg", "Landshut"]

FIRST_NAMES = {
    "male": ["Lukas", "Jonas", "Felix", "Paul", "Elias", "Omar", "Ali", "David", "Max", "Leon"],
    "female": ["Anna", "Lena", "Mia", "Sofia", "Emma", "Layla", "Sara", "Hannah", "Lea", "Marie"],
}
LAST_NAMES = ["Mueller", "Schmidt", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker",
              "Hoffmann", "Khan", "Yilmaz", "Novak"]

# ICD-10 code, display text, department, chance a case is admitted as inpatient
DIAGNOSES = [
    ("I21.9", "Acute myocardial infarction, unspecified", "Cardiology", 0.95),
    ("I50.9", "Heart failure, unspecified", "Cardiology", 0.70),
    ("I10", "Essential (primary) hypertension", "Internal Medicine", 0.10),
    ("E11.9", "Type 2 diabetes mellitus without complications", "Internal Medicine", 0.15),
    ("J18.9", "Pneumonia, unspecified organism", "Pulmonology", 0.65),
    ("J44.1", "COPD with acute exacerbation", "Pulmonology", 0.60),
    ("S72.0", "Fracture of neck of femur", "Orthopedics", 0.98),
    ("M17.1", "Primary gonarthrosis, unilateral", "Orthopedics", 0.40),
    ("K35.8", "Acute appendicitis, other and unspecified", "General Surgery", 0.95),
    ("N39.0", "Urinary tract infection, site not specified", "Internal Medicine", 0.30),
    ("F32.9", "Depressive episode, unspecified", "Psychiatry", 0.35),
    ("C34.9", "Malignant neoplasm of bronchus or lung, unspecified", "Oncology", 0.80),
]

# LOINC code, display, unit, normal mean, standard deviation
VITALS = [
    ("8867-4", "Heart rate", "/min", 78, 12),
    ("8480-6", "Systolic blood pressure", "mm[Hg]", 128, 17),
    ("8462-4", "Diastolic blood pressure", "mm[Hg]", 80, 10),
    ("39156-5", "Body mass index", "kg/m2", 27, 5),
]
HBA1C = ("4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood", "%", 7.2, 1.3)

ENCOUNTER_CLASS = {
    "IMP": "inpatient encounter",
    "AMB": "ambulatory",
    "EMER": "emergency",
}

START = date(2024, 1, 1)
END = date(2026, 6, 30)


def _uuid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _entry(resource: dict) -> dict:
    return {
        "fullUrl": f"urn:uuid:{resource['id']}",
        "resource": resource,
        "request": {"method": "POST", "url": resource["resourceType"]},
    }


def _random_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def _patient(rng: random.Random) -> dict:
    gender = rng.choice(["male", "female"])
    birth = _random_date(rng, date(1935, 1, 1), date(2006, 12, 31))
    return {
        "resourceType": "Patient",
        "id": _uuid(rng),
        "identifier": [{"system": "urn:example:hdw:mrn", "value": f"MRN{rng.randrange(10**7):07d}"}],
        "name": [{"family": rng.choice(LAST_NAMES), "given": [rng.choice(FIRST_NAMES[gender])]}],
        "gender": gender,
        "birthDate": birth.isoformat(),
        "address": [{"city": rng.choice(CITIES), "country": "DE"}],
    }


def _encounter(rng: random.Random, patient_id: str, diagnosis: tuple, start: datetime) -> dict:
    code, display, department, p_inpatient = diagnosis
    roll = rng.random()
    if roll < p_inpatient:
        enc_class = "IMP"
        end = start + timedelta(days=max(1, int(rng.gauss(6, 3))), hours=rng.randrange(1, 10))
    elif roll < p_inpatient + (1 - p_inpatient) / 2:
        enc_class = "EMER"
        end = start + timedelta(hours=rng.randrange(2, 9))
    else:
        enc_class = "AMB"
        end = start + timedelta(minutes=rng.choice([20, 30, 45, 60]))
    return {
        "resourceType": "Encounter",
        "id": _uuid(rng),
        "status": "finished",
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": enc_class,
            "display": ENCOUNTER_CLASS[enc_class],
        },
        "serviceType": {"text": department},
        "subject": {"reference": f"urn:uuid:{patient_id}"},
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "reasonCode": [{"coding": [{"system": "http://hl7.org/fhir/sid/icd-10", "code": code,
                                    "display": display}]}],
    }


def _condition(rng: random.Random, patient_id: str, encounter: dict, diagnosis: tuple) -> dict:
    code, display, _, _ = diagnosis
    return {
        "resourceType": "Condition",
        "id": _uuid(rng),
        "clinicalStatus": {"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/condition-clinical", "code": "active"}]},
        "code": {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10", "code": code, "display": display}]},
        "subject": {"reference": f"urn:uuid:{patient_id}"},
        "encounter": {"reference": f"urn:uuid:{encounter['id']}"},
        "onsetDateTime": encounter["period"]["start"],
    }


def _observation(rng: random.Random, patient_id: str, encounter: dict, spec: tuple, value: float) -> dict:
    code, display, unit, _, _ = spec
    return {
        "resourceType": "Observation",
        "id": _uuid(rng),
        "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": code, "display": display}]},
        "subject": {"reference": f"urn:uuid:{patient_id}"},
        "encounter": {"reference": f"urn:uuid:{encounter['id']}"},
        "effectiveDateTime": encounter["period"]["start"],
        "valueQuantity": {"value": value, "unit": unit, "system": "http://unitsofmeasure.org", "code": unit},
    }


def generate_patient_bundle(rng: random.Random) -> dict:
    """Build one transaction Bundle: a patient plus their encounters, diagnoses and vitals."""
    patient = _patient(rng)
    resources = [patient]

    # Each patient has a main chronic or acute problem plus occasional other visits.
    main = rng.choice(DIAGNOSES)
    visit_count = rng.randint(1, 5)
    when = datetime.combine(_random_date(rng, START, END), datetime.min.time()) + timedelta(
        hours=rng.randrange(7, 22))

    for _ in range(visit_count):
        if when.date() > END:
            break
        diagnosis = main if rng.random() < 0.7 else rng.choice(DIAGNOSES)
        encounter = _encounter(rng, patient["id"], diagnosis, when)
        resources.append(encounter)
        resources.append(_condition(rng, patient["id"], encounter, diagnosis))

        for spec in VITALS:
            value = round(max(spec[3] * 0.4, rng.gauss(spec[3], spec[4])), 1)
            resources.append(_observation(rng, patient["id"], encounter, spec, value))
        if diagnosis[0].startswith("E11"):
            value = round(max(4.5, rng.gauss(HBA1C[3], HBA1C[4])), 1)
            resources.append(_observation(rng, patient["id"], encounter, HBA1C, value))

        # Inpatients are sometimes readmitted soon after discharge; others return later.
        end = datetime.fromisoformat(encounter["period"]["end"])
        if encounter["class"]["code"] == "IMP" and rng.random() < 0.18:
            gap = timedelta(days=rng.randint(2, 29))
        else:
            gap = timedelta(days=rng.randint(31, 240))
        when = end + gap

    return {"resourceType": "Bundle", "id": _uuid(rng), "type": "transaction",
            "entry": [_entry(r) for r in resources]}


def generate(patients: int, out_dir: Path, seed: int = 42) -> list[Path]:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(patients):
        bundle = generate_patient_bundle(rng)
        path = out_dir / f"patient_{i:05d}.json"
        path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        paths.append(path)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patients", type=int, default=500)
    parser.add_argument("--out", type=Path, default=Path("data/fhir"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    paths = generate(args.patients, args.out, args.seed)
    print(f"Wrote {len(paths)} FHIR bundles to {args.out}")


if __name__ == "__main__":
    main()
