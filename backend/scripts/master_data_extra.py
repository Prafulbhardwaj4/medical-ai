"""Starter seed: common generics and tests. EVERY SCHEDULE HERE IS UNVERIFIED and shows as "Rx - verify"
until the Super Admin marks it verified=yes (Master catalogs > Export CSV, check, Import CSV)."""

# generic | strength | form | schedule | category | brand names (; separated)
_MEDICINES = """
Paracetamol|650mg|Tablet|otc|Analgesic|Dolo;Calpol
Paracetamol|100mg/ml|Drops|otc|Analgesic|
Paracetamol|250mg/5ml|Syrup|otc|Analgesic|
Paracetamol|150mg/ml|Injection|h|Analgesic|
Ibuprofen|100mg/5ml|Syrup|h|Analgesic|
Diclofenac|50mg|Tablet|h|Analgesic|Voveran
Diclofenac|75mg|Injection|h|Analgesic|
Diclofenac|1%|Gel|h|Analgesic|
Aceclofenac|100mg|Tablet|h|Analgesic|Zerodol
Naproxen|500mg|Tablet|h|Analgesic|
Mefenamic Acid|250mg|Tablet|h|Analgesic|Meftal
Etoricoxib|90mg|Tablet|h|Analgesic|
Aspirin|75mg|Tablet|h|Antiplatelet|Ecosprin
Clopidogrel|75mg|Tablet|h|Antiplatelet|
Pantoprazole|40mg|Injection|h|PPI|
Omeprazole|20mg|Capsule|h|PPI|Omez
Rabeprazole|20mg|Tablet|h|PPI|Razo
Esomeprazole|40mg|Tablet|h|PPI|
Famotidine|20mg|Tablet|h|Antacid|
Sucralfate|1g/10ml|Suspension|h|Antacid|
Domperidone|10mg|Tablet|h|Antiemetic|Domstal
Ondansetron|2mg/ml|Injection|h|Antiemetic|Emeset
Ondansetron|2mg/5ml|Syrup|h|Antiemetic|
Metoclopramide|10mg|Tablet|h|Antiemetic|Perinorm
Dicyclomine|10mg|Tablet|h|Antispasmodic|
Drotaverine|40mg|Tablet|h|Antispasmodic|Drotin
Hyoscine Butylbromide|10mg|Tablet|h|Antispasmodic|Buscopan
Lactulose|10g/15ml|Syrup|h|Laxative|Duphalac
Bisacodyl|5mg|Tablet|h|Laxative|Dulcolax
Oral Rehydration Salts|sachet|Sachet|otc|Rehydration|
Zinc|20mg|Tablet|otc|Supplement|
Loperamide|2mg|Capsule|h|Antidiarrhoeal|
Albendazole|400mg|Tablet|h|Anthelmintic|Zentel
Cefixime|200mg|Tablet|h1|Antibiotic|Taxim-O;Zifi
Cefpodoxime|200mg|Tablet|h1|Antibiotic|
Cefuroxime|500mg|Tablet|h|Antibiotic|
Cefalexin|500mg|Capsule|h|Antibiotic|
Cefotaxime|1g|Injection|h1|Antibiotic|
Amoxicillin|125mg/5ml|Syrup|h|Antibiotic|Mox
Amoxicillin + Clavulanic Acid|200mg/28.5mg/5ml|Syrup|h|Antibiotic|Augmentin;Clavam
Azithromycin|200mg/5ml|Suspension|h|Antibiotic|Azithral
Clarithromycin|500mg|Tablet|h|Antibiotic|
Doxycycline|100mg|Capsule|h|Antibiotic|
Ofloxacin|200mg|Tablet|h|Antibiotic|
Norfloxacin|400mg|Tablet|h|Antibiotic|Norflox
Metronidazole|400mg|Tablet|h|Antibiotic|Flagyl;Metrogyl
Nitrofurantoin|100mg|Capsule|h|Antibiotic|
Gentamicin|80mg|Injection|h|Antibiotic|
Amikacin|500mg|Injection|h|Antibiotic|
Meropenem|1g|Injection|h1|Antibiotic|
Fluconazole|150mg|Tablet|h|Antifungal|
Itraconazole|100mg|Capsule|h|Antifungal|
Clotrimazole|1%|Cream|h|Antifungal|Candid
Terbinafine|1%|Cream|h|Antifungal|
Acyclovir|400mg|Tablet|h|Antiviral|
Oseltamivir|75mg|Capsule|h1|Antiviral|
Hydroxychloroquine|200mg|Tablet|h|Antimalarial|
Artemether + Lumefantrine|80mg/480mg|Tablet|h|Antimalarial|
Permethrin|5%|Cream|h|Scabies|
Ivermectin|12mg|Tablet|h|Anthelmintic|
Levocetirizine|5mg|Tablet|h|Antihistamine|
Levocetirizine|2.5mg/5ml|Syrup|h|Antihistamine|
Fexofenadine|120mg|Tablet|h|Antihistamine|Allegra
Chlorpheniramine|4mg|Tablet|h|Antihistamine|
Montelukast|10mg|Tablet|h|Respiratory|
Montelukast + Levocetirizine|10mg/5mg|Tablet|h|Respiratory|Montair-LC
Salbutamol|2.5mg|Other|h|Respiratory|Asthalin
Levosalbutamol|1.25mg|Other|h|Respiratory|Levolin
Ipratropium|500mcg|Other|h|Respiratory|
Budesonide|0.5mg|Other|h|Respiratory|Budecort
Formoterol + Budesonide|6mcg/200mcg|Inhaler|h|Respiratory|Foracort
Ambroxol|30mg/5ml|Syrup|h|Respiratory|
Dextromethorphan|10mg/5ml|Syrup|h|Cough|
Xylometazoline|0.1%|Drops|h|Nasal|Otrivin
Prednisolone|10mg|Tablet|h|Steroid|Wysolone
Methylprednisolone|16mg|Tablet|h|Steroid|
Dexamethasone|4mg/ml|Injection|h|Steroid|
Hydrocortisone|100mg|Injection|h|Steroid|
Mometasone|0.1%|Cream|h|Steroid|
Metformin|1000mg|Tablet|h|Antidiabetic|Glycomet
Glimepiride|1mg|Tablet|h|Antidiabetic|Amaryl
Glimepiride|2mg|Tablet|h|Antidiabetic|
Gliclazide|80mg|Tablet|h|Antidiabetic|
Sitagliptin|100mg|Tablet|h|Antidiabetic|
Vildagliptin|50mg|Tablet|h|Antidiabetic|
Teneligliptin|20mg|Tablet|h|Antidiabetic|
Dapagliflozin|10mg|Tablet|h|Antidiabetic|
Pioglitazone|15mg|Tablet|h|Antidiabetic|
Human Insulin Regular|40IU/ml|Injection|h|Antidiabetic|
Insulin Glargine|100IU/ml|Injection|h|Antidiabetic|Lantus
Amlodipine|2.5mg|Tablet|h|Antihypertensive|Amlong
Telmisartan|20mg|Tablet|h|Antihypertensive|Telma
Telmisartan + Amlodipine|40mg/5mg|Tablet|h|Antihypertensive|
Telmisartan + Hydrochlorothiazide|40mg/12.5mg|Tablet|h|Antihypertensive|
Losartan|50mg|Tablet|h|Antihypertensive|
Olmesartan|20mg|Tablet|h|Antihypertensive|
Ramipril|5mg|Tablet|h|Antihypertensive|
Enalapril|5mg|Tablet|h|Antihypertensive|
Atenolol|50mg|Tablet|h|Antihypertensive|
Metoprolol|50mg|Tablet|h|Antihypertensive|
Cilnidipine|10mg|Tablet|h|Antihypertensive|
Furosemide|40mg|Tablet|h|Diuretic|Lasix
Torsemide|10mg|Tablet|h|Diuretic|Dytor
Spironolactone|25mg|Tablet|h|Diuretic|Aldactone
Hydrochlorothiazide|12.5mg|Tablet|h|Diuretic|
Atorvastatin|20mg|Tablet|h|Statin|Atorva
Rosuvastatin|10mg|Tablet|h|Statin|Rosuvas
Isosorbide Mononitrate|20mg|Tablet|h|Cardiac|
Nitroglycerin|2.6mg|Tablet|h|Cardiac|
Digoxin|0.25mg|Tablet|h|Cardiac|
Warfarin|5mg|Tablet|h|Anticoagulant|
Enoxaparin|40mg/0.4ml|Injection|h|Anticoagulant|Clexane
Levothyroxine|25mcg|Tablet|h|Thyroid|Thyronorm
Levothyroxine|50mcg|Tablet|h|Thyroid|Thyronorm;Eltroxin
Levothyroxine|100mcg|Tablet|h|Thyroid|
Iron + Folic Acid|100mg/0.5mg|Tablet|otc|Supplement|
Folic Acid|5mg|Tablet|h|Supplement|
Calcium + Vitamin D3|500mg/250IU|Tablet|otc|Supplement|Shelcal
Cholecalciferol|60000IU|Capsule|h|Supplement|
Methylcobalamin|1500mcg|Tablet|h|Supplement|
Vitamin B Complex|standard|Tablet|otc|Supplement|Becosules
Ascorbic Acid|500mg|Tablet|otc|Supplement|Limcee
Progesterone|200mg|Capsule|h|Gynaecology|Susten
Norethisterone|5mg|Tablet|h|Gynaecology|
Tranexamic Acid|500mg|Tablet|h|Gynaecology|
Oxytocin|5IU/ml|Injection|h|Obstetrics|
Magnesium Sulphate|50%|Injection|h|Obstetrics|
Labetalol|100mg|Tablet|h|Obstetrics|
Escitalopram|10mg|Tablet|h|Psychiatry|
Sertraline|50mg|Tablet|h|Psychiatry|
Fluoxetine|20mg|Capsule|h|Psychiatry|
Amitriptyline|10mg|Tablet|h|Psychiatry|
Olanzapine|5mg|Tablet|h|Psychiatry|
Risperidone|2mg|Tablet|h|Psychiatry|
Clonazepam|0.5mg|Tablet|h1|Sedative|
Lorazepam|1mg|Tablet|h|Sedative|
Phenytoin|100mg|Tablet|h|Antiepileptic|Eptoin
Sodium Valproate|500mg|Tablet|h|Antiepileptic|
Levetiracetam|500mg|Tablet|h|Antiepileptic|
Pregabalin|75mg|Capsule|h|Neuropathic|
Gabapentin|300mg|Capsule|h|Neuropathic|
Betahistine|16mg|Tablet|h|Vertigo|Vertin
Cinnarizine|25mg|Tablet|h|Vertigo|Stugeron
Tamsulosin|0.4mg|Capsule|h|Urology|
Allopurinol|100mg|Tablet|h|Gout|
Febuxostat|40mg|Tablet|h|Gout|
Ciprofloxacin|0.3%|Drops|h|Eye and ear|
Moxifloxacin|0.5%|Drops|h|Eye|
Carboxymethylcellulose|0.5%|Drops|otc|Eye|
Timolol|0.5%|Drops|h|Eye|
Mupirocin|2%|Ointment|h|Skin|T-Bact
Fusidic Acid|2%|Cream|h|Skin|
Povidone Iodine|5%|Ointment|otc|Antiseptic|Betadine
Silver Sulfadiazine|1%|Cream|h|Burns|
Chlorhexidine|0.2%|Other|otc|Dental|
Tetanus Toxoid|0.5ml|Injection|h|Vaccine|
"""

