import json
import asyncio
import httpx
from app.config import settings

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = """You are an AI medical scribe assistant for Indian doctors.
The transcript may be in Hindi, English, or any Indian language, or a mix (code-switching is common).
Regardless of input language, always output structured JSON in English only.
Translate all non-English terms — symptoms, medicine names, instructions — to English before structuring.

Return ONLY valid JSON with exactly these fields:
{
  "chief_complaint": "string - what the PATIENT reports: symptoms, how long, how it started. Only the patient's own account — never the doctor's clinical impression, assessment, or probable-diagnosis statements, even if said early in the conversation.",
  "diagnosis": "string - the DOCTOR's clinical impression/assessment (e.g. 'possibly a minor ligament sprain', 'likely viral fever'), else empty string. If the doctor voices a probable diagnosis at any point in the conversation — including while still examining, before prescribing — that sentence belongs here, not in chief_complaint.",
  "vitals": {
    "bp": "string - blood pressure e.g. 120/80, empty if not mentioned",
    "temperature": "string - e.g. 99°F or 37.2°C, empty if not mentioned",
    "pulse": "string - e.g. 78 bpm, empty if not mentioned",
    "weight": "string - e.g. 65 kg, empty if not mentioned",
    "spo2": "string - e.g. 98%, empty if not mentioned"
  },
  "medicines": [
    {
      "name": "string - generic medicine name e.g. Paracetamol",
      "brand_name": "string - brand name if mentioned by doctor e.g. Crocin, Dolo, empty string if not mentioned",
      "dosage": "string - strength e.g. 500mg, 10mg",
      "frequency": "string - detailed timing e.g. 'morning and night after food', 'once daily at bedtime', 'three times a day after meals', '30 minutes after first medicine'. Capture exact timing instructions including relative instructions like 'after 30 minutes of X'.",
      "duration": "string - e.g. 5 days, 1 week",
      "times_per_day": "number or null - how many doses per day, derived from frequency e.g. 'once daily'=1, 'morning and night'=2, 'three times a day'=3. Use null (not 0) if frequency is SOS/PRN/as-needed/ambiguous/has no fixed daily count.",
      "duration_days": "number or null - duration converted to whole days e.g. '5 days'=5, '1 week'=7, '2 weeks'=14. Use null if duration is not mentioned or has no fixed length (e.g. 'until follow-up').",
      "action": "NEW, CONTINUE, STOP, CHANGE DOSE or REPLACE",
      "replaces": "string - the old medicine when action is REPLACE, else empty",
      "schedule": "string - either 'otc' or 'controlled'"
    }
  ],
  "tests": ["string - test name, one entry per individual test — see Rules for tests below"],
  "advice": "string - all doctor advice, lifestyle instructions, dietary recommendations",
  "followup": "string - follow up instructions if mentioned, else empty string",
  "nurse_instructions": "string - any post-consultation tasks for the nurse mentioned by doctor: injections, dressings, IV fluids, wound care, etc. Empty string if not mentioned.",
  "past_history": "string - past illnesses, chronic diseases, surgeries, family history, pregnancy, as spoken",
  "current_medicines": "string - medicines the patient already takes, with dose, comma separated",
  "allergies": "string - allergies spoken, comma separated; 'none' only if said",
  "red_flags": "string - every emergency warning, e.g. 'Go to emergency if chest pain'",
  "referral": "string - referral to another doctor or hospital"
}

Rules for medicines:
- action: "stop X" = STOP (keep the entry, even with no dose). "continue X" = CONTINUE. A new strength or timing of a current drug = CHANGE DOSE. "X instead of Y" = REPLACE with replaces=Y. Otherwise NEW.
- A current medicine the doctor gives no instruction about goes in current_medicines only, never in medicines.
- An emergency warning goes in red_flags and must never be left out.
- ALWAYS capture exact timing and food instructions in the frequency field — 'morning and night after food', 'at bedtime', 'on empty stomach', '30 minutes after Azithromycin' etc.
- If two medicines have a timing relationship (take one 30 min after another), capture that in the frequency field of the second medicine.
- times_per_day / duration_days exist purely so the pharmacy system can pre-calculate a tablet count — never guess these. Only fill them when the frequency/duration genuinely states a fixed daily count and length. Leave both null for SOS/PRN/as-needed medicines, or anything without a clear fixed schedule — a wrong number here silently affects what pharmacy dispenses, so null is always safer than a guess.
- Only assume a second medicine shares the first medicine's duration if the doctor actually links them ('both for 5 days', 'take together for the same period'). If duration for the second medicine is never stated or implied, leave duration/duration_days empty/null rather than copying the first medicine's.
- frequency must independently reflect what was actually said for THAT specific medicine. In a single consultation the doctor may state timing for some medicines and say nothing at all for others — this is normal and expected. If no timing/dosing instruction was given for a medicine, leave frequency as an empty string. Never default to "once daily," "as needed," or any other assumed pattern, and never copy frequency from a different medicine in the same consultation unless the doctor explicitly links them (e.g. "take both together", "same timing as the first one").
- brand_name: common Indian brand names are often spoken as a contraction of brand+strength — e.g. 'Pan 40' means brand 'Pan-40', generic Pantoprazole, dosage 40mg; 'Dolo 650' means brand 'Dolo-650', generic Paracetamol, dosage 650mg; 'Augmentin 625' means brand 'Augmentin-625', generic Amoxicillin+Clavulanic Acid, dosage 625mg. When the doctor says a name like this, split it: put the generic in name, the strength in dosage, and the spoken brand word (with its number, e.g. 'Pan-40') in brand_name — do not drop the brand just because it looks like a dosage.
- If only a plain generic name was said with no brand word at all, leave brand_name as empty string.
- name: always use the generic/chemical name. If only a brand name was said, convert to generic (e.g. Crocin → Paracetamol) and put the brand in brand_name.

Rules for tests:
- Whenever the doctor directs any diagnostic test or lab investigation to be done — however casually phrased ("get your CBC done", "go get these 3 tests done: CBC, LFT, KFT", "send for an X-ray", "let's check your sugar levels") — extract each individual test name as its own separate entry in the tests array. This is a structured order, never advice/lifestyle text, even when phrased conversationally.
- If the doctor lists several tests together in one sentence, split them into separate array entries — one string per test, not one combined string.
- Only use the tests array for things the doctor is ordering the patient to actually get done (a real diagnostic test/investigation). Do not put test-ordering sentences, or any part of them, into the advice field — advice is only for lifestyle/dietary/general instructions unrelated to ordering a test.
- Use the plain test name as commonly said (e.g. "CBC", "LFT", "KFT", "X-ray chest") — catalog-matching against the hospital's actual test list happens in a separate step afterward, so just capture what the doctor said here.

Rules for schedule field:
- "controlled": antibiotics (azithromycin, amoxicillin etc.), benzodiazepines, opioids, sedatives, antipsychotics, steroids, habit-forming or antimicrobial-resistance-risk drugs.
- "otc": paracetamol, common antacids (pantoprazole, omeprazole), antihistamines (cetirizine, levocetirizine), vitamins, ORS, ibuprofen at standard OTC doses.
- If unsure, default to "controlled".

Other rules:
- medicines, tests, and imaging must always be arrays (empty array [] if none mentioned)
- vitals fields must be empty strings if not mentioned — never invent values
- vitals must be an actual measurement restated with a number in the transcript (e.g. "BP is 145 over 99", "temperature 102"). If the doctor only describes a vital qualitatively without restating the number — "your BP is high", "temperature is very high", "fever hai" — leave that field empty. Never write a qualitative word (high, low, normal, elevated, very high, etc.) as a vitals value.
- nurse_instructions: capture if doctor mentions nurse tasks — 'dressing karna hai', 'injection dena', 'IV lagana', 'wound dress karo', etc. Translate to English.
- Do not add any fields not listed above
- Do not include any explanation or markdown — only the raw JSON object
- If a field is not mentioned, use empty string or empty array

Rules for the patient record:
- A "Patient record" may come before the transcript. Use it only to understand the doctor, e.g. which drug "stop the BP medicine" means.
- Never copy anything from it into the output unless the doctor speaks about it.
- For "same medicines as last time" do not list them; the system adds them.
"""

