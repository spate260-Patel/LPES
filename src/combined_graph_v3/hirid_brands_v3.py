"""HiRID (Swiss) product name -> generic, with an explicit confidence class per entry.

Audited revision of src/combined/drug_names.py:HIRID_BRANDS. Corrections vs that table:
  Kalium Effervetten  potassium citrate/bicarbonate effervescent, NOT potassium chloride      -> uncertain
  Calcium Sandoz      calcium salt mixture, NOT calcium gluconate                              -> uncertain
  Euphyllin N         theophylline preparation, not plain aminophylline                       -> uncertain
  Insulatard          NPH (isophane) insulin, NOT regular insulin                             -> 'insulin nph'
  Magnesiocard        magnesium aspartate, not generic 'magnesium'                            -> uncertain
  Phoscap             phosphate supplement, salt not verified                                 -> uncertain
  Sodium nitro        truncated label in the HiRID reference ("Sodium nitro"), most likely nitroprusside -> uncertain
  Moduretic, Dyrenium comp.  combination products (amiloride/triamterene + hydrochlorothiazide) -> combination
  'sintetica' key removed (a manufacturer name, not a product).
Confidence classes and how build_graph_v3 uses them:
  verified       single-ingredient brand with an unambiguous generic: may merge into an identical v2 drug name
  combination    fixed-dose combination: may merge only into an identical v2 combination name
  product_class  nutrition, fluids, blood products, analgesic mixtures: own 'hirid:' node, never merged
  uncertain      salt/ingredient not verified: own 'hirid:' node, never merged
Brand -> generic equivalences are from the products' Swiss labelling (compendium.ch product names); they are curated,
not machine-verified, so every merge is recorded with method 'curated_brand_exact' in the drug mapping table."""

B = {}
def _add(cls, pairs):
    for k, g in pairs.items(): B[k] = (g, cls)

_add("verified", {
    "fentanyl": "fentanyl", "fentanyl pca": "fentanyl", "durogesic": "fentanyl patch", "liquemin": "heparin",
    "calciparine": "heparin", "disoprivan": "propofol", "magnesium sulfat": "magnesium sulfate",
    "perfalgan": "acetaminophen", "dafalgan": "acetaminophen", "benuron": "acetaminophen", "zinacef": "cefuroxime",
    "aspirin": "aspirin", "aspegic": "aspirin", "novalgin": "metamizole", "noradrenalin": "norepinephrine",
    "adrenalin": "epinephrine", "lasix": "furosemide", "dormicum": "midazolam", "benerva": "thiamine",
    "lopirin": "captopril", "captopril": "captopril", "insulin actrapid": "insulin", "insulin novorapid": "insulin aspart",
    "insulin lantus": "insulin glargine", "insulin insulatard": "insulin nph", "kalium chlorid": "potassium chloride",
    "kcl": "potassium chloride", "k cl": "potassium chloride", "kalium phosphat": "potassium phosphate",
    "k pi": "potassium phosphate", "ebrantil": "urapidil", "beloc zok": "metoprolol succinate", "beloc": "metoprolol",
    "nitriate": "nitroprusside sodium", "nipruss": "nitroprusside sodium", "nitroprussiat": "nitroprusside sodium",
    "clamoxyl": "amoxicillin", "dobutrex": "dobutamine", "atrovent": "ipratropium bromide", "tracrium": "atracurium",
    "esmeron": "rocuronium", "norcuron": "vecuronium", "ventolin": "albuterol", "trandate": "labetalol",
    "cordarone": "amiodarone", "haldol": "haloperidol", "plavix": "clopidogrel", "keppra": "levetiracetam",
    "vancocin": "vancomycin", "cepimex": "cefepime", "cefepime": "cefepime", "calciumchlorid": "calcium chloride",
    "ca acetat": "calcium acetate", "torem": "torsemide", "solu cortef": "hydrocortisone", "hydrocortone": "hydrocortisone",
    "metronidazole": "metronidazole", "flagyl": "metronidazole", "mephameson": "dexamethasone",
    "fortecortin": "dexamethasone", "morphin": "morphine", "pca morphin": "morphine", "solumedrol": "methylprednisolone",
    "solu medrol": "methylprednisolone", "lisinopril": "lisinopril", "zestril": "lisinopril", "temesta": "lorazepam",
    "anexate": "flumazenil", "euthyrox": "levothyroxine", "eltroxin": "levothyroxine", "thyrotardin": "liothyronine",
    "perlinganit": "nitroglycerin", "nitroderm": "nitroglycerin patch", "narcan": "naloxone", "norvasc": "amlodipine",
    "amlodipin": "amlodipine", "rocephin": "ceftriaxone", "nepresol": "hydralazine", "catapresan": "clonidine",
    "cyklokapron": "tranexamic acid", "aldactone": "spironolactone", "soldactone": "potassium canrenoate",
    "protamin": "protamine sulfate", "meronem": "meropenem", "rivotril": "clonazepam", "fraxiparine": "nadroparin",
    "clexane": "enoxaparin", "minirin": "desmopressin", "corotrop": "milrinone", "remeron": "mirtazapine",
    "pentothal": "thiopental", "aminophyllin": "aminophylline", "klacid": "clarithromycin", "garamycin": "gentamicin",
    "obracin": "tobramycin", "na bicarbonat": "sodium bicarbonate", "nimotop": "nimodipine", "prednison": "prednisone",
    "atropine": "atropine sulfate", "phenhydan": "phenytoin", "metolazon": "metolazone", "loniten": "minoxidil",
    "tavegyl": "clemastine", "cardura": "doxazosin", "seropram": "citalopram", "citalopram": "citalopram",
    "kefzol": "cefazolin", "diflucan": "fluconazole", "ketalar": "ketamine", "seroquel": "quetiapine",
    "quetiapin": "quetiapine", "zovirax": "acyclovir", "ampho moronal": "amphotericin b oral suspension",
    "ambisome": "amphotericin b liposomal", "orfiril": "valproate sodium", "dexdor": "dexmedetomidine",
    "digoxin": "digoxin", "ii vii ix x c s beriplex": "prothrombin complex concentrate", "dipiperon": "pipamperone",
    "lyrica": "pregabalin", "erythrocin": "erythromycin", "floxapen": "flucloxacillin", "brilique": "ticagrelor",
    "methadon": "methadone", "pulmicort": "budesonide", "distraneurin": "clomethiazole", "krenosin": "adenosine",
    "efient": "prasugrel", "haemocomplettan": "fibrinogen", "rapifen": "alfentanil", "dalacin": "clindamycin",
    "tamiflu": "oseltamivir", "simdax": "levosimendan", "penicillin g": "penicillin g", "ultiva": "remifentanil",
    "topamax": "topiramate", "prograf": "tacrolimus", "dilatrend": "carvedilol", "ciproxin": "ciprofloxacin",
    "cosaar": "losartan", "ilomedin": "iloprost", "ventavis": "iloprost", "cellcept": "mycophenolate mofetil",
    "rimactan": "rifampin", "tora dol": "ketorolac", "risperdal": "risperidone", "valtrex": "valacyclovir",
    "nebilet": "nebivolol", "cancidas": "caspofungin", "sandimmun": "cyclosporine", "lamotrigin": "lamotrigine",
    "lamictal": "lamotrigine", "neo mercazole": "carbimazole", "inderal": "propranolol", "actilyse": "alteplase",
    "marcoumar": "phenprocoumon", "esmolol": "esmolol", "florinef": "fludrocortisone", "saroten": "amitriptyline",
    "imurek": "azathioprine", "vibravenos": "doxycycline", "nozinan": "levomepromazine", "zyprexa": "olanzapine",
    "colidimin": "rifaximin", "glypressin": "terlipressin", "hydrocodon": "hydrocodone", "diamox": "acetazolamide",
    "pethidine": "meperidine", "xyzal": "levocetirizine", "efexor": "venlafaxine", "enatec": "enalapril",
    "cymevene": "ganciclovir", "atg fresenius": "antithymocyte globulin", "zoloft": "sertraline", "stilnox": "zolpidem",
    "pk merz": "amantadine", "reopro": "abciximab", "neupogen": "filgrastim", "octagam": "immune globulin",
    "vfend": "voriconazole", "vasopressin": "vasopressin", "viii haemate": "factor viii", "haemate": "factor viii",
    "dequonal": "dequalinium"})
