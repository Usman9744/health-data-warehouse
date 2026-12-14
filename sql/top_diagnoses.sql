-- Most frequent diagnoses (ICD-10) across all encounters.
SELECT dx.icd10_code,
       dx.display,
       dx.icd10_chapter,
       COUNT(*) AS encounters,
       COUNT(DISTINCT e.patient_key) AS patients
FROM fact_encounter e
JOIN dim_diagnosis dx ON dx.diagnosis_key = e.diagnosis_key
GROUP BY dx.icd10_code, dx.display, dx.icd10_chapter
ORDER BY encounters DESC
LIMIT 10;
