"""Golden cases: transcript -> exact expected note. Add a line per real mistake; never delete a passing case.
Medicine = "Name~Brand|dose|timing|duration|ACTION". noise = what a bad model adds; reply = what the model
returns where it differs from the expected result."""

LANGS = ("english", "hindi", "hinglish", "haryanvi", "marwari")
CASES = []


def C(id, lang, mode, said, **kw):
    CASES.append(dict(id=id, lang=lang, mode=mode, said=said, **kw))


D, K = "dictation", "consultation"

# ── The six real failures and the complex case ───────────────
C("f1-ns1-once", "english", D, "Get dengue NS1 antigen.", t=["Dengue NS1 antigen"], noise={"t": ["Dengue"]})
C("f2-no-malaria", "english", D, "Fever 3 days. Do CBC.", cc="Fever for 3 days", t=["CBC"],
  noise={"t": ["Malaria antigen"], "m": ["Artemether|80 mg|||"]})
C("f3-er-warning", "english", D, "Come to the ER immediately if severe chest pain or increased breathlessness.",
  red="Come to the ER immediately if severe chest pain or increased breathlessness")
C("f4-stop", "english", D, "Stop amlodipine.", m=["Amlodipine||||STOP"], current=["Amlodipine|5 mg"])
C("f5-schedule", "english", D, "Pantoprazole 40 mg empty stomach for 15 days.",
  m=["Pantoprazole|40 mg|empty stomach|15 days"], sch={"Pantoprazole": "h"})
C("f6-history", "english", D, "Known diabetes 10 years, on metformin 500 mg. Allergic to penicillin.",
  ph="Diabetes for 10 years", cm="Metformin 500 mg", al="penicillin")
_HF = ("Diabetes 10 years, hypertension 5 years. On metformin 500 morning and evening and amlodipine 5 mg. "
       "Allergic to penicillin. Heartburn, swollen feet and breathlessness. GERD, suspected heart failure. "
       "ECG, 2D echo, CBC, HbA1c, kidney function test, lipid profile, chest X-ray. Stop amlodipine, start telmisartan "
       "40 mg once in the morning, pantoprazole 40 mg empty stomach for 15 days, domperidone 10 mg before meals twice "
       "a day for 5 days, continue metformin. Less salt. Follow up in 7 days with reports. Come to the emergency "
       "immediately if chest pain or more breathlessness.")
_HF_M = ["Amlodipine||||STOP", "Telmisartan|40 mg|once in the morning||NEW", "Pantoprazole|40 mg|empty stomach|15 days",
         "Domperidone|10 mg|before meals twice a day|5 days", "Metformin||||CONTINUE"]
_HF_T = ["ECG", "2D echo", "CBC", "HbA1c", "Kidney function test", "Lipid profile", "Chest X-ray"]
for _mode in (D, K):
    C(f"hf-complex-{_mode}", "english", _mode, _HF, cc="Heartburn, swollen feet and breathlessness",
      dx="GERD, suspected heart failure", ph="Diabetes 10 years, hypertension 5 years",
      cm="Metformin 500 mg morning and evening, amlodipine 5 mg", al="penicillin", m=_HF_M, t=_HF_T, adv="Less salt",
      fu="Follow up in 7 days with reports", red="Come to emergency immediately if chest pain or more breathlessness",
      current=["Metformin|500 mg", "Amlodipine|5 mg"])

