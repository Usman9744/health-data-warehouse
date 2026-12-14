"""Extract FHIR R4 Bundles, transform them into a star schema, load into a SQL database.

The target database comes from the DATABASE_URL environment variable, for example
    postgresql+psycopg://hdw:hdw@localhost:5432/hdw
and defaults to a local SQLite file, so the pipeline runs without any server.

Usage:
    python -m hdw.etl --input data/fhir
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

DEFAULT_DATABASE_URL = "sqlite:///data/warehouse.db"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
READMISSION_WINDOW = timedelta(days=30)

ICD10_CHAPTERS = [
    ("A", "B", "Infectious diseases"),
    ("C", "D", "Neoplasms and blood"),
    ("E", "E", "Endocrine and metabolic"),
    ("F", "F", "Mental and behavioural"),
    ("G", "H", "Nervous system, eye and ear"),
    ("I", "I", "Circulatory system"),
    ("J", "J", "Respiratory system"),
    ("K", "K", "Digestive system"),
    ("L", "L", "Skin"),
    ("M", "M", "Musculoskeletal system"),
    ("N", "N", "Genitourinary system"),
    ("O", "Q", "Pregnancy and congenital"),
    ("R", "R", "Symptoms and signs"),
    ("S", "T", "Injury and poisoning"),
    ("U", "Z", "Other"),
]


def icd10_chapter(code: str) -> str:
    letter = code[:1].upper()
    for first, last, name in ICD10_CHAPTERS:
        if first <= letter <= last:
            return name
    return "Unknown"


def _ref_id(reference: str) -> str:
    """Return the resource id from 'urn:uuid:<id>' or 'Patient/<id>'."""
    return reference.rsplit(":", 1)[-1].rsplit("/", 1)[-1]


def _date_key(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def _age(birth: date, on: date) -> int:
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def _first_coding(concept: dict) -> dict:
    return concept["coding"][0]


@dataclass
class Warehouse:
    """In-memory star schema, filled by transform() and written by load()."""

    dim_patient: list[dict] = field(default_factory=list)
    dim_date: list[dict] = field(default_factory=list)
    dim_department: list[dict] = field(default_factory=list)
    dim_diagnosis: list[dict] = field(default_factory=list)
    fact_encounter: list[dict] = field(default_factory=list)
    fact_observation: list[dict] = field(default_factory=list)

    TABLE_ORDER = ("dim_patient", "dim_date", "dim_department", "dim_diagnosis",
                   "fact_encounter", "fact_observation")


def read_bundles(input_dir: Path) -> Iterable[dict]:
    for path in sorted(input_dir.glob("*.json")):
        bundle = json.loads(path.read_text(encoding="utf-8"))
        if bundle.get("resourceType") != "Bundle":
            raise ValueError(f"{path} is not a FHIR Bundle")
        yield bundle


def transform(bundles: Iterable[dict]) -> Warehouse:
    wh = Warehouse()
    patient_keys: dict[str, int] = {}
    birth_dates: dict[str, date] = {}
    department_keys: dict[str, int] = {}
    diagnosis_keys: dict[str, int] = {}
    dates: set[date] = set()
    encounters: dict[str, dict] = {}
    encounter_diagnosis: dict[str, str] = {}
    observations: list[dict] = []

    def department_key(name: str) -> int:
        if name not in department_keys:
            department_keys[name] = len(department_keys) + 1
            wh.dim_department.append({"department_key": department_keys[name], "name": name})
        return department_keys[name]

    def diagnosis_key(coding: dict) -> int:
        code = coding["code"]
        if code not in diagnosis_keys:
            diagnosis_keys[code] = len(diagnosis_keys) + 1
            wh.dim_diagnosis.append({"diagnosis_key": diagnosis_keys[code], "icd10_code": code,
                                     "display": coding.get("display", code),
                                     "icd10_chapter": icd10_chapter(code)})
        return diagnosis_keys[code]

    for bundle in bundles:
        for entry in bundle.get("entry", []):
            res = entry["resource"]
            kind = res["resourceType"]
            if kind == "Patient":
                key = len(patient_keys) + 1
                patient_keys[res["id"]] = key
                birth = date.fromisoformat(res["birthDate"])
                birth_dates[res["id"]] = birth
                wh.dim_patient.append({
                    "patient_key": key, "fhir_id": res["id"], "gender": res["gender"],
                    "birth_date": birth, "city": (res.get("address") or [{}])[0].get("city"),
                })
            elif kind == "Encounter":
                encounters[res["id"]] = res
            elif kind == "Condition" and "encounter" in res:
                encounter_diagnosis.setdefault(_ref_id(res["encounter"]["reference"]), res["code"])
            elif kind == "Observation":
                observations.append(res)

    # Encounters: one fact row each, with length of stay and readmission flag.
    by_patient: dict[str, list[dict]] = defaultdict(list)
    for res in encounters.values():
        patient_id = _ref_id(res["subject"]["reference"])
        start = datetime.fromisoformat(res["period"]["start"])
        end = datetime.fromisoformat(res["period"]["end"])
        if end < start:
            raise ValueError(f"Encounter {res['id']} ends before it starts")
        concept = encounter_diagnosis.get(res["id"]) or res["reasonCode"][0]
        dates.update({start.date(), end.date()})
        row = {
            "fhir_id": res["id"],
            "patient_key": patient_keys[patient_id],
            "department_key": department_key(res.get("serviceType", {}).get("text", "Unknown")),
            "diagnosis_key": diagnosis_key(_first_coding(concept)),
            "admit_date_key": _date_key(start.date()),
            "discharge_date_key": _date_key(end.date()),
            "encounter_class": res["class"]["code"],
            "age_at_admission": _age(birth_dates[patient_id], start.date()),
            "length_of_stay_hours": round((end - start).total_seconds() / 3600, 2),
            "length_of_stay_days": (end.date() - start.date()).days,
            "readmitted_within_30d": 0,
            "_start": start, "_end": end,
        }
        by_patient[patient_id].append(row)

    for rows in by_patient.values():
        inpatient = sorted((r for r in rows if r["encounter_class"] == "IMP"), key=lambda r: r["_start"])
        for current, following in zip(inpatient, inpatient[1:]):
            if following["_start"] - current["_end"] <= READMISSION_WINDOW:
                current["readmitted_within_30d"] = 1

    all_rows = sorted((r for rows in by_patient.values() for r in rows), key=lambda r: (r["_start"], r["fhir_id"]))
    encounter_keys: dict[str, int] = {}
    for key, row in enumerate(all_rows, start=1):
        row.pop("_start")
        row.pop("_end")
        row["encounter_key"] = key
        encounter_keys[row["fhir_id"]] = key
        wh.fact_encounter.append(row)

    for key, res in enumerate(observations, start=1):
        coding = _first_coding(res["code"])
        effective = datetime.fromisoformat(res["effectiveDateTime"]).date()
        dates.add(effective)
        wh.fact_observation.append({
            "observation_key": key,
            "fhir_id": res["id"],
            "patient_key": patient_keys[_ref_id(res["subject"]["reference"])],
            "encounter_key": encounter_keys[_ref_id(res["encounter"]["reference"])],
            "date_key": _date_key(effective),
            "loinc_code": coding["code"],
            "display": coding.get("display", coding["code"]),
            "value": res["valueQuantity"]["value"],
            "unit": res["valueQuantity"]["unit"],
        })

    for d in sorted(dates):
        wh.dim_date.append({
            "date_key": _date_key(d), "full_date": d, "year": d.year,
            "quarter": (d.month - 1) // 3 + 1, "month": d.month,
            "year_month": f"{d.year:04d}-{d.month:02d}", "weekday": d.strftime("%A"),
        })
    return wh


def create_schema(engine: Engine) -> None:
    statements = [s.strip() for s in SCHEMA_PATH.read_text(encoding="utf-8").split(";")]
    with engine.begin() as conn:
        for statement in statements:
            lines = [ln for ln in statement.splitlines() if not ln.strip().startswith("--")]
            if "\n".join(lines).strip():
                conn.execute(text(statement))


def load(engine: Engine, wh: Warehouse) -> dict[str, int]:
    create_schema(engine)
    counts = {}
    with engine.begin() as conn:
        for table in Warehouse.TABLE_ORDER:
            rows = getattr(wh, table)
            if rows:
                columns = list(rows[0])
                sql = text(f"INSERT INTO {table} ({', '.join(columns)}) "
                           f"VALUES ({', '.join(':' + c for c in columns)})")
                conn.execute(sql, rows)
            counts[table] = len(rows)
    return counts


def database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


def get_engine(url: str | None = None) -> Engine:
    url = url or database_url()
    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url)


def run(input_dir: Path, url: str | None = None) -> dict[str, int]:
    return load(get_engine(url), transform(read_bundles(input_dir)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=Path("data/fhir"))
    args = parser.parse_args()
    counts = run(args.input)
    for table, count in counts.items():
        print(f"{table:<18} {count:>7} rows")


if __name__ == "__main__":
    main()
