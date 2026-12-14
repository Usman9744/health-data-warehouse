-- Encounters per month, split by encounter class (inpatient, emergency, ambulatory).
SELECT d.year_month,
       SUM(CASE WHEN e.encounter_class = 'IMP'  THEN 1 ELSE 0 END) AS inpatient,
       SUM(CASE WHEN e.encounter_class = 'EMER' THEN 1 ELSE 0 END) AS emergency,
       SUM(CASE WHEN e.encounter_class = 'AMB'  THEN 1 ELSE 0 END) AS ambulatory
FROM fact_encounter e
JOIN dim_date d ON d.date_key = e.admit_date_key
GROUP BY d.year_month
ORDER BY d.year_month;