# ── Medicines: actions, forms, timings, durations ────────────
for _i, (_lang, _said, _med) in enumerate([
    ("english", "Azithromycin 500 mg once daily for 3 days", "Azithromycin|500 mg|once daily|3 days"),
    ("english", "Amoxicillin capsule 500 mg thrice daily for 5 days", "Amoxicillin|500 mg|thrice daily|5 days"),
    ("english", "Paracetamol 650 mg SOS", "Paracetamol|650 mg|SOS|"),
    ("english", "Prednisolone 10 mg alternate days for 2 weeks", "Prednisolone|10 mg|alternate days|2 weeks"),
    ("english", "Atorvastatin 10 mg at bedtime for 3 months", "Atorvastatin|10 mg|at bedtime|3 months"),
    ("english", "Thyroxine 50 mcg empty stomach daily, ongoing", "Thyroxine|50 mcg|empty stomach daily|ongoing"),
    ("english", "Cholecalciferol 60000 IU once a week for 8 weeks", "Cholecalciferol|60000 IU|once a week|8 weeks"),
    ("english", "Ambroxol syrup 5 ml thrice daily for 5 days", "Ambroxol syrup|5 ml|thrice daily|5 days"),
    ("english", "Ofloxacin ear drops 3 drops twice daily for 7 days", "Ofloxacin ear drops|3 drops|twice daily|7 days"),
    ("english", "Clotrimazole cream apply twice daily till review", "Clotrimazole cream||twice daily|till review"),
    ("english", "Budesonide inhaler 2 puffs morning and night for 1 month", "Budesonide inhaler|2 puffs|morning and night|1 month"),
    ("english", "Salbutamol nebulization 2.5 mg SOS", "Salbutamol nebulization|2.5 mg|SOS|"),
    ("english", "Prednisolone taper 20 mg daily for 3 days then 10 mg for 3 days", "Prednisolone|20 mg then 10 mg|daily, tapering|3 days then 3 days"),
    ("english", "Syrup paracetamol 15 mg per kg SOS", "Paracetamol syrup|15 mg per kg|SOS|"),
    ("english", "Amoxicillin clavulanic acid 625 mg twice daily after food for 5 days", "Amoxicillin clavulanic acid|625 mg|twice daily after food|5 days"),
    ("hinglish", "Pantoprazole 40 mg subah khali pet 10 din", "Pantoprazole|40 mg|morning empty stomach|10 days"),
    ("hinglish", "Cetirizine 10 mg raat ko 5 din", "Cetirizine|10 mg|at night|5 days"),
    ("hinglish", "Metformin 500 mg din mein do baar khane ke baad", "Metformin|500 mg|twice daily after food|"),
    ("hinglish", "Ibuprofen 400 mg din mein teen baar 3 din", "Ibuprofen|400 mg|thrice daily|3 days"),
    ("hinglish", "Ondansetron 4 mg zarurat pe, SOS", "Ondansetron|4 mg|SOS|"),
    ("haryanvi", "Azithromycin 500 mg roj ek baar 3 din", "Azithromycin|500 mg|once daily|3 days"),
    ("haryanvi", "Domperidone 10 mg khane te pehle 5 din", "Domperidone|10 mg|before food|5 days"),
    ("marwari", "Paracetamol 500 mg din mein teen baar 3 din", "Paracetamol|500 mg|thrice daily|3 days"),
    ("hindi", "पैंटोप्राज़ोल 40 सुबह खाली पेट 7 दिन", "Pantoprazole|40 mg|morning empty stomach|7 days"),
    ("marwari", "सिट्रीज़ीन 10 रात ने 5 दिन", "Cetirizine|10 mg|at night|5 days"),
    ("haryanvi", "मेटफॉर्मिन 500 सुबह शाम", "Metformin|500 mg|morning and evening|"),
]):
    C(f"med-{_i:02}", _lang, D, _said, m=[_med])

# ── Change, replace, repeat, corrections ─────────────────────
C("chg-dose", "english", D, "Increase metformin to 1000 mg twice daily", current=["Metformin|500 mg"],
  m=["Metformin|1000 mg|twice daily||CHANGE DOSE"])
C("replace", "english", D, "Telmisartan 40 mg daily instead of amlodipine", current=["Amlodipine|5 mg"],
  m=["Telmisartan|40 mg|daily||REPLACE"])
C("continue", "hinglish", D, "Metformin continue rakho", current=["Metformin|500 mg"], m=["Metformin||||CONTINUE"],
  reply={"m": ["Metformin||||NEW"]})
C("leaked-drug", "english", D, "Fever. Paracetamol 650 mg SOS", current=["Amlodipine|5 mg"], cc="Fever",
  m=["Paracetamol|650 mg|SOS|"], noise={"m": ["Amlodipine|5 mg|||"]})
C("stop-hinglish", "hinglish", D, "Aspirin band karo", m=["Aspirin||||STOP"], current=["Aspirin|75 mg"])
C("self-correct", "english", D, "Amlodipine 10 mg, no wait, 5 mg once daily", m=["Amlodipine|5 mg|once daily|"])
C("self-correct-hin", "hinglish", D, "Cetirizine 5, nahi 10 mg raat ko", m=["Cetirizine|10 mg|at night|"])
C("repeated", "english", D, "CBC, um, CBC please. CBC.", t=["CBC"], noise={"t": ["CBC"]})
C("fillers", "english", D, "Uh, so, um, give paracetamol 650 mg SOS, okay", m=["Paracetamol|650 mg|SOS|"])
C("numbers-words", "english", D, "Telmisartan forty mg daily for two weeks", m=["Telmisartan|40 mg|daily|2 weeks"])
C("bp-words", "english", D, "BP one forty over ninety", v={"bp": "140/90"})
C("brand", "english", D, "Dolo 650 SOS", m=["Paracetamol~Dolo-650|650 mg|SOS|"])
C("brand-pan", "hinglish", D, "Pan 40 khali pet 5 din", m=["Pantoprazole~Pan-40|40 mg|empty stomach|5 days"])
C("invented-drug", "english", D, "Viral fever. Rest.", dx="Viral fever", adv="Rest",
  noise={"m": ["Azithromycin|500 mg|daily|3 days"]})
