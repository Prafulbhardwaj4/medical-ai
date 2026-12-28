module.exports = {
  ui: { skip: 'Skip to content', menu: 'Menu', theme: 'Theme', login: 'Login', demo: 'Book a demo',
    home: 'Home', features: 'Features', clinic: 'Clinic', nursing: 'Nursing Home', hospital: 'Hospital',
    scribe: 'AI Scribe', pricing: 'Pricing', pharmacy: 'Pharmacy and Lab', about: 'About and contact',
    privacy: 'Privacy', terms: 'Terms', product: 'Product', company: 'Company', language: 'Language',
    legal: { privacyUrl: '/pages/privacy', note: '',
      privacy: ['Privacy Policy | ScribeKare', 'How ScribeKare handles information for hospitals, staff and patients.'],
      terms: ['Terms of Service | ScribeKare', 'The terms for using ScribeKare.'] },
    faq: 'Questions and answers', cta: 'See it with your own workflow', seePricing: 'See pricing',
    year1: 'first year', year2: 'second year', soon: 'coming soon',
    form: { title: 'Book a demo', hospital: 'Hospital name', name: 'Your name', phone: 'Phone number', email: 'Email',
      state: 'State', city: 'City', lang: 'Most commonly used language', plan: 'Plan you are interested in', unsure: 'Not sure yet',
      more: 'Anything else? (optional)', send: "Send. We'll reach out", fine: 'We use these details only to contact you about ScribeKare.',
      ok: 'Thanks. Our team will reach out shortly. We have received your details.', nojs: 'The form needs JavaScript. You can email us at',
      msg: { required: 'Please fill in all required fields.', phone: 'Phone number must be exactly 10 digits.', email: 'Please enter a valid email address.',
        busy: 'Too many requests from this device. Please try again in a while.', fail: 'Something went wrong. Please try again.', sending: 'Sending…' } } },
  pages: {
    '': {
      title: 'ScribeKare: Clinic and Hospital Software with AI Scribe', desc: 'Software with an AI scribe for Indian clinics, nursing homes and hospitals. From {{from}} a year plus GST.',
      h1: 'Run your clinic or hospital on one connected system', form: true,
      lead: 'ScribeKare is software with an AI scribe for clinics, nursing homes and hospitals in India. Plans start from {{from}} a year, plus GST.',
      body: `<h2>Who is it for?</h2><div class="cards">
<article class="card"><h3><a href="/clinic-software">Clinic</a></h3><p>Tokens, prescriptions and billing for a single-doctor practice.</p></article>
<article class="card"><h3><a href="/nursing-home-software">Nursing Home</a></h3><p>OPD plus admissions, beds, nursing notes and discharge, up to 15 beds.</p></article>
<article class="card"><h3><a href="/hospital-management-software">Hospital</a></h3><p>Multi-doctor work with unlimited beds and setup support.</p></article></div>
<h2>What can it do?</h2><ul>
<li><a href="/features">OPD queue and appointments</a></li><li><a href="/nursing-home-software">IPD admissions and discharge</a></li>
<li><a href="/features">GST billing and day-end closing</a></li><li><a href="/pharmacy-and-lab-software">Pharmacy and lab</a></li>
<li><a href="/features">Patient portal and WhatsApp reminders</a></li><li><a href="/ai-medical-scribe-india">AI medical scribe in Hindi and English</a></li></ul>
<h2>How does the AI scribe work?</h2><ol><li>The doctor dictates, or talks with the patient, depending on the plan.</li><li>ScribeKare drafts the prescription.</li><li>The doctor reviews and confirms it.</li></ol>`,
      faq: [['How much does ScribeKare cost?', 'Plans start from {{from}} for the first year. All prices are per year, and GST is charged as applicable.'],
        ['Is there a free trial?', 'Yes. The free trial lasts 7 days or the first 200 patients.'],
        ['Which languages does the AI scribe support?', 'Hindi and English.'],
        ['Does the doctor stay in control?', 'Yes. The doctor reviews and confirms what the AI scribe drafts.']]
    },
    pricing: {
      title: 'ScribeKare Pricing: Clinic and Hospital Plans', desc: 'Yearly first and second year prices for clinic, nursing home and hospital plans. From {{from}} plus GST.',
      h1: 'ScribeKare pricing', offers: 'all',
      lead: 'ScribeKare is priced per year for clinics, nursing homes and hospitals in India. Plans start from {{from}} for the first year, plus GST.',
      body: `<p>Last updated: 28 December 2026. All prices are per year, and GST is charged as applicable. Each plan shows its first-year and second-year price.</p>
<h2>Which plan type fits you?</h2><p>Choose by the size of your practice. Clinic plans include 1 doctor, and a second can be added. Nursing Home plans include 3 doctors, a fourth can be added, and cover up to 15 beds. Hospital plans include 6 doctors, a seventh can be added, with unlimited beds.</p>
<h2>Which level should you choose?</h2><p>Basic covers daily work without the AI scribe. Clinics also have Plus, which adds lab and pharmacy. Dictation lets the doctor speak the diagnosis, medicines and tests. Consultation records the conversation between doctor and patient and drafts the prescription from it.</p>
{{plans:all}}
<h2>What about Enterprise?</h2><p>Hospital groups and large organisations get a plan built around their needs, priced on request. <a href="/about-contact#contact">Tell us your requirements</a>.</p>`,
      faq: [['Are these prices monthly?', 'No. All prices are per year.'], ['Is GST included?', 'No. GST is charged as applicable.'],
        ['Is there a free trial?', 'Yes. The free trial lasts 7 days or the first 200 patients.'],
        ['Can AI scribe credits be topped up?', 'Yes. Credits are visible on the dashboard and extra credits can be added.']]
    },
    'about-contact': {
      title: 'About ScribeKare and Contact', desc: 'About ScribeKare Technologies Private Limited, support email and demo request form. Plans from {{from}} a year.',
      h1: 'About us and contact', form: true,
      lead: 'ScribeKare is made by ScribeKare Technologies Private Limited for clinics, nursing homes and hospitals in India. Plans start from {{from}} a year, plus GST.',
      body: `<h2>What are we building?</h2><p>A healthcare day involves many handovers. A patient is registered at the front desk, waits with a token, has vitals recorded, sees the doctor, pays a bill and may then need medicines or tests. When each step lives in a separate register or program, staff type the same details again and patients wait. ScribeKare keeps these steps connected, so the next person can continue from where the last one stopped.</p>
<p>We also build an AI scribe, because writing takes time away from the patient. It drafts from what is spoken in Hindi or English. The doctor reviews and confirms the draft, so medical decisions stay with the doctor.</p>
<h2>Who do we work with?</h2><p>Our plans are shaped around three settings. A <a href="/clinic-software">clinic</a> needs a quick queue, prescriptions and billing. A <a href="/nursing-home-software">nursing home</a> also needs admissions, beds, nursing notes and discharge summaries. A <a href="/hospital-management-software">hospital</a> needs the same work across more doctors and beds. Hospital groups can ask for an Enterprise plan.</p>
<h2>What happens after you ask for a demo?</h2><p>Send the form below and our team will contact you using the phone number or email you give. It helps to tell us how many doctors you have, roughly how many consultations you see in a month, whether you admit patients, and which language your staff use most. If you run your own pharmacy or lab, mention that too, so the demo can cover those counters.</p>
<p>You do not need to choose a plan before writing to us. Select “Not sure yet” and describe how your day works. You can also compare the levels on the <a href="/pricing">pricing page</a> first. The free trial lasts 7 days or the first 200 patients.</p>
<h2>How can you reach support?</h2><p>Email <a href="mailto:support@scribekare.com">support@scribekare.com</a>. Please include your hospital or clinic name and a short description of what you need. Do not send patient names, reports or other medical details by email. For a problem in the software, tell us which screen you were on, what you expected and what happened instead.</p>`,
      faq: [['Do I need to pick a plan before a demo?', 'No. You can select Not sure yet in the form.'], ['What is the support email?', 'support@scribekare.com']]
    },
    'clinic-software': {
      title: 'Clinic Management Software in India | ScribeKare', desc: 'Tokens, prescriptions, GST billing and AI scribe for Indian clinics. From {{from:clinic}} a year plus GST.',
      h1: 'Clinic software for a busy OPD', offers: 'clinic',
      lead: 'ScribeKare is clinic software for single-doctor practices in India, with an optional second doctor. Plans start from {{from:clinic}} a year, plus GST.',
      body: `<h2>Who is it for?</h2><p>It suits an outpatient clinic where one doctor works with a receptionist and a compounder. Each of them has a login, so the front desk can register patients while the doctor keeps consulting. If a second doctor joins, you can add them.</p>
<h2>How does a visit flow?</h2><ol><li>Reception registers the patient and gives a token, or the patient books an appointment online.</li><li>The compounder or doctor records vitals.</li><li>The doctor consults and writes a prescription that carries QR verification.</li><li>The clinic makes a GST bill and takes cash, UPI or card.</li><li>At the end of the day, you close the day's collections.</li></ol>
<h2>What is included?</h2><ul><li>Patient registration, token queue and online appointments</li><li>Consultation, vitals and prescriptions</li><li>Billing, refunds and day-end closing</li><li>WhatsApp reminders and tokens</li><li>Patient portal, audit trail and staff attendance</li></ul>
<h2>Do you need lab and pharmacy?</h2><p>Choose Plus if your clinic runs its own lab or medicine counter. These need separate lab and pharmacy staff. See <a href="/pharmacy-and-lab-software">pharmacy and lab software</a>. If typing slows the doctor down, look at Dictation or Consultation and read about the <a href="/ai-medical-scribe-india">AI scribe</a>.</p>
<h2>Clinic plans and prices</h2>{{plans:clinic}}`,
      faq: [['Can two doctors use a clinic plan?', 'Yes. One doctor is included and a second doctor can be added.'], ['Does Basic include the AI scribe?', 'No. The AI scribe comes with Dictation and Consultation.'], ['Can patients book online?', 'Yes. Online appointments are part of the clinic plans.'], ['Is there a free trial?', 'Yes, for 7 days or the first 200 patients.']]
    },
    'nursing-home-software': {
      title: 'Nursing Home Software with IPD | ScribeKare', desc: 'OPD, admissions, beds, discharge and billing for nursing homes up to 15 beds. From {{from:nursing_home}} a year plus GST.',
      h1: 'Nursing home software for OPD and IPD', offers: 'nursing_home',
      lead: 'ScribeKare is nursing home software that keeps OPD and IPD together for up to 15 beds, with 3 doctors included and a fourth optional. Plans start from {{from:nursing_home}} a year, plus GST.',
      body: `<h2>Who is it for?</h2><p>It is for a nursing home that sees outpatients every day and also admits them. The same patient record follows the person from the front desk to the ward and on to discharge, and staff logins are unlimited.</p>
<h2>How does an admission flow?</h2><ol><li>Admit the patient from OPD or through emergency intake.</li><li>Allot a ward and bed.</li><li>Record nursing notes and medicine orders during the stay.</li><li>Watch the live bill as charges are added.</li><li>Prepare the discharge summary, and the invoice is made at discharge.</li></ol>
<h2>What is included?</h2><ul><li>Everything in Clinic Plus, including lab and pharmacy</li><li>Admissions, beds, wards and discharge</li><li>Consent forms and medico-legal case records</li><li>Referral to other hospitals</li><li>Staff chat and an analytics dashboard</li></ul>
<h2>Where does the AI scribe fit?</h2><p>Dictation and Consultation plans add the <a href="/ai-medical-scribe-india">AI scribe</a>. All doctors share a monthly credit pool that is shown on the dashboard, and extra credits are available. The doctor reviews the draft before using it.</p>
<h2>Nursing home plans and prices</h2>{{plans:nursing_home}}`,
      faq: [['How many beds are covered?', 'Up to 15 beds.'], ['Do we need a separate OPD program?', 'No. OPD and IPD work in the same system.'], ['How many doctors can use it?', 'Three doctors are included and a fourth can be added.'], ['What if we have more than 15 beds?', 'Look at the Hospital plans, which have unlimited beds.']]
    },
    'hospital-management-software': {
      title: 'Hospital Management Software India | ScribeKare', desc: 'Multi-doctor OPD, IPD, pharmacy, lab and billing with unlimited beds. From {{from:hospital}} a year plus GST.',
      h1: 'Hospital management software for multi-doctor teams', offers: 'hospital',
      lead: 'ScribeKare is hospital management software for multi-doctor hospitals in India, with 6 doctors included, a seventh optional and unlimited beds. Plans start from {{from:hospital}} a year, plus GST.',
      body: `<h2>Who is it for?</h2><p>It is for hospitals where reception, doctors, nurses, the lab, the pharmacy and the billing desk all work on the same patients. Instead of passing paper between counters, each team records its part in one system. Setup support from our team is included.</p>
<h2>How does work move between departments?</h2><ol><li>Reception registers the patient and manages the queue.</li><li>The doctor consults and orders medicines or tests.</li><li>The lab tracks samples and records results.</li><li>The pharmacy bills medicines from stock.</li><li>For admitted patients, nurses add notes and the bill builds up until discharge.</li></ol>
<h2>What is included?</h2><ul><li>OPD, IPD, wards, beds and discharge summaries</li><li>Pharmacy and lab portals</li><li>GST billing with cash, UPI and card</li><li>Emergency intake, referrals, consent and medico-legal records</li><li>Patient portal, staff chat, attendance, audit trail and analytics</li></ul>
<h2>What should you ask in a demo?</h2><p>Bring one real workflow, such as an emergency admission or a discharge with pending lab results, and ask to see it step by step. Tell us how many doctors, beds and counters you have. Groups with several sites can ask about Enterprise, priced on request.</p>
<h2>Hospital plans and prices</h2>{{plans:hospital}}`,
      faq: [['Is there a bed limit?', 'No. Hospital plans cover unlimited beds.'], ['How many doctors are included?', 'Six, and a seventh can be added.'], ['Do you help with setup?', 'Yes. Setup support from our team is included.'], ['What about hospital groups?', 'Enterprise is priced on request.']]
    },
    'ai-medical-scribe-india': {
      title: 'AI Medical Scribe in India, Hindi and English', desc: 'AI scribe for Indian doctors: Dictation or Consultation, Hindi and English speech. Plans from {{from}} a year plus GST.',
      h1: 'An AI medical scribe for Indian doctors', offers: 'clinic',
      lead: 'ScribeKare is an AI medical scribe that drafts prescriptions from Hindi or English speech for clinics, nursing homes and hospitals in India. Software plans start from {{from}} a year plus GST, and the AI scribe comes with Dictation and Consultation plans.',
      body: `<h2>How are Dictation and Consultation different?</h2><p><strong>Dictation:</strong> the doctor speaks the diagnosis, medicines and tests after or during the visit, with a limit of 2 minutes per consultation. It suits doctors who like to decide first and state the plan clearly.</p><p><strong>Consultation:</strong> the doctor and patient simply talk, the conversation is recorded, and the prescription is drafted from it. It suits doctors who want to keep their attention on the patient.</p>
<h2>Which languages can you speak?</h2><p>Hindi and English. Talk in the way that is natural in your consulting room.</p>
<h2>Who has the final say?</h2><p>The doctor. Every draft is reviewed and confirmed by the doctor before it is used. Nothing that was not spoken is added. Speech can still be heard wrongly, so check names, doses and durations carefully, and correct anything that is off.</p>
<h2>What are scribe credits?</h2><p>Credits are your allowance for using the AI scribe. You can see them on the dashboard, so you know what is left. In nursing home and hospital plans, doctors share a monthly pool. If you need more, extra credits can be added. Ask us in a demo how your consultation volume compares with the allowance.</p>
<h2>How should you prepare for good results?</h2><ul><li>Use a quiet place where possible.</li><li>Speak medicine names and doses clearly.</li><li>Say the duration and timing for each medicine.</li><li>Tell the patient that the consultation is being recorded and take consent.</li><li>Read the draft before confirming.</li></ul>
<p>Compare the levels on the <a href="/pricing">pricing page</a>, or see how the scribe fits a <a href="/clinic-software">clinic</a>, <a href="/nursing-home-software">nursing home</a> or <a href="/hospital-management-software">hospital</a>.</p>`,
      faq: [['Does the AI scribe replace the doctor?', 'No. It drafts, and the doctor reviews and confirms.'], ['Can I speak in Hindi?', 'Yes. Hindi and English are supported.'], ['Is there a dictation time limit?', 'Yes, 2 minutes per consultation.'], ['Is the AI scribe in every plan?', 'No. It comes with Dictation and Consultation plans.']]
    },
    'pharmacy-and-lab-software': {
      title: 'Pharmacy and Lab Software | ScribeKare', desc: 'Batch and expiry stock, Schedule H1 and X registers, lab samples and QR-verified reports. From {{from:clinic}} a year.',
      h1: 'Pharmacy and lab software connected to the doctor', offers: 'all',
      lead: 'ScribeKare gives clinics, nursing homes and hospitals a pharmacy counter and lab portal connected to patient care. It comes with Clinic Plus and higher clinic plans and with nursing home and hospital plans; software pricing starts from {{from}} a year plus GST.',
      body: `<h2>What happens at the pharmacy counter?</h2><p>Stock is held by batch and expiry date, so staff can see which batch they are selling and which is nearing expiry. Bills are made per pack, and returns are recorded. Pharmacy staff use their own portal, separate from reception and the doctor.</p>
<h2>How are Schedule H1 and X medicines tracked?</h2><p>The software keeps Schedule H1 and X registers. Your pharmacist remains responsible for checking the prescription, entering correct details and meeting the rules that apply to your pharmacy.</p>
<h2>How does a lab test move?</h2><ol><li>The test is chosen from your test catalog.</li><li>Lab staff track the sample.</li><li>Results are entered and High, Low and critical values are flagged.</li><li>The report is issued with QR verification.</li></ol>
<p>A flag draws attention to a value; it does not interpret it. That remains the work of the qualified professional.</p>
<h2>Why keep them in the same system?</h2><p>When the front desk, doctor, lab and pharmacy use one patient record, fewer details need to be typed again. It also helps you see what was advised and what was billed.</p>
<h2>What do you need to start?</h2><p>Keep your test list, reference ranges and current stock with batch and expiry ready. Plan for separate lab and pharmacy staff. See <a href="/pricing">all plans</a> or <a href="/about-contact#contact">book a demo</a> with your own counter workflow in mind.</p>`,
      faq: [['Does Clinic Basic include pharmacy and lab?', 'No. Choose Clinic Plus or a higher clinic plan.'], ['Are lab reports verifiable?', 'Yes. Reports carry QR verification.'], ['Can pharmacy returns be recorded?', 'Yes.'], ['Is expiry tracked?', 'Yes, stock is kept by batch and expiry.']]
    },
    features: {
      title: 'ScribeKare Features: OPD, IPD, Billing and More', desc: 'OPD, IPD, billing, patient portal, WhatsApp reminders and appointments in one system. From {{from}} a year plus GST.',
      h1: 'Features for the whole patient visit',
      lead: 'ScribeKare is one system for OPD, IPD, billing, appointments and patient follow-up in Indian clinics, nursing homes and hospitals. Plans start from {{from}} a year, plus GST, and features depend on the plan.',
      body: `<h2>How does OPD work?</h2><p>Reception registers the patient and issues a token. Vitals are recorded, the doctor sees the queue, and the prescription is written with QR verification. This is the base of every <a href="/clinic-software">clinic plan</a>.</p>
<h2>What does IPD cover?</h2><p>Admissions, beds, wards, nursing notes, medicine orders, discharge and discharge summaries. A live bill grows during the stay and the invoice is made at discharge. IPD comes with <a href="/nursing-home-software">nursing home</a> and <a href="/hospital-management-software">hospital</a> plans.</p>
<h2>How is billing handled?</h2><p>Make GST bills, accept cash, UPI or card, record refunds and close the day. Day-end closing gives the desk a clear point to check collections.</p>
<h2>How do appointments and reminders help?</h2><p>Patients can book appointments online. WhatsApp reminders and tokens help them know when to come, which can make the waiting area easier to manage.</p>
<h2>What is the patient portal?</h2><p>It gives patients their own login to the system, separate from staff screens. Ask us in a demo to show exactly what your patients will see, using your kind of visit.</p>
<h2>What helps you run the team?</h2><p>Staff attendance and an audit trail are in every plan. Nursing home and hospital plans also have staff chat and an analytics dashboard.</p>
<h2>What else is connected?</h2><ul><li><a href="/pharmacy-and-lab-software">Pharmacy and lab portals</a></li><li><a href="/ai-medical-scribe-india">AI scribe in Hindi and English</a></li><li><a href="/pricing">Plan-by-plan pricing</a></li></ul>`,
      faq: [['Are all features in every plan?', 'No. Features depend on the plan type and level.'], ['Is IPD in clinic plans?', 'No. IPD comes with nursing home and hospital plans.'], ['Are WhatsApp reminders available?', 'Yes.'], ['Can patients book online?', 'Yes.']]
    }
  }
};