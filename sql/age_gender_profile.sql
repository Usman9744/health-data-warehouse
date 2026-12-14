-- Encounters by age band and gender.
SELECT CASE
           WHEN e.age_at_admission < 30 THEN '<30'
           WHEN e.age_at_admission < 45 THEN '30-44'
           WHEN e.age_at_admission < 60 THEN '45-59'
           WHEN e.age_at_admission < 75 THEN '60-74'
           ELSE '75+'
       END AS age_band,
       SUM(CASE WHEN p.gender = 'female' THEN 1 ELSE 0 END) AS female,
       SUM(CASE WHEN p.gender = 'male'   THEN 1 ELSE 0 END) AS male
FROM fact_encounter e
JOIN dim_patient p ON p.patient_key = e.patient_key
GROUP BY 1
ORDER BY 1;