C("invented-dose", "english", D, "Give paracetamol", m=["Paracetamol|||"], reply={"m": ["Paracetamol|500 mg|thrice daily|5 days"]})
C("invented-vitals", "english", D, "Cough 2 days", cc="Cough for 2 days", noise={"v": {"bp": "120/80", "pulse": "72"}})

# ── Tests ────────────────────────────────────────────────────
C("t-abbrev", "english", D, "CBC, LFT, KFT, HbA1c, NS1 antigen and ECG",
  t=["CBC", "LFT", "KFT", "HbA1c", "NS1 antigen", "ECG"])
C("t-expanded", "english", D, "complete blood count and liver function test", t=["CBC", "LFT"])
C("t-hospital-price", "english", D, "CBC and lipid profile", own=[("Complete Blood Count (CBC)", 300)],
  master=["Lipid Profile"], t=["Complete Blood Count (CBC)", "Lipid Profile"],
  fees={"Complete Blood Count (CBC)": 300, "Lipid Profile": None}, reply={"t": ["CBC", "Lipid profile"]})
C("t-unknown", "english", D, "anti mullerian hormone", t=["anti mullerian hormone"])
C("t-imaging", "english", D, "Ultrasound abdomen and MRI brain", t=["Ultrasound abdomen", "MRI brain"],
  own=[("MRI brain", 4000)], fees={"MRI brain": None})
C("t-hiv", "english", D, "Do HIV test", t=["HIV"], own=[("HIV", 500)], fees={"HIV": None})
C("t-two-dengue", "english", D, "Dengue NS1 antigen and also dengue serology", t=["Dengue NS1 antigen", "Dengue serology"])
C("t-hinglish", "hinglish", D, "Sugar fasting aur CBC karwa lo", t=["CBC"])
C("t-marwari", "marwari", D, "CBC अर LFT करवाओ", t=["CBC", "LFT"])

# ── Complaints, history, allergies, negation ─────────────────
C("neg-fever", "english", D, "Cough for 4 days, no fever", cc="Cough for 4 days, no fever")
C("neg-many", "english", D, "Headache, no vomiting, no blurred vision", cc="Headache, no vomiting, no blurred vision")
C("neg-hry", "haryanvi", K, "पेट में दर्द दो दिन तै, उल्टी कोनी", cc="Abdominal pain for 2 days, no vomiting")
C("neg-mar", "marwari", K, "खांसी है, बुखार कोनी", cc="Cough, no fever")
C("neg-hin", "hindi", K, "सिर दर्द है, बुखार नहीं है", cc="Headache, no fever")
C("sev", "english", D, "Severe lower back pain for 3 weeks", cc="Severe lower back pain for 3 weeks")
C("history", "english", D, "Appendix surgery 2015, father has diabetes",
  ph="Appendix surgery in 2015, father has diabetes")
C("pregnancy", "english", D, "She is 20 weeks pregnant", ph="20 weeks pregnant")
C("allergy-drug", "english", D, "Allergic to sulfa drugs", al="sulfa drugs")
C("allergy-food", "hinglish", D, "Peanut allergy hai", al="peanut")
C("allergy-none", "english", D, "No known allergies", al="none")
C("allergy-warn", "english", D, "Allergic to penicillin. Amoxicillin 500 mg thrice daily 5 days", al="penicillin",
  m=["Amoxicillin|500 mg|thrice daily|5 days"], warn="ALLERGY")
C("interaction", "english", D, "Domperidone 10 mg twice daily and azithromycin 500 mg daily",
  m=["Domperidone|10 mg|twice daily|", "Azithromycin|500 mg|daily|"], warn="Check interaction")

