-- Type 2 diabetes patients and whether their most recent HbA1c (LOINC 4548-4) is above target (> 7.0 %).
WITH latest_hba1c AS (
    SELECT o.patient_key,
           o.value,
           ROW_NUMBER() OVER (PARTITION BY o.patient_key ORDER BY o.date_key DESC, o.observation_key DESC) AS rn
    FROM fact_observation o
    WHERE o.loinc_code = '4548-4'
)
SELECT CASE WHEN l.value > 7.0 THEN 'Above target (> 7.0 %)' ELSE 'At target (<= 7.0 %)' END AS hba1c_control,
       COUNT(*) AS patients,
       ROUND(CAST(AVG(l.value) AS NUMERIC), 2) AS avg_latest_hba1c
FROM latest_hba1c l
WHERE l.rn = 1
GROUP BY 1
ORDER BY 1;