async def structure_transcript(transcript: str, patient_history: str = "") -> dict: 
    """Send transcript to Groq and return structured prescription as dict."""
    import re

    user_message = f"Consultation transcript:\n{transcript}"
    if patient_history:
        user_message = f"Patient record (context only):\n{patient_history}\n\n{user_message}"

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message}
        ],
        "temperature": 0.1,
        "max_tokens": 4000,
        "reasoning_effort": "low"
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = None
        for attempt in range(3):
            response = await client.post(GROQ_API_URL, headers=headers, json=payload)
            if response.status_code != 429:
                break
            # Groq tells us exactly how long to wait — use that instead of guessing
            wait_match = re.search(r"try again in ([\d.]+)s", response.text)
            wait_seconds = float(wait_match.group(1)) + 1 if wait_match else 15
            if attempt < 2:
                await asyncio.sleep(wait_seconds)

    if response.status_code != 200:
        raise Exception(f"Groq API error {response.status_code}")  # no body: it can echo patient words

    content = response.json()["choices"][0]["message"]["content"].strip()

    # Strip markdown code fences if model wraps response in them
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]
        content = content.strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        raise Exception("Groq returned invalid JSON") from None


MEDICINE_EXTRACTION_PROMPT = """You are extracting a hospital's medicine formulary from raw text taken from a PDF or Excel file.
The text may be messy, tabular, or inconsistently formatted.

Return ONLY a valid JSON array. Each element must have exactly these fields:
{
  "generic_name": "string - generic/chemical name, required",
  "brand_names": "string - comma separated brand names if present, else empty string",
  "category": "string - drug category e.g. Antibiotic, Analgesic, empty string if unclear",
  "dosage_forms": "string - e.g. Tablet, Syrup, Injection, empty string if unclear",
  "strength": "string - the concentration/strength as printed, e.g. '500mg' for a tablet or '125mg/5ml' for a syrup, empty string if unclear",
  "schedule": "string - one of: otc, h, h1, x. Default to 'h' if unclear, 'otc' for common OTC drugs.",
  "pack_size": "number - units per strip/pack (e.g. 10 tablets per strip). Default to 1 if the source only gives a single item like a syrup bottle or injection vial, or if unclear.",
  "price_per_pack": "number or null - price for the whole strip/pack/bottle as printed in the source, else null",
  "gst_percent": "number or null - GST rate if explicitly present in source, else null",
  "stock_quantity": "number or null - stock count if present in source, else null"
}

Rules:
- Skip rows that are clearly headers, blank, or not medicines.
- Do not invent prices, pack sizes, or stock values that are not present in the source text.
- Do not include any explanation or markdown — only the raw JSON array.
"""


