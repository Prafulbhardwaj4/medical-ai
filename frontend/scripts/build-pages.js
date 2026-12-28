// Product pages. Runs after build-seo.js.
const fs = require('fs'), path = require('path'), vm = require('vm');
const ROOT = path.join(__dirname, '..'), SITE = 'https://www.scribekare.com';
const read = f => fs.readFileSync(path.join(ROOT, f), 'utf8'), write = (f, s) => fs.writeFileSync(path.join(ROOT, f), s);
const window = {};
vm.runInNewContext(read('js/pricing-catalog.js'), { window });
const types = window.PRICING.hospitalTypes;
const inr = n => '₹' + n.toLocaleString('en-IN');
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

const PAGES = [
{ slug: 'clinic-software', type: 'clinic', name: 'Clinic software',
  title: "Clinic Management Software in India | ScribeKare",
  desc: "Clinic software for single-doctor practices in India: token queue, prescriptions, GST billing and patient portal. From ₹18,999 a year.",
  h1: "Clinic management software for India",
  lead: "ScribeKare is clinic management software for single-doctor practices in India, covering the queue, vitals, prescriptions, billing and a patient portal. Plans start at ₹18,999 for the first year, excluding GST.",
  sections: [
    ["What happens at your front desk?", ["The receptionist registers the patient, books or checks them in and gives them a token. Patients can also book online. Token and reminder messages go out on WhatsApp, so people know when to come without calling the desk again.", "Fees can be recorded as cash, UPI or card. Refunds are tracked against the payment they came from, and day-end closing shows what was collected."]],
    ["What does the doctor see?", ["Vitals recorded before the consultation appear beside the patient, along with past visits and known allergies. The doctor writes the prescription, and the printed or shared copy carries a QR code so it can be checked.", "A second doctor can be added to the clinic plan. Every action is kept in an audit trail, and staff attendance is recorded in the same system."]],
    ["When do you need Clinic Plus?", ["Choose Plus if you run your own lab counter or pharmacy. It adds test catalogues, sample tracking and results with High and Low flags, plus pharmacy stock by batch and expiry. Lab and pharmacy work needs its own staff logins."]],
    ["How do patients keep their records?", ["Each patient has a portal with prescriptions, reports and invoices. It is made for phones, so a patient can show an old prescription at the next visit instead of searching for paper."]]
  ],
  faq: [["Does it work for one doctor?", "Yes. The clinic plans include one doctor, and a second can be added."], ["Do I need special hardware?", "No. ScribeKare runs in a web browser on a computer, tablet or phone with an internet connection."], ["Can patients book online?", "Yes. Online appointments are part of Clinic Basic."], ["Is GST billing included?", "Yes. Billing, refunds and day-end closing are included."], ["Can I add AI dictation later?", "Yes. The Dictation and Consultation plans add the AI scribe."]] },
{ slug: 'nursing-home-software', type: 'nursing_home', name: 'Nursing home software',
  title: "Nursing Home Management Software | ScribeKare",
  desc: "Software for nursing homes up to 15 beds: admissions, wards, nursing notes, discharge and billing. From ₹64,999 a year, excl. GST.",
  h1: "Nursing home management software",
  lead: "ScribeKare is management software for Indian nursing homes with up to 15 beds, joining outpatient work with admissions, wards and discharge. Plans start at ₹64,999 for the first year, excluding GST.",
  sections: [
    ["How are admissions handled?", ["A patient seen in the outpatient room can be moved to admission without being registered again. Beds and wards show who is where. Emergency intake lets staff start care first and complete details afterwards.", "Doctors order medicines for admitted patients and nurses add their notes to the same record, so the next shift reads one history."]],
    ["What happens at discharge?", ["The bill builds up during the stay, so families can be told where it stands. At discharge the invoice is prepared from those entries, together with the discharge summary. Consent forms, referrals to other hospitals and medico-legal case records sit with the patient file."]],
    ["Who can use it?", ["Three doctors are included and a fourth can be added. Staff logins are unlimited, and each role sees its own work: reception, nurses, lab, pharmacy and administration. Staff chat keeps work messages inside the system."]],
    ["What can the owner check?", ["The analytics dashboard shows activity for the hospital, and the audit trail shows who did what. Each hospital's data is kept separate from every other hospital on ScribeKare."]]
  ],
  faq: [["How many beds are covered?", "Nursing Home plans cover up to 15 beds."], ["Is outpatient work included?", "Yes. The nursing home plans build on the clinic features."], ["Can nurses record notes?", "Yes. Nursing notes and medicine orders for admitted patients are included."], ["Is the AI scribe shared between doctors?", "Yes. In the Dictation and Consultation plans, credits are shared by all doctors."], ["Are templates available?", "Pre-filled templates for discharge summaries and order sets are marked as coming soon."]] },
{ slug: 'hospital-management-software', type: 'hospital', name: 'Hospital software',
  title: "Hospital Management Software in India | ScribeKare",
  desc: "Hospital management software with OPD, IPD, lab, pharmacy and billing for Indian hospitals. From ₹1,84,999 a year, excl. GST.",
  h1: "Hospital management software with an AI scribe",
  lead: "ScribeKare is hospital management software for Indian hospitals with several doctors, covering outpatients, admissions, lab, pharmacy and billing. Plans start at ₹1,84,999 for the first year, excluding GST.",
  sections: [
    ["How do departments work together?", ["A test or medicine ordered by the doctor reaches the lab or pharmacy without a paper slip. Results and dispensing are recorded against the same patient, and charges go to the same visit or admission.", "This removes retyping, which is where most mix-ups between departments begin."]],
    ["What size of hospital is it built for?", ["The plan includes six doctors, with a seventh that can be added, and has no bed limit. Staff logins are role based, so a receptionist, nurse, pharmacist and lab technician each see only what their job needs."]],
    ["How is control kept?", ["Plan and role limits are enforced on the server, not only hidden on screen. An audit trail records changes, and attendance shows who was on duty. Setup support from our team is included for hospitals."]],
    ["What is still being built?", ["Maternity management, OT and surgery documentation and blood bank are listed as coming soon. Please ask about them in your demo and plan around what exists today."]]
  ],
  faq: [["Is there a bed limit?", "No. Hospital plans have unlimited beds."], ["How many doctors are included?", "Six, and a seventh can be added. For larger groups ask about Enterprise."], ["Do you help with setup?", "Yes. Setup support from our team is part of the hospital plans."], ["Does it include a blood bank?", "Not yet. It is marked as coming soon."], ["Can we try it first?", "Yes. You can request a demo and a free trial."]] },
{ slug: 'ai-medical-scribe-india', name: 'AI medical scribe',
  title: "AI Medical Scribe for Indian Doctors | ScribeKare",
  desc: "AI medical scribe in Hindi and English. Dictate or record the consultation; the doctor reviews and confirms every prescription.",
  h1: "AI medical scribe for doctors in India",
  lead: "ScribeKare includes an AI scribe that drafts prescriptions from Hindi or English speech for doctors in India. Clinic plans with the scribe start at ₹48,999 for the first year, excluding GST.",
  sections: [
    ["What is the difference between dictation and consultation?", ["In dictation mode the doctor speaks the findings after or during the visit: diagnosis, medicines, tests and advice. It suits doctors who already think in prescription order and want to stop typing.", "In consultation mode the doctor and patient simply talk. The draft is prepared from the conversation, so the doctor spends the time facing the patient instead of a screen."]],
    ["Who has the final say?", ["The doctor does. Nothing reaches the patient until the doctor has reviewed and confirmed it. The scribe is designed not to add medicines or tests that were not spoken.", "Speech recognition can still mishear a word, a dose or a no. Read the transcript and the draft before confirming, especially in noisy rooms or with strong local dialects."]],
    ["How are tests and medicines matched?", ["Tests are matched first with your hospital list, which carries your prices, and then with a master list by name. Medicines can be searched in your own list and the master list."]],
    ["What happens to the audio?", ["The recording is used to make the note and is then deleted. What remains is the text the doctor confirmed. Usage is counted in credits, which are shown inside the product."]],
    ["How do you start using it?", ["Keep your usual routine for the first few days and compare the draft with what you would have written. Say medicine name, strength, frequency and duration in one sentence. Say tests by their usual names, and state clearly what is absent, such as no vomiting."]]
  ],
  faq: [["Which languages are supported?", "Hindi and English."], ["Can the scribe prescribe on its own?", "No. The doctor reviews and confirms everything."], ["Can I edit the draft?", "Yes. Every field can be changed before you confirm."], ["Is the audio stored?", "No. It is deleted after the note is made."], ["Which plans include it?", "The Dictation and Consultation plans."]] },
{ slug: 'pharmacy-and-lab-software', name: 'Pharmacy and lab software',
  title: "Pharmacy and Lab Software for Clinics | ScribeKare",
  desc: "Pharmacy stock by batch and expiry, Schedule H1 and X registers, and lab reports with QR checks. From ₹30,999 a year.",
  h1: "Pharmacy and lab software for clinics and hospitals",
  lead: "ScribeKare has pharmacy and lab portals for Indian clinics, nursing homes and hospitals, linked to the doctor's prescription. Clinic Plus, which includes both, starts at ₹30,999 for the first year, excluding GST.",
  sections: [
    ["How does the pharmacy track stock?", ["Stock is held by batch and expiry date, so staff can see which pack to sell first and what is about to lapse. Billing works per pack, and returns are recorded against the sale.", "The prescription arrives from the doctor's screen. The pharmacist can untick a medicine the patient will buy elsewhere and bill only what is dispensed."]],
    ["Are Schedule H1 and X registers kept?", ["Yes. Sales of Schedule H1 and X medicines are entered in their registers from the dispensing record, so the pharmacist does not copy them into a separate book by hand. Your pharmacist remains responsible for checking that the entries meet the rules that apply to your licence."]],
    ["How does the lab work?", ["Ordered tests appear in the lab queue. Staff mark the sample collected, enter results and release the report. Values outside the reference range are flagged High or Low, and critical values stand out.", "Each parameter needs a value or a not tested mark before results are saved, which stops half-filled panels going out."]],
    ["How do patients get reports?", ["Released reports appear on the patient portal and can be exported as PDF. A QR code on the report lets a reader check that it came from the hospital."]],
    ["Who needs these portals?", ["They suit a practice that runs its own counter and collection room. Lab and pharmacy work needs separate staff logins, so plan for those people before choosing the plan."]]
  ],
  faq: [["Which clinic plan has pharmacy and lab?", "Clinic Plus and the plans above it."], ["Does it track expiry?", "Yes. Stock is recorded by batch and expiry."], ["Can lab reports be verified?", "Yes. Reports carry a QR code."], ["Can the pharmacy sell part of a prescription?", "Yes. Untick what is not dispensed."], ["Can tests have our own prices?", "Yes. Each hospital keeps its own test list and prices."]] }
];