# ── Diagnosis, advice, follow-up, referral, nurse ────────────
C("dx-provisional", "english", D, "Provisional diagnosis typhoid fever", dx="Provisional typhoid fever")
C("dx-ruleout", "english", D, "Rule out appendicitis", dx="Rule out appendicitis")
C("dx-several", "english", D, "Diabetes with hypertension and anemia", dx="Diabetes, hypertension, anemia")
C("advice", "hinglish", D, "Garam paani piyo, spicy khana mat khana", adv="Drink warm water, avoid spicy food")
C("leave", "english", D, "Medical leave for 3 days", adv="Medical leave for 3 days")
C("fitness", "english", D, "Give fitness certificate, fit to join duty", adv="Fitness certificate: fit to join duty")
C("referral", "english", D, "Refer to cardiologist at district hospital", ref="Cardiologist at district hospital")
C("followup", "haryanvi", D, "पांच दिन पाच्छै दोबारा आइयो", fu="Review after 5 days")
C("followup-mar", "marwari", D, "सात दिन पछै पाछा आवजो", fu="Review after 7 days")
C("nurse-dressing", "english", D, "Dressing of left leg wound daily", nu="Dressing of left leg wound daily")
C("nurse-inj", "hinglish", D, "Injection lagao abhi, phir nebulization", nu="Give injection now, then nebulization")
C("nurse-stitch", "english", D, "Remove stitches after 10 days", nu="Remove stitches after 10 days")
C("red-hin", "hinglish", D, "Saans phoole to turant emergency aana", red="Come to emergency at once if breathless")
C("red-child", "english", D, "Return at once if the child stops feeding", red="Return at once if the child stops feeding")

# ── Consultations: only the doctor orders ────────────────────
C("k-patient-asks", "hinglish", K, "Malaria test karwa loon? Nahi, zarurat nahi. CBC karwa lo.", t=["CBC"])
C("k-patient-took", "hinglish", K, "Bukhar hai, maine Crocin li thi. Paracetamol 650 SOS.", cc="Fever. Took Crocin",
  m=["Paracetamol|650 mg|SOS|"])
C("k-child", "haryanvi", K, "Bachche ne khansi hai raat ne jyada. Levocetirizine syrup 2.5 ml raat ne 5 din.",
  cc="Cough, worse at night", m=["Levocetirizine syrup|2.5 ml|at night|5 days"])
C("k-gyne", "english", K, "Periods are irregular for 3 months. Let us do TSH and ultrasound pelvis.",
  cc="Irregular periods for 3 months", t=["TSH", "Ultrasound pelvis"])
C("k-ortho", "english", K, "Knee pain since a month. Osteoarthritis. Aceclofenac 100 mg twice daily after food for 5 days.",
  cc="Knee pain for 1 month", dx="Osteoarthritis", m=["Aceclofenac|100 mg|twice daily after food|5 days"])
C("k-psych", "english", K, "I cannot sleep for 2 weeks. Start escitalopram 10 mg at night for 1 month.",
  cc="Unable to sleep for 2 weeks", m=["Escitalopram|10 mg|at night|1 month"])
C("k-eye", "english", K, "Eyes are red. Conjunctivitis. Moxifloxacin eye drops 1 drop 4 times a day for 5 days.",
  cc="Red eyes", dx="Conjunctivitis", m=["Moxifloxacin eye drops|1 drop|4 times a day|5 days"])
C("k-dental", "english", K, "Toothache. Dental caries. Refer for root canal.", cc="Toothache", dx="Dental caries",
  ref="Root canal treatment")

# ── Long recordings (about two minutes of speech) ────────────
_FILL = ("Patient says the problem comes and goes, um, mostly after meals, and there is some tiredness. "
         "We talked about diet, sleep, walking and stress at home and at work. ") * 6
C("long-en", "english", K, _FILL + "Diagnosis gastritis. Pantoprazole 40 mg empty stomach for 14 days. Do CBC. "
  "Come to emergency if there is black stool.", dx="Gastritis", m=["Pantoprazole|40 mg|empty stomach|14 days"],
  t=["CBC"], red="Come to emergency if there is black stool")
C("long-hinglish", "hinglish", K, _FILL + "Metformin 500 mg subah shaam. HbA1c karwana. Aspirin band karo.",
  m=["Metformin|500 mg|morning and evening|", "Aspirin||||STOP"], t=["HbA1c"], current=["Aspirin|75 mg"])

# ── More Hindi ───────────────────────────────────────────────
C("hin-full", "hindi", K, "तीन दिन से बुखार है, खांसी नहीं है। पैरासिटामोल 650 जरूरत पर। CBC करवाइए।",
  cc="Fever for 3 days, no cough", t=["CBC"], m=["Paracetamol|650 mg|SOS|"])
C("hin-stop", "hindi", D, "एम्लोडिपीन बंद करें", m=["Amlodipine||||STOP"], current=["Amlodipine|5 mg"])
C("hin-allergy", "hindi", K, "मुझे पेनिसिलिन से एलर्जी है", al="penicillin")
C("hin-red", "hindi", D, "सीने में दर्द हो तो तुरंत इमरजेंसी आएं", red="Come to emergency at once if chest pain")
C("hin-followup", "hindi", D, "सात दिन बाद रिपोर्ट के साथ आएं", fu="Review after 7 days with reports")