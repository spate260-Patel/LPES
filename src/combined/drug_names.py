"""Drug-name harmonisation for the combined graph.

All drug nodes are keyed by a normalised English generic name (the MIMIC-IV v2 convention).
  match(name)          exact v2 node -> most frequent v2 node that starts with "<name> " -> None
  hirid_generic(name)  Swiss brand / German product name (HiRID pharma reference) -> English generic
Names that match no v2 node become NEW shared nodes keyed by their generic, so INSPIRE and HiRID can share
them (e.g. metamizole, urapidil). The brand table covers the HiRID products used in >= ~40 stays.
"""
import re
import pandas as pd

def norm(s):
    s = str(s).lower().replace("*nf*", "")
    s = re.sub(r"[^a-z0-9]+", " ", s.replace("ä", "a").replace("ö", "o").replace("ü", "u").replace("é", "e"))
    return s.strip()

# HiRID brand / product prefix (normalised) -> English generic. Longest prefix wins.
HIRID_BRANDS = {
    "fentanyl": "fentanyl", "fentanyl pca": "fentanyl", "durogesic": "fentanyl patch", "liquemin": "heparin",
    "calciparine": "heparin", "disoprivan": "propofol", "magnesium sulfat": "magnesium sulfate",
    "magnesiocard": "magnesium", "perfalgan": "acetaminophen", "dafalgan": "acetaminophen", "benuron": "acetaminophen",
    "zinacef": "cefuroxime", "aspirin": "aspirin", "aspegic": "aspirin", "novalgin": "metamizole",
    "noradrenalin": "norepinephrine", "adrenalin": "epinephrine", "lasix": "furosemide", "dormicum": "midazolam",
    "intravenous blood transfusion of packed cells": "packed red blood cells",
    "transfusion of plasma": "fresh frozen plasma", "platelet transfusion": "platelet transfusion",
    "benerva": "thiamine", "lopirin": "captopril", "captopril": "captopril",
    "insulin actrapid": "insulin", "insulin novorapid": "insulin aspart", "insulin lantus": "insulin glargine",
    "insulin insulatard": "insulin", "kalium chlorid": "potassium chloride", "kalium effervetten": "potassium chloride",
    "kcl": "potassium chloride", "k cl": "potassium chloride", "kalium phosphat": "potassium phosphate",
    "k pi": "potassium phosphate", "ebrantil": "urapidil", "beloc zok": "metoprolol succinate", "beloc": "metoprolol",
    "sodium nitro": "nitroprusside sodium", "nitriate": "nitroprusside sodium", "nipruss": "nitroprusside sodium",
    "nitroprussiat": "nitroprusside sodium", "isosource": "enteral nutrition", "novasource": "enteral nutrition",
    "nepro": "enteral nutrition", "survimed": "enteral nutrition", "smofkabiven": "parenteral nutrition",
    "nutriflex": "parenteral nutrition", "augmentin": "amoxicillin clavulanate", "clamoxyl": "amoxicillin",
    "dobutrex": "dobutamine", "atrovent": "ipratropium bromide", "tracrium": "atracurium", "esmeron": "rocuronium",
    "norcuron": "vecuronium", "ventolin": "albuterol", "trandate": "labetalol", "phoscap": "sodium phosphate",
    "cordarone": "amiodarone", "haldol": "haloperidol", "plavix": "clopidogrel", "keppra": "levetiracetam",
    "vancocin": "vancomycin", "cepimex": "cefepime", "cefepime": "cefepime", "calcium sandoz": "calcium gluconate",
    "calciumchlorid": "calcium chloride", "ca acetat": "calcium acetate", "tazobac": "piperacillin tazobactam",
    "piperacillin tazobactam": "piperacillin tazobactam", "trace elements": "trace elements", "torem": "torsemide",
    "solu cortef": "hydrocortisone", "hydrocortone": "hydrocortisone", "metronidazole": "metronidazole",
    "flagyl": "metronidazole", "mephameson": "dexamethasone", "fortecortin": "dexamethasone", "morphin": "morphine",
    "pca morphin": "morphine", "becozym": "vitamin b complex", "becotal": "vitamin b complex",
    "solumedrol": "methylprednisolone", "solu medrol": "methylprednisolone", "lisinopril": "lisinopril",
    "zestril": "lisinopril", "temesta": "lorazepam", "anexate": "flumazenil", "euthyrox": "levothyroxine",
    "eltroxin": "levothyroxine", "thyrotardin": "liothyronine", "glucose": "dextrose", "perlinganit": "nitroglycerin",
    "nitroderm": "nitroglycerin", "narcan": "naloxone", "norvasc": "amlodipine", "amlodipin": "amlodipine",
    "rocephin": "ceftriaxone", "nepresol": "hydralazine", "catapresan": "clonidine", "cyklokapron": "tranexamic acid",
    "dyrenium": "triamterene", "aldactone": "spironolactone", "soldactone": "spironolactone", "protamin": "protamine",
    "meronem": "meropenem", "rivotril": "clonazepam", "fraxiparine": "nadroparin", "clexane": "enoxaparin",
    "minirin": "desmopressin", "corotrop": "milrinone", "remeron": "mirtazapine", "pentothal": "thiopental",
    "euphyllin": "aminophylline", "aminophyllin": "aminophylline", "klacid": "clarithromycin",
    "garamycin": "gentamicin", "obracin": "tobramycin", "na bicarbonat": "sodium bicarbonate",
    "nimotop": "nimodipine", "prednison": "prednisone", "atropine": "atropine", "phenhydan": "phenytoin",
    "metolazon": "metolazone", "loniten": "minoxidil", "tavegyl": "clemastine", "cardura": "doxazosin",
    "seropram": "citalopram", "citalopram": "citalopram", "kefzol": "cefazolin", "diflucan": "fluconazole",
    "moduretic": "amiloride", "ketalar": "ketamine", "seroquel": "quetiapine", "quetiapin": "quetiapine",
    "zovirax": "acyclovir", "ampho moronal": "amphotericin b", "ambisome": "amphotericin b",
    "orfiril": "valproic acid", "dexdor": "dexmedetomidine", "digoxin": "digoxin",
    "ii vii ix x c s beriplex": "prothrombin complex concentrate", "bactrim": "sulfamethoxazole trimethoprim",
    "dipiperon": "pipamperone", "lyrica": "pregabalin", "erythrocin": "erythromycin", "floxapen": "flucloxacillin",
    "brilique": "ticagrelor", "madopar": "levodopa benserazide", "methadon": "methadone", "pulmicort": "budesonide",
    "symbicort": "budesonide formoterol", "distraneurin": "clomethiazole", "krenosin": "adenosine",
    "efient": "prasugrel", "nacl": "sodium chloride", "haemocomplettan": "fibrinogen", "rapifen": "alfentanil",
    "dalacin": "clindamycin", "tamiflu": "oseltamivir", "simdax": "levosimendan", "penicillin g": "penicillin g",
    "ultiva": "remifentanil", "topamax": "topiramate", "prograf": "tacrolimus", "dilatrend": "carvedilol",
    "ciproxin": "ciprofloxacin", "cosaar": "losartan", "ilomedin": "iloprost", "ventavis": "iloprost",
    "cellcept": "mycophenolate mofetil", "rimactan": "rifampin", "tora dol": "ketorolac", "risperdal": "risperidone",
    "valtrex": "valacyclovir", "nebilet": "nebivolol", "cancidas": "caspofungin", "sandimmun": "cyclosporine",
    "lamotrigin": "lamotrigine", "lamictal": "lamotrigine", "neo mercazole": "carbimazole", "inderal": "propranolol",
    "actilyse": "alteplase", "marcoumar": "phenprocoumon", "esmolol": "esmolol", "targin": "oxycodone naloxone",
    "florinef": "fludrocortisone", "tienam": "imipenem cilastatin", "saroten": "amitriptyline",
    "imurek": "azathioprine", "vibravenos": "doxycycline", "nozinan": "levomepromazine", "zyprexa": "olanzapine",
    "colidimin": "rifaximin", "glypressin": "terlipressin", "hydrocodon": "hydrocodone", "diamox": "acetazolamide",
    "pethidine": "meperidine", "xyzal": "levocetirizine", "efexor": "venlafaxine", "enatec": "enalapril",
    "cymevene": "ganciclovir", "atg fresenius": "antithymocyte globulin", "zoloft": "sertraline",
    "stilnox": "zolpidem", "creon": "pancrelipase", "pk merz": "amantadine", "reopro": "abciximab",
    "neupogen": "filgrastim", "octagam": "immune globulin", "vfend": "voriconazole", "vasopressin": "vasopressin",
    "pda": "epidural analgesia", "paravertebralblock": "regional anesthesia", "dequonal": "dequalinium",
    "viii haemate": "factor viii", "haemate": "factor viii", "sintetica": "atropine",
}
_KEYS = sorted(HIRID_BRANDS, key=len, reverse=True)

def hirid_generic(name):
    n = norm(name)
    if not n: return None
    for k in _KEYS:
        if n == k or n.startswith(k + " "):
            return HIRID_BRANDS[k]
    w = n.split()[0]
    return w if len(w) >= 4 and not w.isdigit() else None


class Matcher:
    """Map a generic name onto an existing v2 drug node (by name), else None."""
    def __init__(self, v2_names, counts):
        self.names = set(v2_names)
        cnt = pd.Series(counts).reindex(list(v2_names)).fillna(0)
        self.order = cnt.sort_values(ascending=False).index.tolist()     # most frequent first
        self.cache = {}

    def match(self, generic):
        if generic is None: return None
        g = norm(generic)
        if g in self.cache: return self.cache[g]
        r = g if g in self.names else next((n for n in self.order if n.startswith(g + " ")), None)
        self.cache[g] = r
        return r