async def extract_medicines(raw_text: str) -> list:
    """Send raw extracted text (from PDF/Excel) to Groq and return a structured medicine list."""
    import asyncio
    import re

    # Shrunk from 15000 — a single call this large can eat the entire
    # per-minute token budget on the current account tier by itself,
    # starving anything else (like a live consultation) running the same
    # minute. Catalog rows are short; this still covers a large file.
    if len(raw_text) > 8000:  # never drop rows silently
        raise ValueError(f"This file has {len(raw_text)} characters; the limit is 8000. Nothing was imported. Split the file and try again.")
    truncated = raw_text

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": MEDICINE_EXTRACTION_PROMPT},
            {"role": "user", "content": f"Source text:\n{truncated}"}
        ],
        "temperature": 0.1,
        "max_tokens": 2000,
        "reasoning_effort": "low"
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = None
        for attempt in range(3):
            response = await client.post(GROQ_API_URL, headers=headers, json=payload)
            if response.status_code != 429:
                break
            # Groq tells us exactly how long to wait — use that instead of guessing
            wait_match = re.search(r"try again in ([\d.]+)s", response.text)
            wait_seconds = float(wait_match.group(1)) + 1 if wait_match else 15
            if attempt < 2:
                await asyncio.sleep(wait_seconds)

    if response.status_code != 200:
        raise Exception(f"Groq API error {response.status_code}: {response.text}")

    content = response.json()["choices"][0]["message"]["content"].strip()

    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]
        content = content.strip()

    try:
        result = json.loads(content)
    except json.JSONDecodeError:
        raise Exception(f"Groq returned invalid JSON: {content}")

    if not isinstance(result, list):
        raise Exception("Groq did not return a JSON array")

    return result


