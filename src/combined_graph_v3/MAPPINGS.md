# Mappings: sources, confidence, coverage

Denominators are named explicitly:
- **unique codes**: distinct source codes
- **pairs**: visit–code records after de-duplication per (visit, source code)
- **records**: raw event rows
- **visits**: admissions with at least one item

Stage-1 coverage is computed *before* the training-frequency filter. The `mappings/*_map.parquet` tables list what is kept in the graph.
The figures are from the validated development build.

## Diagnoses and procedures → AHRQ CCS (single-level)

| Dataset | Source → target | Method | Confidence on edge (`conf`) | Coverage |
|---|---|---|---|---|
| MIMIC-IV ICD-9-CM | CCS | PyHealth 1.1.6 `CrossMap(ICD9CM, CCSCM)` (AHRQ CCS) | 1.0 `official_crosswalk` | 100% of 9,143 unique codes; 100% of 2.91M pairs |
| MIMIC-IV ICD-10-CM | CCS | `CrossMap(ICD10CM, CCSCM)` | 1.0 | 98.3% of 19,440 unique codes; 98.0% of 3.46M pairs |
| MIMIC-IV procedures (ICD-9/10-PCS) | CCS procedure | `CrossMap(ICD9PROC/ICD10PROC, CCSPROC)` | 1.0 | 98.7% of 14,911 unique; 99.8% of 0.86M pairs |
| MIMIC-III ICD-9-CM / ICD-9 proc. | CCS | same CrossMaps | 1.0 | dx 99.7% unique, 98.1% pairs; px 100% |
| INSPIRE ICD-10-CM (3-char only) | CCS | 3-char category → majority CCS among its US ICD-10-CM codes (`external/maps/icd10cm3_to_ccs.csv`); E14 → 49, I64 → 109 (Korean/retired categories) | purity of the majority (1.0 if unique); accepted only if ≥ 0.5 | 92.1% of 1,068 unique; 97.9% of 0.59M pairs; mapped-pair median purity 1.0 (mean 0.97) |
| INSPIRE ICD-10-PCS (5-char) | CCS procedure | 5-char prefix → majority CCS (`pcs5_to_ccspr.csv`) | purity, ≥ 0.5 | 72.2% of 2,289 unique; 97.7% of 0.13M pairs |

**ICD-9/ICD-10 compatibility.** Both versions map to the *same* single-level CCS categories (AHRQ provides CCS for
ICD-10 for continuity), so MIMIC-IV visits from before and after the 2015 transition share diagnosis nodes. The residual
category CCS 259 is removed, as in v2. The validator confirms that the MIMIC-IV labels and the split are identical to v2.

**Unmapped codes are preserved.** Each becomes a namespaced node (`ICD10CM:<code>`, `ICD10CM3:<cat>`, `ICD10PCS5:<prefix>`,
…) if it occurs in at least 5 **training** visits: 199 diagnosis and 124 procedure nodes in the dev build. Rarer unmapped codes are
dropped and counted in `build_report.json → concept_filter`. Namespaced nodes have no chapter edge.

**Chapters.** `dx_group` and `px_group` use the AHRQ CCS multi-level-1 ranges (hard-coded in `build_graph_v3.py`, CCS
1–258, 650–670 and 2601–2621 for diagnoses, 1–231 for procedures).

## HiRID APACHE groups

- Raw APACHE II (98–114) and APACHE IV (190–206) codes are mapped to the 18 unified groups of the HiRID-ICU-Benchmark
  (Yeche et al., NeurIPS Datasets & Benchmarks 2021, Table 7). This is a documented mapping. Codes come from the earliest record per
  stay, APACHE II first and IV as fallback. Coverage: 99.44% of stays (15 groups occur).
- APACHE groups are **not** turned into ICD diagnoses. They are an `apache_group` node type.
- **Bridge to CCS chapters**: a curated organ-system correspondence, so its confidence is low. It is a separate relation
  (`apache_dx_bridge`, `apache_px_bridge`) that training can drop. Bridged groups:
  - cardiovascular → circulatory
  - respiratory → respiratory
  - GI → digestive
  - neurologic → nervous
  - trauma → injury
  - metabolic → endocrine
  - hematologic → blood
  - renal surgical → genitourinary, and urinary operations
  - surgical groups → the matching operation chapter

  Not bridged: "other medical diseases" (sepsis, urogenital, intoxication and other combined) and "other surgical". The table is `mappings/apache_bridge.csv`.

## Medications

Node key = normalised generic name (v2 normaliser: lowercase, `*NF*` removed, non-alphanumerics collapsed, flushes dropped).
**The only cross-source merge is exact string equality.** No prefix or fuzzy matching is accepted.

| Source | merge_class | Rule | Confidence | Pairs | Kept in graph |
|---|---|---|---|---|---|
| MIMIC-IV | source_name_v2 | prescription name (v2 nodes) | high | 9.85M | 100% |
| MIMIC-III | source_name_v2 | same normaliser, same institution naming | high | 1.51M | 96.3% (MIMIC-III-only names never reach 5 *training* visits under `exclude`) |
| INSPIRE | source_generic_name | exact generic name | high | 1.53M | 100%; 60.5% of pairs fall on nodes shared with another dataset |
| HiRID | verified | curated brand → generic, merged only on exact equality | medium | 398,665 | 100% |
| HiRID | combination | curated combination product → combination name, exact equality | medium | 10,732 | 100% |
| HiRID | product_class | nutrition, fluids, blood products, analgesic mixtures → `hirid:` node | low | 32,217 | 100% |
| HiRID | uncertain | ingredient or salt unverified → `hirid:` node | low | 15,524 | 100% |
| HiRID | unmapped | no generic → `hirid:<product>` | none | 2,898 | 96.0% |