const EXTRA = {
  'clinic-software': [
    ['How are appointment times set?', ['Each doctor sets their own consulting slots and how many patients fit in each one. The time between patients follows from those two numbers, so a busy morning and a quiet evening can be planned differently. Overlapping slots are refused, which avoids two patients being promised the same time by mistake.']],
    ['What happens to allergies?', ['An allergy is recorded once against the patient, with the reaction and how severe it is. It then appears at later visits, so the doctor does not depend on the patient remembering to mention it. Removing an allergy asks for confirmation first.']],
    ['How does the day end?', ['Reception can see which visits have been billed and which have not, including earlier days. A bill is generated only when staff ask for it, and an issued bill is not rewritten. Later charges go on a further bill, so the figures you printed yesterday stay the same today.']],
    ['How do you move from paper?', ['Start with registration and prescriptions for a week, then add billing. Enter your usual medicines and tests with your own prices, and show the front desk how to check in a patient before the first busy morning.']]
  ],
  'nursing-home-software': [
    ['How do ward tests stay visible?', ['Tests ordered for an admitted patient stay in the lab list across days until they are dealt with, and a sample that has waited too long is flagged. A night order is therefore still in front of the morning staff.']],
    ['How are medicines for inpatients handled?', ['Orders written on the ward reach the pharmacy screen under the patient, ward and bed. Staff can see what has been sent and what is still pending, without phoning the ward or walking over with a slip.']],
    ['How are rooms and duty managed?', ['Consulting rooms are listed by name and number, and a doctor chooses their room when marking themselves present. Staff attendance is kept by date, so the owner can see who was on duty on any day.']],
    ['How should a nursing home start?', ['Set up wards, beds and room charges first, then staff logins. Run outpatient work for a few days before moving admissions onto the system, so staff learn one routine at a time.']]
  ],
  'hospital-management-software': [
    ['How does each doctor work?', ['Every doctor has their own queue, availability and patients for the day. Vitals taken by a nurse appear on the consultation screen, and the doctor can send a patient back for a recheck before starting.']],
    ['How are money matters controlled?', ['Payments are recorded by method, refunds are linked to what they refund, and pharmacy sales are billed separately from consultation and test charges. Issued bills are kept as they were, and later charges appear on a further bill.']],
    ['What does the administrator see each day?', ['The overview shows the day’s consultations, tests, admissions and patient ratings. Attendance is grouped by date, and the audit log lists the events an administrator needs, such as account changes, refunds and corrections to patient records.']],
    ['How is patient information organised?', ['One patient record carries visits, vitals, allergies, reports and bills. Staff see the parts their role needs, and patients see their own prescriptions, reports and invoices on their portal.']],
    ['How do staff stay in step?', ['Staff chat keeps work messages inside the system, so a ward request or a billing question does not depend on personal phones. Discharge summaries, consent forms and referrals are kept with the patient, where the next person on duty can find them.']],
    ['How should a hospital roll it out?', ['Begin with registration, the outpatient queue and billing. Add lab and pharmacy once test and medicine lists are loaded with prices, then admissions. Name one person in each department to collect problems during the first week.']]
  ],
  'ai-medical-scribe-india': [
    ['What can be done before confirming?', ['The draft appears as normal fields: complaint, diagnosis, medicines, tests, advice and follow-up. Common phrases can be added with one tap and removed the same way. Medicines show dose, frequency, duration and schedule on separate lines, so a wrong value is easy to spot.']],
    ['What if the page is refreshed?', ['The draft being worked on is kept in that browser tab, so an accidental refresh does not wipe what was typed or prepared. It is cleared once the prescription is confirmed.']],
    ['How long can a dictation be?', ['One dictation runs for up to 2 minutes, with a countdown on screen. Short, orderly dictation usually gives a cleaner draft than one long, rambling recording.']],
    ['Can you check the words before the draft?', ['In dictation, the English text of what you said appears on screen and can be corrected before you ask for the draft. You can accept it or discard it and record again. Checking a drug name or a number here takes a few seconds and prevents rework later.']],
    ['Which doctors benefit most?', ['Doctors who see many patients and type slowly often gain the most from dictation. Those who prefer to keep eye contact may prefer consultation mode. Try both on ordinary cases during a trial before choosing.']]
  ],
  'pharmacy-and-lab-software': [
    ['What happens at the pharmacy counter?', ['The pharmacist sees the waiting patient, opens the prescription and checks each medicine with its quantity. Payment is collected, the medicines are marked dispensed and a pharmacy invoice can be generated for the sale.']],
    ['How are samples identified?', ['Before a sample is marked collected, staff confirm the patient’s identity on screen. Each test shows the tube to use and whether fasting is needed, which helps avoid a second needle.']],
    ['How are results presented?', ['Results are reviewed in a table with the value, unit, reference range and status before they are saved. Patients see values in the normal range in green and those outside it in red, with any lab note below.']],
    ['What if a medicine is not in stock?', ['The pharmacist can choose a substitute or untick the medicine so the patient buys it elsewhere. Quantities are suggested from how often and how long the medicine is to be taken, and should be checked against the prescription before payment is collected.']],
    ['Who is responsible for accuracy?', ['The software records and displays what your staff enter. Check your test ranges, stock and prices when you set up, and have a qualified person review results before release.']]
  ]
};