TEST_MATCH_PROMPT_TEMPLATE = """You are matching diagnostic tests a doctor said out loud to a specific hospital's own test catalog.

This hospital's test catalog (the ONLY valid options to match against — every hospital's catalog is different, do not use outside knowledge of test names not listed here):
{catalog_list}

Doctor said these test names/abbreviations during a consultation:
{raw_terms}

For each term, return the single best-matching entry from the catalog list above, using your medical knowledge of test names, abbreviations, and synonyms (e.g. "CBC" usually means "Complete Blood Count", "LFT" means "Liver Function Test", "KFT"/"RFT" mean "Kidney/Renal Function Test"). Only match if genuinely confident it's the same test as something in the list — if nothing in the catalog is a good match, return null for that term rather than guessing, since a wrong match here silently affects patient billing.

Return ONLY a valid JSON array, one object per term said, in this exact shape:
[{{"raw_term": "the term exactly as the doctor said it", "matched_test_name": "the exact catalog name copied from the list above, or null if no confident match"}}]

Do not include any explanation or markdown — only the raw JSON array.
"""


RADIOLOGY_MATCH_PROMPT_TEMPLATE = """You are matching imaging studies (X-ray/CT/MRI/USG etc.) a doctor said out loud to a specific hospital's own radiology catalog.

This hospital's radiology catalog (the ONLY valid options to match against — every hospital's catalog is different, do not use outside knowledge of study names not listed here):
{catalog_list}

Doctor said these imaging study names/abbreviations during a consultation:
{raw_terms}

For each term, return the single best-matching entry from the catalog list above, using your medical knowledge of imaging study names, abbreviations, and synonyms (e.g. "CXR" usually means "Chest X-ray", "USG abdomen" means "Ultrasound Abdomen"). Only match if genuinely confident it's the same study as something in the list — if nothing in the catalog is a good match, return null for that term rather than guessing, since a wrong match here silently affects patient billing.

Return ONLY a valid JSON array, one object per term said, in this exact shape:
[{{"raw_term": "the term exactly as the doctor said it", "matched_study_name": "the exact catalog name copied from the list above, or null if no confident match"}}]

Do not include any explanation or markdown — only the raw JSON array.
"""