# name | category | other names
_TESTS = """
Haemoglobin|Haematology|Hb
Total Leucocyte Count (TLC)|Haematology|TLC
Differential Leucocyte Count (DLC)|Haematology|DLC
Platelet Count|Haematology|
Peripheral Blood Smear|Haematology|PBS
Reticulocyte Count|Haematology|
Absolute Eosinophil Count|Haematology|AEC
Blood Group and Rh Typing|Haematology|Blood Group
Bleeding Time and Clotting Time|Coagulation|BT CT
Prothrombin Time (PT/INR)|Coagulation|PT, INR
Activated Partial Thromboplastin Time|Coagulation|APTT
D-Dimer|Coagulation|
Oral Glucose Tolerance Test|Biochemistry|OGTT, GTT
Serum Electrolytes|Biochemistry|Electrolytes
Serum Sodium|Biochemistry|
Serum Potassium|Biochemistry|
Serum Calcium|Biochemistry|
Serum Magnesium|Biochemistry|
Serum Phosphorus|Biochemistry|
Serum Bilirubin|Biochemistry|Bilirubin
SGOT (AST)|Biochemistry|AST
Alkaline Phosphatase|Biochemistry|ALP
Gamma GT|Biochemistry|GGT
Total Protein and Albumin|Biochemistry|
Total Cholesterol|Biochemistry|
Serum Triglycerides|Biochemistry|
Serum Amylase|Biochemistry|
Serum Lipase|Biochemistry|
Serum Iron Studies|Biochemistry|Iron Profile, TIBC
Serum Ferritin|Biochemistry|Ferritin
Urine Microalbumin|Biochemistry|Microalbuminuria
24 Hour Urine Protein|Biochemistry|
Troponin I|Cardiac|Trop I
Troponin T|Cardiac|Trop T
CK-MB|Cardiac|
NT-proBNP|Cardiac|BNP
Electrocardiogram (ECG)|Cardiac|ECG, EKG
2D Echocardiography|Cardiac|2D Echo, Echo
Treadmill Test|Cardiac|TMT
Free T3 and Free T4|Hormones|FT3 FT4
Serum Cortisol|Hormones|
Serum Prolactin|Hormones|
FSH and LH|Hormones|
Serum Testosterone|Hormones|
Serum Insulin|Hormones|
Beta hCG|Hormones|
Urine Pregnancy Test|Hormones|UPT
Prostate Specific Antigen|Tumour markers|PSA
CA-125|Tumour markers|
C-Reactive Protein|Serology|CRP
Rheumatoid Factor|Serology|RA Factor
Anti-CCP|Serology|
Antinuclear Antibody|Serology|ANA
ASO Titre|Serology|ASLO
HBsAg|Serology|Hepatitis B
Anti-HCV|Serology|HCV
VDRL|Serology|
Dengue IgM and IgG|Serology|Dengue Serology
Malaria Antigen|Serology|Malaria Card Test
Malaria Parasite Smear|Microbiology|MP Smear
Typhi Dot|Serology|Typhidot
Chikungunya IgM|Serology|
Scrub Typhus IgM|Serology|
Leptospira IgM|Serology|
Blood Culture and Sensitivity|Microbiology|Blood Culture
Urine Culture and Sensitivity|Microbiology|Urine Culture
Sputum AFB|Microbiology|AFB Smear
CBNAAT for TB|Microbiology|GeneXpert
Throat Swab Culture|Microbiology|
Pus Culture and Sensitivity|Microbiology|
Stool Routine|Clinical pathology|
Stool Occult Blood|Clinical pathology|
Semen Analysis|Clinical pathology|
Pap Smear|Cytology|
FNAC|Cytology|
Biopsy Histopathology|Histopathology|HPE
Mantoux Test|Other|Tuberculin Test
Pulmonary Function Test|Other|PFT, Spirometry
Audiometry|Other|
Upper GI Endoscopy|Procedure|Endoscopy
Colonoscopy|Procedure|
"""


def _rows(block):
    return [line.split("|") for line in block.strip().splitlines()]


def _medicine(generic, strength, form, schedule, category, brands):
    solid = form in ("Tablet", "Capsule")
    return {"generic_name": generic, "strength": strength, "dosage_form": form, "schedule": schedule,
            "category": category, "brand_names": brands, "default_pack_size": 10 if solid else 1,
            "default_billing_mode": "per_pack" if solid else "per_unit", "gst_percent": 5, "hsn_code": "3004"}


EXTRA_MEDICINES = [_medicine(*r) for r in _rows(_MEDICINES)]
EXTRA_TESTS = [{"test_name": n, "category": c, "aliases": a} for n, c, a in _rows(_TESTS)]