"""Clinical content used to fill consultations, lab results and ward notes."""
import random
import re

# category (check-in reason), complaint, diagnosis, medicines [(generic, strength, frequency, times/day, days)], tests, advice, followup
CASES = [
    ("Fever", "Fever with body ache for 2 days", "Viral fever", [("Paracetamol", "500mg", "Twice a day after food", 2, 3), ("Cetirizine", "10mg", "Once at night", 1, 5)], ["Complete Blood Count (CBC)"], "Plenty of fluids and rest.", "Review after 3 days if fever persists."),
    ("Fever", "High grade fever with chills, headache", "Suspected dengue", [("Paracetamol", "500mg", "Three times a day", 3, 4)], ["Dengue NS1 Antigen", "Complete Blood Count (CBC)"], "Avoid ibuprofen. Drink ORS. Return if bleeding or severe pain.", "Repeat CBC after 2 days."),
    ("Cough and cold", "Cough, sore throat and runny nose for 4 days", "Upper respiratory tract infection", [("Cetirizine", "10mg", "Once at night", 1, 5), ("Paracetamol", "500mg", "Twice a day", 2, 3), ("Azithromycin", "500mg", "Once a day", 1, 3)], [], "Warm saline gargles, steam inhalation.", "Review if no relief in 5 days."),
    ("Stomach pain", "Burning in upper abdomen after meals", "Gastritis", [("Pantoprazole", "40mg", "Once before breakfast", 1, 14), ("Ondansetron", "4mg", "Twice a day if nausea", 2, 3)], [], "Avoid spicy and oily food. Eat small, regular meals.", "Review after 2 weeks."),
    ("Diabetes follow-up", "Routine diabetes check, tired often", "Type 2 diabetes mellitus", [("Metformin", "500mg", "Twice a day after meals", 2, 30)], ["HbA1c", "Blood Sugar (Fasting)", "Lipid Profile"], "Low sugar diet, 30 minutes walk daily.", "Review with reports after 1 month."),
    ("Blood pressure", "Headache and dizziness, BP high at home", "Essential hypertension", [("Amlodipine", "5mg", "Once in the morning", 1, 30), ("Telmisartan", "40mg", "Once a day", 1, 30)], ["Kidney Function Test (KFT)", "Lipid Profile"], "Reduce salt. Check BP daily and note it down.", "Review after 2 weeks with BP chart."),
    ("Joint pain", "Knee pain on climbing stairs", "Osteoarthritis of knee", [("Ibuprofen", "400mg", "Twice a day after food", 2, 5), ("Pantoprazole", "40mg", "Once before breakfast", 1, 5)], ["Serum Uric Acid"], "Weight control, avoid sitting cross-legged.", "Review after 10 days."),
    ("Skin rash", "Itchy rash on forearms for a week", "Allergic dermatitis", [("Cetirizine", "10mg", "Once at night", 1, 7)], [], "Avoid soaps with fragrance. Keep skin moisturised.", "Review if rash spreads."),
    ("Loose motions", "Loose stools 5 times since yesterday", "Acute gastroenteritis", [("Ondansetron", "4mg", "Twice a day", 2, 2), ("Ciprofloxacin", "500mg", "Twice a day", 2, 3)], ["Urine Routine"], "ORS after every loose stool. Boiled water only.", "Return if blood in stool or no urine for 8 hours."),
    ("Breathlessness", "Wheezing at night, breathless on exertion", "Bronchial asthma", [("Salbutamol", "100mcg", "2 puffs when needed", 2, 15), ("Cetirizine", "10mg", "Once at night", 1, 10)], [], "Avoid dust and cold drinks. Carry inhaler always.", "Review after 2 weeks."),
    ("Tiredness", "Weakness and tiredness for a month", "Iron deficiency anaemia", [("Pantoprazole", "40mg", "Once before breakfast", 1, 10)], ["Complete Blood Count (CBC)", "Vitamin B12", "Vitamin D (25-OH)"], "Iron rich diet: greens, jaggery, dates.", "Review with reports in 1 week."),
    ("Thyroid", "Weight gain, feeling cold, hair fall", "Hypothyroidism (suspected)", [], ["Thyroid Profile (T3, T4, TSH)"], "Take tests fasting in the morning.", "Review with the thyroid report."),
    ("Urinary problem", "Burning urine and frequent urination", "Urinary tract infection", [("Ciprofloxacin", "500mg", "Twice a day", 2, 5), ("Paracetamol", "500mg", "If fever", 2, 2)], ["Urine Routine"], "Drink 3 litres of water daily.", "Review after 5 days."),
    ("Child fever", "Fever and cough in child since yesterday", "Acute febrile illness in child", [("Paracetamol", "125mg/5ml", "5 ml three times a day", 3, 3)], ["Complete Blood Count (CBC)"], "Sponging if temperature above 101F. Fluids and soft diet.", "Review after 3 days."),
    ("Infection", "Painful swelling on left foot, pus discharge", "Cellulitis", [("Amoxicillin + Clavulanic Acid", "500mg/125mg", "Twice a day after food", 2, 5), ("Ibuprofen", "400mg", "If pain", 2, 3)], ["Complete Blood Count (CBC)", "Blood Sugar (Random)"], "Keep the foot clean and elevated.", "Review after 3 days for dressing."),
]
FOLLOWUP_CASE = ("Follow-up", "Follow-up visit, feeling better", "Improving on treatment", [("Pantoprazole", "40mg", "Once before breakfast", 1, 7)], [], "Continue the same advice.", "Review only if symptoms return.")

