-- Inpatient KPIs per department: cases, average length of stay, 30-day readmission rate.
SELECT dep.name AS department,
       COUNT(*) AS inpatient_cases,
       ROUND(CAST(AVG(e.length_of_stay_days) AS NUMERIC), 1) AS avg_length_of_stay_days,
       ROUND(CAST(100.0 * SUM(e.readmitted_within_30d) / COUNT(*) AS NUMERIC), 1) AS readmission_rate_pct
FROM fact_encounter e
JOIN dim_department dep ON dep.department_key = e.department_key
WHERE e.encounter_class = 'IMP'
GROUP BY dep.name
ORDER BY inpatient_cases DESC;