**Audit of the earlier `src/combined` brand table.** That table used prefix matching and contained errors that v3 corrects
(`hirid_brands_v3.py`):

| Product | Earlier mapping | Problem | v3 |
|---|---|---|---|
| Kalium Effervetten | potassium chloride | it is potassium citrate/bicarbonate | uncertain |
| Calcium Sandoz | calcium gluconate | calcium salt mixture | uncertain |
| Euphyllin N | aminophylline | theophylline preparation | uncertain |
| Insulatard | insulin | NPH insulin, not regular insulin | `insulin nph` |
| Magnesiocard | magnesium | magnesium aspartate | uncertain |
| Phoscap | sodium phosphate | salt not verified | uncertain |
| "Sodium nitro" | nitroprusside | truncated label | uncertain |
| Moduretic, Dyrenium comp. | single ingredient | combination products | combination |
| Zinacef (IV cefuroxime) | prefix match to "cefuroxime axetil" (oral) | different form | own node, no prefix |
| "sintetica" key | | manufacturer name | removed |

**Combination products.** MIMIC and HiRID combinations (piperacillin-tazobactam, amoxicillin-clavulanate,
sulfamethoxazole-trimethoprim, …) are single combination nodes. INSPIRE records the *components as separate rows*:
the `drug_name2/3` columns described in `schema.csv` are absent from the released `medications.csv.gz`. So INSPIRE
"piperacillin" and "tazobactam" are their own nodes, not merged with the MIMIC combination node. They connect through ATC
class nodes only. This is **unresolved**: a WHO combination-code → component table would be needed.

**Ingredients and classes (ATC).** Evidence per drug node, in `mappings/drug_atc.parquet`:
1. MIMIC nodes: NDC → ATC via PyHealth CrossMap, majority over NDCs (`external/maps/iv_v2node_atc5.csv`).
2. INSPIRE nodes: the record's WHO ATC code, modal over **training** rows.

HiRID-only nodes have no ATC evidence. Codes with 7 characters give `drug_ingredient` (ATC-5) edges; codes with at least 4 give `drug_class` (ATC-3)
edges. 89.8% of drug nodes have a class. Of the 403 nodes with both MIMIC and INSPIRE evidence, the two agree for 89.6% at ATC-5, 90.6% at
ATC-4 and 91.8% at ATC-3. Disagreements are mostly multi-indication drugs (e.g. aspirin N02BA analgesic vs B01AC antiplatelet).
Both codes are kept as separate edges. The MIMIC majority vote in `iv_v2node_atc5.csv` was computed by the earlier external
pipeline over all MIMIC-IV prescriptions. It is a crosswalk attribute, not an outcome, and is documented as such.

## Labs (16 v2 tests)

| Dataset | Analyte / unit check | Conversion | Specimen notes |
|---|---|---|---|
| MIMIC-IV | item ids 50912 … 50893; dominant unit share 1.0 per item (stage-1 scan) | none | 50813 lactate is blood gas |
| MIMIC-III | same item ids; dominant `VALUEUOM` equal to MIMIC-IV for all 16 (validator) | none | same |
| INSPIRE | `parameters.csv` units: mg/dL, mmol/L (= mEq/L for monovalent ions), /nL (= K/µL), INR | none | **`hco3` is arterial blood-gas HCO3, so it is not merged with serum bicarbonate. INSPIRE bicarbonate is missing.** No magnesium. |
| HiRID | `hirid_workflow` mapping (20 variable ids → 15 labs). Factors checked against published constants (creatinine 1/88.4, BUN 2.80134, glucose 18.0156, bilirubin 1/17.1037, Mg 1/0.4114, Ca 1/0.2495, Hb and albumin 0.1) | applied by `hirid_workflow` | blood gas vs central lab for glucose, Hb and lactate, kept with a caveat; arterial bicarbonate not mapped |

**Lab-state thresholds.**
- **Source:** MIMIC-IV `labevents.ref_range_lower/upper`, the hospital's own reference ranges. The value used is the median over **training** admissions,
  written to `preprocessing.json`. Applied to the last value per visit, recovered from the v2-scaled feature.
- **Sides skipped:** a side is skipped if its threshold lies outside the v2 1st/99th-percentile clipping bounds, because it then can't be resolved. In the dev build these are high
  hemoglobin, low bilirubin, high albumin, low lactate and low INR, giving 27 states.
- **Limitations:** the ranges are single-institution, and sex-specific ranges are collapsed to the median (e.g. hemoglobin low = 13.7).
  The glucose upper limit of 100 mg/dL is a fasting range. **Alternative not implemented:** training-set quantile thresholds.

## Unresolved concepts (summary)

- INSPIRE combination components vs MIMIC combination nodes (see above).
- HiRID-only drugs have no ATC evidence (e.g. metamizole), so they have no ingredient or class edges.
- Rare unmapped ICD codes (< 5 training visits) are dropped (counts in `build_report.json`).
- INSPIRE ICD-10-PCS prefixes with purity < 0.5 are kept only as namespaced nodes, if frequent enough.