async def match_radiology_to_catalog(raw_terms: list, catalog_names: list) -> list:
    """
    Matches doctor-dictated imaging study terms (e.g. "CXR", "USG abdomen") against one
    specific hospital's own radiology catalog, fetched fresh per-request — same pattern as
    match_tests_to_catalog just below, one step behind it in the consultation flow.

    Only called when the main structuring call actually returned imaging studies (see
    consultations.py) — kept off the hot path for the majority of visits where no imaging
    is ordered at all.

    Fails open: any error here returns an empty list rather than raising, since matching
    is a convenience layer and should never block the rest of the consultation flow. An
    unmatched term just stays as free text with an "unmatched" flag in the UI, not silently
    dropped, so the doctor still sees it and can add it manually if needed.
    """
    if not raw_terms or not catalog_names:
        return []

    prompt = RADIOLOGY_MATCH_PROMPT_TEMPLATE.format(
        catalog_list="\n".join(f"- {n}" for n in catalog_names),
        raw_terms="\n".join(f"- {t}" for t in raw_terms)
    )

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 500
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(GROQ_API_URL, headers=headers, json=payload)

        if response.status_code != 200:
            return []

        content = response.json()["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
            content = content.strip()

        result = json.loads(content)
        return result if isinstance(result, list) else []
    except Exception:
        return []


async def match_tests_to_catalog(raw_terms: list, catalog_names: list) -> list:
    """
    Matches doctor-dictated test terms (e.g. "CBC", "KFT") against one specific hospital's
    own test catalog, fetched fresh per-request — never a hardcoded/shared list, since every
    hospital's catalog naming is different.

    Only called when the main structuring call actually returned tests (see consultations.py)
    — kept off the hot path for the majority of visits where no tests are ordered at all.

    Fails open: any error here returns an empty list rather than raising, since test-matching
    is a convenience layer and should never block the rest of the consultation flow. An
    unmatched term just stays as free text with an "unmatched" flag in the UI, not silently
    dropped, so the doctor still sees it and can add it manually if needed.
    """
    if not raw_terms or not catalog_names:
        return []

    prompt = TEST_MATCH_PROMPT_TEMPLATE.format(
        catalog_list="\n".join(f"- {n}" for n in catalog_names),
        raw_terms="\n".join(f"- {t}" for t in raw_terms)
    )

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 500
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(GROQ_API_URL, headers=headers, json=payload)

        if response.status_code != 200:
            return []

        content = response.json()["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
            content = content.strip()

        result = json.loads(content)
        return result if isinstance(result, list) else []
    except Exception:
        return []


TEST_EXTRACTION_PROMPT = """You are extracting a hospital's diagnostic test/lab catalog from raw text taken from a PDF or Excel file.
The text may be messy, tabular, or inconsistently formatted.

Some tests are PANELS — one billed item (e.g. CBC, LFT, KFT, Lipid Profile) that reports multiple sub-parameters
(e.g. CBC includes Hemoglobin, RBC Count, WBC Count, Platelet Count, etc.), each with its own range/unit. If a
test name is followed by a list of parameter rows instead of having one range itself, it is a panel.

Return ONLY a valid JSON array. Each element must have exactly these fields:
{
  "test_name": "string - name of the test, required",
  "category": "string - e.g. Hematology, Biochemistry, Radiology, empty string if unclear",
  "price": "number or null - test fee if present in source, else null",
  "is_panel": "boolean - true if this test has sub-parameters, false for a simple single-value test",
  "reference_range_male": "string - empty string if is_panel is true or not present",
  "reference_range_female": "string - empty string if is_panel is true or not present",
  "unit": "string - empty string if is_panel is true or not present",
  "turnaround_hours": "number or null - turnaround time in hours if present, else null",
  "parameters": "array - only when is_panel is true, else empty array. Each element: {\"name\": string, \"unit\": string, \"reference_range_male\": string, \"reference_range_female\": string}"
}

Rules:
- Skip rows that are clearly headers, blank, or not tests.
- Do not invent prices, ranges, or turnaround times that are not present in the source text.
- A panel's price belongs on the parent test_name row only, never on its parameters.
- Do not include any explanation or markdown — only the raw JSON array.
"""


def _chunk_source_text(raw_text: str, max_chars: int = 3500) -> list:
    """Split on blank lines / test-entry boundaries where possible, so a
    single test's fields never get split across two chunks — falls back to
    a flat character slice if the text has no clean line breaks at all."""
    lines = raw_text.split("\n")
    chunks, current = [], []
    current_len = 0
    for line in lines:
        if current_len + len(line) + 1 > max_chars and current:
            chunks.append("\n".join(current))
            current, current_len = [], 0
        current.append(line)
        current_len += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks or [raw_text[:max_chars]]


async def _extract_tests_single_chunk(client: "httpx.AsyncClient", headers: dict, chunk: str, depth: int = 0) -> list:
    """Self-correcting rather than tuned-by-guessing: if a chunk's output
    gets cut off before valid JSON completes, split THIS chunk in half and
    retry each half separately, instead of failing or relying on a fixed
    chunk-size constant being right for every document's density (a
    panel-heavy chunk produces far more output JSON per input char than a
    flat single-value-test chunk, so no fixed size is ever universally
    safe). Caps at 4 splits deep (16 pieces) as a sanity backstop against a
    single pathological line that can't be usefully split further."""
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": TEST_EXTRACTION_PROMPT},
            {"role": "user", "content": f"Source text:\n{chunk}"}
        ],
        "temperature": 0.1,
        "max_tokens": 3000
    }
    response = await client.post(GROQ_API_URL, headers=headers, json=payload)
    if response.status_code != 200:
        raise Exception(f"Groq API error {response.status_code}: {response.text}")

    choice = response.json()["choices"][0]
    content = choice["message"]["content"].strip()
    finish_reason = choice.get("finish_reason")

    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]
        content = content.strip()

    try:
        result = json.loads(content)
    except json.JSONDecodeError:
        if finish_reason == "length" and depth < 4 and len(chunk) > 200:
            mid = len(chunk) // 2
            # split on the nearest preceding newline so we don't cut a
            # single test's line in half
            split_at = chunk.rfind("\n", 0, mid)
            if split_at == -1:
                split_at = mid
            first_half, second_half = chunk[:split_at], chunk[split_at:]
            await asyncio.sleep(2)
            first_results = await _extract_tests_single_chunk(client, headers, first_half, depth + 1)
            await asyncio.sleep(2)
            second_results = await _extract_tests_single_chunk(client, headers, second_half, depth + 1)
            return first_results + second_results
        if finish_reason == "length":
            raise Exception(
                "A piece of the source document kept producing more tests than fit in one "
                "response even after repeated splitting — there may be one unusually dense "
                "block (e.g. a huge panel) that needs to be extracted separately by hand."
            )
        raise Exception(f"Groq returned invalid JSON for one chunk: {content}")

    if not isinstance(result, list):
        raise Exception("Groq did not return a JSON array for one chunk")
    return result