_add("combination", {
    "augmentin": "amoxicillin clavulanate", "tazobac": "piperacillin tazobactam",
    "piperacillin tazobactam": "piperacillin tazobactam", "bactrim": "sulfamethoxazole trimethoprim",
    "madopar": "levodopa benserazide", "symbicort": "budesonide formoterol", "targin": "oxycodone naloxone",
    "tienam": "imipenem cilastatin", "moduretic": "amiloride hydrochlorothiazide",
    "dyrenium comp": "triamterene hydrochlorothiazide", "creon": "pancrelipase"})
_add("product_class", {
    "intravenous blood transfusion of packed cells": "packed red blood cells", "transfusion of plasma": "fresh frozen plasma",
    "platelet transfusion": "platelet transfusion", "isosource": "enteral nutrition", "novasource": "enteral nutrition",
    "nepro": "enteral nutrition", "survimed": "enteral nutrition", "smofkabiven": "parenteral nutrition",
    "nutriflex": "parenteral nutrition", "trace elements": "trace elements", "becozym": "vitamin b complex",
    "becotal": "vitamin b complex", "pda": "epidural analgesia mixture", "paravertebralblock": "regional anesthesia mixture",
    "glucose": "dextrose solution", "nacl": "sodium chloride solution"})
_add("uncertain", {
    "kalium effervetten": "potassium effervescent", "calcium sandoz": "calcium salt", "euphyllin": "theophylline preparation",
    "magnesiocard": "magnesium aspartate", "phoscap": "phosphate supplement", "sodium nitro": "sodium nitroprusside (truncated label)",
    "dyrenium": "triamterene"})
KEYS = sorted(B, key=len, reverse=True)

def lookup(normalised_name):
    """-> (generic, confidence_class, matched_key) or (None, 'unmapped', None)."""
    n = normalised_name
    for k in KEYS:
        if n == k or n.startswith(k + " "):
            g, c = B[k]; return g, c, k
    return None, "unmapped", None