const links = '<a href="/pricing">Pricing</a> · ' + PAGES.map(p => `<a href="/${p.slug}">${p.name}</a>`).join(' · ');
for (const p of PAGES) {
  const url = `${SITE}/${p.slug}`, t = types.find(x => x.key === p.type);
  const offers = (t ? t.tiers : types.filter(x => x.key === 'clinic')[0].tiers).map(x => ({ '@type': 'Offer', name: `${x.label} (first year)`, price: x.year1, priceCurrency: 'INR' }));
  const prices = t ? `<h2>What does it cost?</h2><table><tr><th>Plan</th><th>Year 1</th><th>Year 2</th></tr>${t.tiers.map(x => `<tr><td>${x.label}</td><td>${inr(x.year1)}</td><td>${inr(x.year2)}</td></tr>`).join('')}</table><p>Prices are per year, excluding GST.</p><h2>What is in the Basic plan?</h2><ul>${t.tiers[0].includes.map(i => `<li>${esc(i.t)}${i.soon ? ' (coming soon)' : ''}</li>`).join('')}</ul>` : '<p><a href="/pricing">See all ScribeKare plans and prices</a></p>';
  const ld = { '@context': 'https://schema.org', '@graph': [
    { '@type': 'BreadcrumbList', itemListElement: [{ '@type': 'ListItem', position: 1, name: 'Home', item: SITE + '/' }, { '@type': 'ListItem', position: 2, name: p.name, item: url }] },
    { '@type': 'FAQPage', mainEntity: p.faq.map(([q, a]) => ({ '@type': 'Question', name: q, acceptedAnswer: { '@type': 'Answer', text: a } })) },
    { '@type': 'SoftwareApplication', name: 'ScribeKare', applicationCategory: 'BusinessApplication', operatingSystem: 'Web', url, offers }] };
  const shell = read('pages/pricing.html');
  const head = shell.slice(0, shell.indexOf('<main'))
    .replace(/<title>.*?<\/title>/, `<title>${p.title}</title>`)
    .replace(/(name="description" content="|property="og:description" content=")[^"]*/g, (m, a) => a + p.desc)
    .replace(/(property="og:title" content=")[^"]*/, (m, a) => a + p.title)
    .split(`${SITE}/pricing`).join(url)
    .replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/, () => `<script type="application/ld+json">${JSON.stringify(ld)}</script>`);
  write(`pages/${p.slug}.html`, head + `<main class="lg-wrap" id="main"><h1>${p.h1}</h1><p>${p.lead}</p>
${p.sections.concat(EXTRA[p.slug] || []).map(([h, ps]) => `<h2>${h}</h2>${ps.map(x => `<p>${x}</p>`).join('')}`).join('')}${prices}
<h2>Frequently asked questions</h2>${p.faq.map(([q, a]) => `<h3>${q}</h3><p>${a}</p>`).join('')}
<p><a href="/#contact">Book a ScribeKare demo</a></p></main>
<footer class="lg-wrap"><p><a href="/">ScribeKare home</a> · ${links}</p><p><a href="/pages/privacy">Privacy policy</a> · <a href="/pages/terms">Terms of service</a> · support@scribekare.com</p></footer></body></html>`);
}

const add = (file, before, text) => { const s = read(file); if (!s.includes(text)) write(file, s.replace(before, () => text + before)); };
add('pages/pricing.html', '</main>', `<p>${links}</p>`);
add('pages/home.html', '</footer>', `<nav class="wrap" aria-label="Product pages"><p>${links}</p></nav>`);
add('sitemap.xml', '</urlset>', PAGES.map(p => `  <url><loc>${SITE}/${p.slug}</loc><lastmod>${new Date().toISOString().slice(0, 10)}</lastmod></url>\n`).join(''));
add('llms.txt', '- [Pricing]', PAGES.map(p => `- [${p.name}](${SITE}/${p.slug})\n`).join(''));
console.log('product pages built');