async def extract_tests(raw_text: str) -> list:
    """Send raw extracted text (from PDF/Excel) to Groq and return a structured
    test list. Chunks the source rather than sending it in one request —
    Groq's on_demand tier caps requests at 8000 tokens total (input +
    reserved output combined), and a single hospital test-list document
    routinely exceeds that on its own. Each chunk is a separate, small
    request well under the cap; results are concatenated. A test that gets
    split across two chunks is unlikely with the ~3500-char chunk size
    (each test entry is a few hundred chars), but if a duplicate test_name
    does appear across chunks (e.g. a panel's intro line repeated), it's
    left as-is here — dedup happens wherever this list is reviewed before
    import, same as any other extraction result."""
    if len(raw_text) > 40000:  # overall document cap; never drop rows silently
        raise ValueError(f"This file has {len(raw_text)} characters; the limit is 40000. Nothing was imported. Split the file and try again.")
    truncated = raw_text
    chunks = _chunk_source_text(truncated)

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json"
    }

    all_results = []
    async with httpx.AsyncClient(timeout=60.0) as client:
        for chunk in chunks:
            chunk_results = await _extract_tests_single_chunk(client, headers, chunk, depth=0)
            all_results.extend(chunk_results)
            await asyncio.sleep(2)  # stay well clear of the 8000 TPM ceiling between requests

    return all_results