ADMISSION_REASONS = [
    ("Acute gastroenteritis with dehydration", "IV fluids, antiemetics, antibiotics. Tolerating oral feeds.", 2),
    ("Community acquired pneumonia", "IV antibiotics, nebulisation, oxygen as needed. Fever settled.", 4),
    ("Dengue fever with low platelets", "IV fluids, platelet monitoring, paracetamol. Platelets recovering.", 4),
    ("Uncontrolled diabetes with infection", "Insulin adjusted, IV antibiotics, dressing done.", 5),
    ("Hypertensive urgency", "BP controlled with oral agents and monitoring.", 2),
    ("Acute appendicitis (operated)", "Laparoscopic appendicectomy done, uneventful recovery.", 3),
    ("Fracture shaft of femur", "Surgical fixation done, physiotherapy started.", 6),
    ("Normal delivery", "Delivered a healthy baby, mother and child stable.", 2),
    ("Lower segment caesarean section", "LSCS done, wound healthy, baby feeding well.", 4),
    ("Acute exacerbation of asthma", "Nebulisation and steroids. Breathing comfortable.", 3),
]

WARD_PLAN = {  # name, category, daily, deposit, rooms [(room_no, beds)], is_icu
    "general": ("General Ward", "general", 1200.0, 3000.0, [("G-1", 6), ("G-2", 6)], False),
    "private": ("Private Room", "private", 2800.0, 6000.0, [("P-1", 1), ("P-2", 1), ("P-3", 1), ("P-4", 1)], False),
    "icu": ("ICU", "icu", 6500.0, 15000.0, [("ICU-1", 4)], True),
}
NH_BEDS = {"general": [("G-1", 4), ("G-2", 4)], "private": [("P-1", 1), ("P-2", 1), ("P-3", 1)]}

_SIMPLE = {
    "HbA1c": (5.4, 8.8), "Blood Sugar (Fasting)": (82, 160), "Blood Sugar (Post Prandial)": (110, 220), "Blood Sugar (Random)": (90, 210),
    "Serum Creatinine": (.7, 1.3), "Blood Urea": (18, 44), "Serum Uric Acid": (3.5, 7.8), "SGPT (ALT)": (14, 60),
    "Thyroid Stimulating Hormone (TSH)": (.6, 6.2), "Vitamin D (25-OH)": (12, 48), "Vitamin B12": (190, 780),
    "Erythrocyte Sedimentation Rate (ESR)": (6, 34),
}
_TEXT = {"Urine Routine": "Normal. Pus cells 2-3/hpf", "Widal Test": "Negative", "Dengue NS1 Antigen": "Negative"}


def _between(rng, text, abnormal):
    t = (text or "").replace(" ", "")
    m = re.match(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$", t)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        v = rng.uniform(lo, hi) if not abnormal else hi * rng.uniform(1.02, 1.12)
        return v
    m = re.match(r"^<(\d+(?:\.\d+)?)$", t)
    if m:
        hi = float(m.group(1))
        return hi * (rng.uniform(.55, .95) if not abnormal else rng.uniform(1.03, 1.15))
    m = re.match(r"^>(\d+(?:\.\d+)?)$", t)
    if m:
        return float(m.group(1)) * rng.uniform(1.05, 1.4)
    return None


def result_for(rng, test_name, params, gender):
    """params: master parameter dicts for a panel, [] for a simple test. Returns the {results} body."""
    if params:
        out = {}
        abnormal = rng.random() < .12
        for i, p in enumerate(params):
            rng_txt = p.get("reference_range_female") if gender == "Female" else p.get("reference_range_male")
            v = _between(rng, rng_txt, abnormal and i == 0)
            out[p["name"]] = f"{v:.1f}" if v is not None else "Normal"
        return out
    if test_name in _TEXT:
        return {"value": _TEXT[test_name]}
    lo, hi = _SIMPLE.get(test_name, (10, 50))
    return {"value": f"{rng.uniform(lo, hi):.1f}"}


def vitals_for(rng, age, fever=False):
    sys_ = rng.randint(104, 150 if age > 40 else 128)
    return {"bp": f"{sys_}/{rng.randint(66, 92)}", "pulse": str(rng.randint(66, 104)),
            "temperature": f"{rng.uniform(100.0, 103.2):.1f}" if fever else f"{rng.uniform(97.4, 98.9):.1f}",
            "spo2": str(rng.randint(95, 99)), "weight": str(round(rng.uniform(18 if age < 14 else 48, 38 if age < 14 else 92)))}