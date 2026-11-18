# MIMIC-III 1.4 with the same pipeline

`convert_mimic3.py` rewrites MIMIC-III into the MIMIC-IV `hosp` file layout our code reads
(admissions, patients, diagnoses/procedures with `icd_version = 9`, prescriptions, labs), so
steps 1-5, `train.py` and `src/newmodel` run on MIMIC-III **unchanged**, in a separate folder
(`MIGHTEHR_BASE=~/lpes/mightehr_m3`). MIMIC-IV data and results are never touched.

`run_m3.sh` (one Slurm job, resumable, resubmits itself) runs: convert -> steps 1-5 ->
v1 faithful + leak-free (paper setting for MIMIC-III: lr 3e-4, 1,000 epochs) -> v2 with 3 seeds -> evaluation.

```bash
sbatch ~/lpes/mightehr/src/mimic3/run_m3.sh
```

Paper reference (MiGHT-EHR, MIMIC-III): 46,520 patients, 58,976 visits, 6,984 diagnosis codes -> 281 CCS,
2,032 procedure codes -> 221 CCS, 4,204 drug codes, 351 drug labels; 9,718 mortality/readmission,
44,407 length-of-stay and 14,142 drug-recommendation visits. Results: mortality 75.54 / 14.68,
readmission 80.19 / 86.88, length of stay 42.22 / 79.99 / 35.57, drugs 94.90 / 41.90 / 68.14.

Caveats: MIMIC-III and MIMIC-IV come from the same hospital and overlap in 2008-2012, so MIMIC-III is a
second cohort, not an independent external test. MIMIC-III includes newborns (age 0).
