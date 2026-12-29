module.exports = {
  ui: { skip: 'सीधे मुख्य भाग पर जाएँ', menu: 'मेन्यू', theme: 'थीम', login: 'Login', demo: 'Demo बुक करें',
    home: 'होम', features: 'सुविधाएँ', clinic: 'Clinic', nursing: 'Nursing Home', hospital: 'Hospital',
    scribe: 'AI Scribe', pricing: 'कीमत', pharmacy: 'Pharmacy और Lab', about: 'हमारे बारे में और संपर्क',
    privacy: 'Privacy', terms: 'Terms', product: 'प्रोडक्ट', company: 'कंपनी', language: 'भाषा',
    legal: { privacyUrl: '/hi/privacy', note: 'ध्यान दें: यह कानूनी दस्तावेज़ अंग्रेज़ी में है। कोई सवाल हो तो support@scribekare.com पर लिखें।',
      privacy: ['Privacy Policy | ScribeKare', 'ScribeKare hospital, staff और मरीज़ों की जानकारी कैसे सँभालता है।'],
      terms: ['Terms of Service | ScribeKare', 'ScribeKare इस्तेमाल करने की शर्तें।'] },
    faq: 'सवाल और जवाब', cta: 'अपने काम के तरीके पर इसे देखें', seePricing: 'कीमत देखें',
    year1: 'पहला साल', year2: 'दूसरा साल', soon: 'जल्द आ रहा है',
    form: { title: 'Demo बुक करें', hospital: 'Hospital का नाम', name: 'आपका नाम', phone: 'फ़ोन नंबर', email: 'ईमेल',
      state: 'राज्य', city: 'शहर', lang: 'सबसे ज़्यादा बोली जाने वाली भाषा', plan: 'किस plan में रुचि है', unsure: 'अभी तय नहीं',
      more: 'कुछ और? (ज़रूरी नहीं)', send: 'भेजें, हम संपर्क करेंगे', fine: 'ये जानकारी सिर्फ़ ScribeKare के बारे में आपसे संपर्क करने के लिए है।',
      ok: 'धन्यवाद। हमारी टीम जल्द संपर्क करेगी। आपकी जानकारी मिल गई है।', nojs: 'फ़ॉर्म के लिए JavaScript चाहिए। आप हमें ईमेल कर सकते हैं:',
      msg: { required: 'सभी ज़रूरी जानकारी भरें।', phone: 'फ़ोन नंबर ठीक 10 अंकों का होना चाहिए।', email: 'सही ईमेल पता लिखें।',
        busy: 'इस डिवाइस से बहुत सारी requests आई हैं। कुछ देर बाद कोशिश करें।', fail: 'कुछ गड़बड़ हुई। दोबारा कोशिश करें।', sending: 'भेजा जा रहा है…' } } },
  include: {
    'Receptionist, doctor and compounder logins': 'Receptionist, doctor और compounder के login',
    'Patient registration and token queue': 'मरीज़ का registration और token queue',
    'Online appointments': 'Online appointment',
    'Vitals recording (by the compounder or the doctor)': 'Vitals दर्ज करना (compounder या doctor)',
    'Consultation and prescriptions with QR verification': 'Consultation और QR से जाँचे जा सकने वाले prescription',
    'GST billing (cash, UPI, card), refunds and day-end closing': 'GST billing (cash, UPI, card), refund और दिन का हिसाब',
    'WhatsApp reminders and tokens': 'WhatsApp reminder और token',
    'Patient portal': 'मरीज़ों के लिए portal',
    'Audit trail and staff attendance': 'किसने क्या किया उसका record और staff की हाज़िरी',
    'Everything in Clinic Plus': 'Clinic Plus की सारी सुविधाएँ',
    'IPD: admissions, beds and wards': 'IPD: भर्ती, bed और ward',
    'Discharge and discharge summary': 'Discharge और discharge summary',
    'Nursing notes and medicine orders for admitted patients': 'भर्ती मरीज़ों के nursing notes और दवा के order',
    'Live bill and automatic invoice at discharge': 'चलता हुआ bill और discharge पर अपने आप invoice',
    'Emergency intake': 'Emergency में भर्ती',
    'Referral of patients to other hospitals': 'मरीज़ को दूसरे hospital में refer करना',
    'Consent forms': 'सहमति (consent) फ़ॉर्म',
    'Medico-legal case (MLC) records': 'MLC के record',
    'Staff chat': 'Staff के लिए chat',
    'Analytics dashboard': 'आँकड़ों का dashboard',
    'Unlimited staff logins': 'जितने चाहें staff login',
    'Pre-filled templates for prescriptions, diagnoses and discharge summaries': 'Prescription, diagnosis और discharge summary के तैयार template',
    'IPD order sets': 'IPD order set',
    'Everything in Nursing Home Basic': 'Nursing Home Basic की सारी सुविधाएँ',
    'Built for multi-doctor hospitals: 6 doctors included': 'कई doctor वाले hospital के लिए: 6 doctor शामिल',
    'Setup support from our team': 'शुरुआत में हमारी टीम की मदद',
    'Maternity management': 'Maternity का प्रबंधन',
    'OT and surgery documentation': 'OT और surgery के record',
    'Blood bank': 'Blood bank',
    'Everything in Basic': 'Basic की सारी सुविधाएँ',
    'Lab portal: test catalog, sample tracking, results with High/Low and critical flags, QR-verified reports': 'Lab portal: test की सूची, sample tracking, High/Low और critical निशान, QR वाली report',
    'Pharmacy portal: stock by batch and expiry, per-pack billing, Schedule H1 and X registers, returns': 'Pharmacy portal: batch और expiry के हिसाब से stock, pack की billing, Schedule H1 और X register, वापसी',
    'Needs separate lab and pharmacy staff': 'Lab और pharmacy के लिए अलग staff चाहिए',
    'Everything in Plus': 'Plus की सारी सुविधाएँ',
    'AI scribe in dictation mode: the doctor dictates diagnosis, medicines and tests (limit 2 minutes per consultation)': 'AI scribe Dictation: doctor बीमारी, दवा और test बोलते हैं (हर consultation में 2 मिनट तक)',
    'The doctor reviews and confirms every line': 'Doctor हर line जाँचकर पक्की करते हैं',
    'AI scribe with full consultation recording: the doctor and patient just talk, and the prescription is drafted from the conversation': 'AI scribe पूरी recording के साथ: doctor और मरीज़ बात करें, उसी से prescription का draft बनता है',
    'The doctor reviews and confirms': 'Doctor जाँचकर पक्का करते हैं',
    'Scribe credits visible on the dashboard': 'Scribe credit dashboard पर दिखते हैं',
    'Extra credits can be added': 'और credit जोड़े जा सकते हैं',
    'AI scribe in dictation mode (2 minutes per consultation), shared by all doctors': 'AI scribe Dictation (हर consultation में 2 मिनट), सभी doctor के लिए साझा',
    'Monthly credit pool shown on the dashboard': 'महीने के साझा credit dashboard पर दिखते हैं',
    'Extra credits available': 'अतिरिक्त credit मिल सकते हैं',
    'Everything in Hospitals Basic': 'Hospitals Basic की सारी सुविधाएँ',
    'AI scribe with full consultation recording, shared by all doctors': 'AI scribe पूरी consultation recording के साथ, सभी doctor के लिए साझा'
  },
  pages: {
    '': {
      title: 'ScribeKare: Clinic और Hospital Software, AI Scribe', desc: 'Clinic, Nursing Home और Hospital के लिए AI scribe वाला software। {{from}} सालाना से, GST अलग।',
      h1: 'पूरा clinic या hospital एक ही system पर', form: true,
      lead: 'ScribeKare भारत के clinic, Nursing Home और hospital के लिए AI scribe वाला software है। इसके plan {{from}} सालाना से शुरू होते हैं, GST अलग।',
      body: `<p>ScribeKare का उच्चारण: स्क्राइबकरे</p><h2>यह किसके लिए है?</h2><div class="cards">
<article class="card"><h3><a href="/hi/clinic-software">Clinic</a></h3><p>एक doctor की practice के लिए token, prescription और billing।</p></article>
<article class="card"><h3><a href="/hi/nursing-home-software">Nursing Home</a></h3><p>OPD के साथ भर्ती, bed, nursing notes और discharge, 15 bed तक।</p></article>
<article class="card"><h3><a href="/hi/hospital-management-software">Hospital</a></h3><p>कई doctor, जितने चाहें bed और शुरुआत में मदद।</p></article></div>
<h2>इसमें क्या-क्या है?</h2><ul>
<li><a href="/hi/features">OPD queue और appointment</a></li><li><a href="/hi/nursing-home-software">IPD में भर्ती और discharge</a></li>
<li><a href="/hi/features">GST billing और दिन का हिसाब</a></li><li><a href="/hi/pharmacy-and-lab-software">Pharmacy और lab</a></li>
<li><a href="/hi/features">मरीज़ portal और WhatsApp reminder</a></li><li><a href="/hi/ai-medical-scribe-india">हिंदी और अंग्रेज़ी में AI scribe</a></li></ul>
<h2>AI scribe कैसे काम करता है?</h2><ol><li>Plan के हिसाब से doctor बोलकर लिखवाते हैं या मरीज़ से बात करते हैं।</li><li>ScribeKare prescription का draft बनाता है।</li><li>Doctor उसे जाँचकर पक्का करते हैं।</li></ol>`,
      faq: [['ScribeKare की कीमत क्या है?', 'पहले साल के plan {{from}} से शुरू होते हैं। सभी कीमतें सालाना हैं, GST नियम के अनुसार अलग लगता है।'],
        ['क्या free trial है?', 'हाँ। Free trial 7 दिन या पहले 200 मरीज़ तक है।'],
        ['AI scribe कौन सी भाषा समझता है?', 'हिंदी और अंग्रेज़ी।'],
        ['आखिरी फ़ैसला किसका होता है?', 'Doctor का। AI scribe का draft doctor जाँचकर पक्का करते हैं।']]
    },
    pricing: {
      title: 'ScribeKare कीमत: Clinic और Hospital Plan', desc: 'Clinic, Nursing Home और Hospital plan की सालाना कीमत। {{from}} से शुरू, GST अलग।',
      h1: 'ScribeKare की कीमत', offers: 'all',
      lead: 'ScribeKare की कीमत clinic, Nursing Home और hospital के लिए सालाना होती है। Plan पहले साल {{from}} से शुरू होते हैं, GST अलग।',
      body: `<p>आखिरी अपडेट: 28 दिसंबर 2026। हर plan में पहले और दूसरे साल की कीमत लिखी है। GST नियम के अनुसार अलग लगता है।</p>
<h2>आपके लिए कौन सा plan प्रकार सही है?</h2><p>अपनी practice के आकार से चुनें। Clinic plan में 1 doctor शामिल है और दूसरा जोड़ा जा सकता है। Nursing Home plan में 3 doctor शामिल हैं, चौथा जोड़ा जा सकता है, और 15 bed तक चलता है। Hospital plan में 6 doctor शामिल हैं, सातवाँ जोड़ा जा सकता है, और bed की कोई सीमा नहीं है।</p>
<h2>कौन सा level चुनें?</h2><p>Basic रोज़ के काम के लिए है, इसमें AI scribe नहीं है। Clinic में Plus भी है, जिसमें lab और pharmacy जुड़ते हैं। Dictation में doctor बीमारी, दवा और test बोलते हैं। Consultation में doctor और मरीज़ की बातचीत से prescription का draft बनता है।</p>
{{plans:all}}
<h2>Enterprise क्या है?</h2><p>Hospital group और बड़े संस्थानों के लिए plan उनकी ज़रूरत के हिसाब से बनता है, कीमत पूछने पर बताई जाती है। <a href="/hi/about-contact#contact">अपनी ज़रूरत बताएँ</a>।</p>`,
      faq: [['क्या ये कीमतें महीने की हैं?', 'नहीं। सभी कीमतें सालाना हैं।'], ['क्या GST शामिल है?', 'नहीं। GST नियम के अनुसार अलग लगता है।'],
        ['क्या free trial है?', 'हाँ। Free trial 7 दिन या पहले 200 मरीज़ तक है।'],
        ['क्या AI scribe के और credit मिल सकते हैं?', 'हाँ। Credit dashboard पर दिखते हैं और और credit जोड़े जा सकते हैं।']]
    },
    'clinic-software': {
      title: 'भारत के लिए Clinic Software | ScribeKare', desc: 'Clinic के लिए token, prescription, GST billing और AI scribe। {{from:clinic}} सालाना से, GST अलग।',
      h1: 'व्यस्त OPD के लिए clinic software', offers: 'clinic',
      lead: 'ScribeKare एक doctor वाले clinic के लिए software है, जिसमें दूसरा doctor भी जोड़ा जा सकता है। इसके plan {{from:clinic}} सालाना से शुरू होते हैं, GST अलग।',
      body: `<h2>यह किसके लिए है?</h2><p>यह ऐसे OPD clinic के लिए है जहाँ एक doctor, receptionist और compounder के साथ काम करते हैं। सबका अपना login होता है, इसलिए doctor मरीज़ देखते रहें और front desk registration करता रहे। दूसरा doctor जुड़े तो उन्हें भी जोड़ सकते हैं।</p>
<h2>एक visit कैसे आगे बढ़ती है?</h2><ol><li>Reception मरीज़ का registration करके token देता है, या मरीज़ online appointment लेता है।</li><li>Compounder या doctor vitals दर्ज करते हैं।</li><li>Doctor देखकर prescription लिखते हैं, जिस पर QR से जाँच हो सकती है।</li><li>Clinic GST bill बनाता है और cash, UPI या card लेता है।</li><li>दिन के आखिर में दिनभर की वसूली का हिसाब बंद करते हैं।</li></ol>
<h2>क्या-क्या शामिल है?</h2><ul><li>मरीज़ का registration, token queue और online appointment</li><li>Consultation, vitals और prescription</li><li>Billing, refund और दिन का हिसाब</li><li>WhatsApp reminder और token</li><li>मरीज़ portal, काम का record और staff की हाज़िरी</li></ul>
<h2>क्या आपको lab और pharmacy चाहिए?</h2><p>अगर clinic की अपनी lab या दवा का counter है तो Plus लें। इनके लिए अलग staff चाहिए। <a href="/hi/pharmacy-and-lab-software">Pharmacy और lab software</a> देखें। अगर type करने में doctor का समय जाता है, तो Dictation या Consultation देखें और <a href="/hi/ai-medical-scribe-india">AI scribe</a> के बारे में पढ़ें।</p>
<h2>Clinic के plan और कीमत</h2>{{plans:clinic}}<h2>शुरू करने से पहले क्या तैयार रखें?</h2><p>अपनी consultation fee, आम charges और जिन्हें login चाहिए उनके नाम तैयार रखें। Test या दवा की कीमत सूची पहले से हो तो वह भी रखें, इससे शुरुआत जल्दी होती है।</p>`,
      faq: [['क्या दो doctor clinic plan इस्तेमाल कर सकते हैं?', 'हाँ। एक doctor शामिल है और दूसरा जोड़ा जा सकता है।'], ['क्या Basic में AI scribe है?', 'नहीं। AI scribe Dictation और Consultation plan में आता है।'], ['क्या मरीज़ online appointment ले सकते हैं?', 'हाँ। Online appointment clinic plan का हिस्सा है।'], ['क्या free trial है?', 'हाँ, 7 दिन या पहले 200 मरीज़ तक।']]
    },
    'nursing-home-software': {
      title: 'IPD वाला Nursing Home Software | ScribeKare', desc: '15 bed तक के Nursing Home के लिए OPD, भर्ती, discharge और billing। {{from:nursing_home}} सालाना से, GST अलग।',
      h1: 'OPD और IPD के लिए Nursing Home software', offers: 'nursing_home',
      lead: 'ScribeKare ऐसा Nursing Home software है जो 15 bed तक OPD और IPD को साथ रखता है, जिसमें 3 doctor शामिल हैं और चौथा जोड़ा जा सकता है। इसके plan {{from:nursing_home}} सालाना से शुरू होते हैं, GST अलग।',
      body: `<h2>यह किसके लिए है?</h2><p>यह उस Nursing Home के लिए है जहाँ रोज़ OPD चलती है और मरीज़ भर्ती भी होते हैं। Front desk से ward और discharge तक मरीज़ का वही record चलता है, और staff login की कोई सीमा नहीं है।</p>
<h2>भर्ती का काम कैसे चलता है?</h2><ol><li>OPD से या emergency में मरीज़ को भर्ती करें।</li><li>Ward और bed दें।</li><li>इलाज के दौरान nursing notes और दवा के order दर्ज करें।</li><li>खर्च जुड़ने के साथ चलता हुआ bill देखें।</li><li>Discharge summary बनाएँ, discharge पर invoice बन जाता है।</li></ol>
<h2>क्या-क्या शामिल है?</h2><ul><li>Clinic Plus की सारी सुविधाएँ, lab और pharmacy सहित</li><li>भर्ती, bed, ward और discharge</li><li>सहमति फ़ॉर्म और MLC record</li><li>दूसरे hospital में refer करना</li><li>Staff chat और आँकड़ों का dashboard</li></ul>
<h2>AI scribe कहाँ काम आता है?</h2><p>Dictation और Consultation plan में <a href="/hi/ai-medical-scribe-india">AI scribe</a> जुड़ता है। सभी doctor महीने के साझा credit इस्तेमाल करते हैं, जो dashboard पर दिखते हैं, और अतिरिक्त credit मिल सकते हैं। Draft इस्तेमाल करने से पहले doctor उसे जाँचते हैं।</p>
<h2>Nursing Home के plan और कीमत</h2>{{plans:nursing_home}}<h2>शुरू करने से पहले क्या तैयार रखें?</h2><p>अपने ward और bed के रोज़ के charges, भर्ती करने वाले doctors और हर shift की nurse की सूची बनाएँ। अपना discharge summary का format पास रखें। Pharmacy या lab हो तो batch-expiry के साथ stock और test के rate तैयार रखें। Demo में एक भर्ती को front desk से discharge तक चलाकर देखें, ताकि bill से जुड़ा हर व्यक्ति अपना काम समझ सके। पहले दिन से पहले तय करें कि staff account कौन बनाएगा और कीमतें कौन जाँचेगा।</p>`,
      faq: [['कितने bed तक चलता है?', '15 bed तक।'], ['क्या OPD के लिए अलग software चाहिए?', 'नहीं। OPD और IPD एक ही system में चलते हैं।'], ['कितने doctor इस्तेमाल कर सकते हैं?', 'तीन doctor शामिल हैं और चौथा जोड़ा जा सकता है।'], ['15 से ज़्यादा bed हों तो?', 'Hospital plan देखें, उनमें bed की कोई सीमा नहीं है।']]
    },
    'hospital-management-software': {
      title: 'Hospital Management Software | ScribeKare', desc: 'कई doctor के लिए OPD, IPD, pharmacy, lab और billing, बिना bed सीमा के। {{from:hospital}} सालाना से, GST अलग।',
      h1: 'कई doctor वाली टीम के लिए hospital software', offers: 'hospital',
      lead: 'ScribeKare कई doctor वाले hospital के लिए management software है, जिसमें 6 doctor शामिल हैं, सातवाँ जोड़ा जा सकता है और bed की सीमा नहीं है। इसके plan {{from:hospital}} सालाना से शुरू होते हैं, GST अलग।',
      body: `<h2>यह किसके लिए है?</h2><p>यह उन hospital के लिए है जहाँ reception, doctor, nurse, lab, pharmacy और billing desk एक ही मरीज़ों पर काम करते हैं। एक counter से दूसरे तक पर्ची भेजने के बजाय हर टीम अपना काम एक ही system में दर्ज करती है। शुरुआत में हमारी टीम की मदद शामिल है।</p>
<h2>एक department से दूसरे तक काम कैसे पहुँचता है?</h2><ol><li>Reception registration करके queue सँभालता है।</li><li>Doctor देखकर दवा या test लिखते हैं।</li><li>Lab sample पर नज़र रखती है और result दर्ज करती है।</li><li>Pharmacy stock से दवा का bill बनाती है।</li><li>भर्ती मरीज़ के लिए nurse notes जोड़ती हैं और discharge तक bill बनता रहता है।</li></ol>
<h2>क्या-क्या शामिल है?</h2><ul><li>OPD, IPD, ward, bed और discharge summary</li><li>Pharmacy और lab portal</li><li>Cash, UPI और card के साथ GST billing</li><li>Emergency भर्ती, referral, सहमति और MLC record</li><li>मरीज़ portal, staff chat, हाज़िरी, काम का record और आँकड़े</li></ul>
<h2>Demo में क्या पूछें?</h2><p>अपना कोई असली काम लेकर आएँ, जैसे emergency में भर्ती या lab result बाकी रहते discharge, और उसे कदम-दर-कदम देखें। हमें बताएँ कि कितने doctor, bed और counter हैं। कई शाखाओं वाले group Enterprise के बारे में पूछ सकते हैं, जिसकी कीमत पूछने पर बताई जाती है।</p>
<h2>Hospital के plan और कीमत</h2>{{plans:hospital}}<h2>कागज़ या पुराने software से बदलाव कैसे करें?</h2><p>पहले अपने department, counter और हर एक के ज़िम्मेदार व्यक्ति की सूची बनाएँ। Charge सूची, test सूची, दवा का stock और bed की जानकारी तैयार रखें। कई टीमों के लिए एक काम से शुरू करना आसान होता है, जैसे OPD registration से billing तक, और staff के सहज होने पर बाकी जोड़ना। सिर्फ़ दिन वाले नहीं, हर shift के लोगों को सिखाएँ। तय करें कि छूट कौन देगा, refund कौन दर्ज करेगा और दिन कौन बंद करेगा। Demo में पूछें कि setup में हमारी टीम क्या करेगी और आपको क्या देना होगा।</p>`,
      faq: [['क्या bed की कोई सीमा है?', 'नहीं। Hospital plan में bed की सीमा नहीं है।'], ['कितने doctor शामिल हैं?', 'छह, और सातवाँ जोड़ा जा सकता है।'], ['क्या शुरू करने में मदद मिलती है?', 'हाँ। हमारी टीम की मदद शामिल है।'], ['Hospital group के लिए क्या है?', 'Enterprise की कीमत पूछने पर बताई जाती है।']]
    },
    'ai-medical-scribe-india': {
      title: 'भारत के doctors के लिए AI Medical Scribe', desc: 'हिंदी और अंग्रेज़ी में AI scribe: Dictation या Consultation। {{from}} सालाना से, GST अलग।',
      h1: 'भारतीय doctors के लिए AI medical scribe', offers: 'clinic',
      lead: 'ScribeKare एक AI medical scribe है जो clinic, Nursing Home और hospital में हिंदी या अंग्रेज़ी बातचीत से prescription का draft बनाता है। Software के plan {{from}} सालाना से शुरू होते हैं, GST अलग, और AI scribe Dictation व Consultation plan में आता है।',
      body: `<h2>Dictation और Consultation में क्या फ़र्क है?</h2><p><strong>Dictation:</strong> doctor visit के दौरान या बाद में बीमारी, दवा और test बोलते हैं, हर consultation में 2 मिनट तक। यह उन doctors के लिए है जो पहले फ़ैसला करके साफ़-साफ़ बोलना पसंद करते हैं।</p><p><strong>Consultation:</strong> doctor और मरीज़ बस बात करते हैं, बातचीत record होती है और उसी से prescription का draft बनता है। इससे doctor का ध्यान मरीज़ पर रहता है।</p>
<h2>किस भाषा में बोल सकते हैं?</h2><p>हिंदी और अंग्रेज़ी। जैसे आप अपने कमरे में आम तौर पर बात करते हैं, वैसे ही बोलें।</p>
<h2>आखिरी फ़ैसला किसका होता है?</h2><p>Doctor का। हर draft इस्तेमाल से पहले doctor जाँचकर पक्का करते हैं। जो बोला नहीं गया, वह जोड़ा नहीं जाता। फिर भी आवाज़ गलत सुनी जा सकती है, इसलिए दवा का नाम, dose और अवधि ध्यान से देखें और गलती सुधारें।</p>
<h2>Scribe credit क्या हैं?</h2><p>Credit यानी AI scribe इस्तेमाल करने का आपका कोटा। ये dashboard पर दिखते हैं, इसलिए पता रहता है कि कितने बचे हैं। Nursing Home और hospital plan में सभी doctor महीने के साझा credit इस्तेमाल करते हैं। ज़रूरत हो तो और credit जोड़े जा सकते हैं। Demo में पूछें कि आपके मरीज़ों की संख्या के हिसाब से कोटा कैसा रहेगा।</p>
<h2>अच्छे नतीजे के लिए क्या करें?</h2><ul><li>जहाँ हो सके, शांत जगह में बोलें।</li><li>दवा का नाम और dose साफ़ बोलें।</li><li>हर दवा का समय और अवधि बताएँ।</li><li>मरीज़ को बताएँ कि बातचीत record हो रही है और सहमति लें।</li><li>पक्का करने से पहले draft पढ़ें।</li></ul>
<p><a href="/hi/pricing">कीमत वाले page</a> पर level की तुलना करें, या देखें कि scribe <a href="/hi/clinic-software">clinic</a>, <a href="/hi/nursing-home-software">Nursing Home</a> या <a href="/hi/hospital-management-software">hospital</a> में कैसे काम आता है।</p>`,
      faq: [['क्या AI scribe doctor की जगह लेता है?', 'नहीं। वह draft बनाता है, doctor जाँचकर पक्का करते हैं।'], ['क्या मैं हिंदी में बोल सकता हूँ?', 'हाँ। हिंदी और अंग्रेज़ी दोनों चलती हैं।'], ['क्या Dictation में समय की सीमा है?', 'हाँ, हर consultation में 2 मिनट।'], ['क्या AI scribe हर plan में है?', 'नहीं। यह Dictation और Consultation plan में आता है।']]
    },
    'pharmacy-and-lab-software': {
      title: 'Pharmacy और Lab Software | ScribeKare', desc: 'Batch-expiry stock, Schedule H1 और X register, lab sample और QR report। {{from:clinic}} सालाना से।',
      h1: 'Doctor से जुड़ा pharmacy और lab software', offers: 'all',
      lead: 'ScribeKare clinic, Nursing Home और hospital को मरीज़ के इलाज से जुड़ा pharmacy counter और lab portal देता है। यह Clinic Plus और उससे ऊपर के clinic plan तथा Nursing Home और hospital plan में आता है; software की कीमत {{from}} सालाना से शुरू है, GST अलग।',
      body: `<h2>Pharmacy counter पर क्या होता है?</h2><p>Stock batch और expiry date के हिसाब से रहता है, इसलिए staff देख सकता है कि कौन सा batch बिक रहा है और किसकी expiry पास है। Bill pack के हिसाब से बनता है और वापसी दर्ज होती है। Pharmacy staff का अपना portal होता है।</p>
<h2>Schedule H1 और X दवाओं का हिसाब कैसे रहता है?</h2><p>Software में Schedule H1 और X register रहते हैं। पर्ची जाँचना, सही जानकारी भरना और अपनी pharmacy पर लागू नियम मानना pharmacist की ज़िम्मेदारी रहती है।</p>
<h2>Lab test कैसे आगे बढ़ता है?</h2><ol><li>आपकी test सूची से test चुना जाता है।</li><li>Lab staff sample पर नज़र रखता है।</li><li>Result भरे जाते हैं और High, Low व critical value पर निशान लगता है।</li><li>QR से जाँची जा सकने वाली report जारी होती है।</li></ol>
<p>निशान सिर्फ़ ध्यान दिलाता है, मतलब नहीं बताता। वह काम योग्य professional का है।</p>
<h2>इन्हें एक ही system में क्यों रखें?</h2><p>Front desk, doctor, lab और pharmacy जब एक ही मरीज़ record पर काम करते हैं, तो जानकारी बार-बार type नहीं करनी पड़ती। यह देखना भी आसान होता है कि क्या लिखा गया और किसका bill बना।</p>
<h2>शुरू करने के लिए क्या चाहिए?</h2><p>Test की सूची, reference range और batch-expiry के साथ मौजूदा stock तैयार रखें। Lab और pharmacy के लिए अलग staff की योजना बनाएँ। <a href="/hi/pricing">सभी plan</a> देखें या <a href="/hi/about-contact#contact">demo बुक करें</a>।</p>`,
      faq: [['क्या Clinic Basic में pharmacy और lab है?', 'नहीं। Clinic Plus या ऊपर का clinic plan लें।'], ['क्या lab report जाँची जा सकती है?', 'हाँ। Report पर QR होता है।'], ['क्या pharmacy में वापसी दर्ज होती है?', 'हाँ।'], ['क्या expiry पर नज़र रहती है?', 'हाँ, stock batch और expiry के हिसाब से रहता है।']]
    },
    features: {
      title: 'ScribeKare की सुविधाएँ: OPD, IPD, Billing', desc: 'OPD, IPD, billing, मरीज़ portal, WhatsApp reminder और appointment। {{from}} सालाना से, GST अलग।',
      h1: 'मरीज़ की पूरी visit के लिए सुविधाएँ',
      lead: 'ScribeKare भारत के clinic, Nursing Home और hospital के लिए OPD, IPD, billing, appointment और follow-up का एक system है। इसके plan {{from}} सालाना से शुरू होते हैं, GST अलग, और सुविधाएँ plan पर निर्भर हैं।',
      body: `<h2>OPD कैसे चलती है?</h2><p>Reception registration करके token देता है। Vitals दर्ज होते हैं, doctor को queue दिखती है और QR वाला prescription बनता है। यह हर <a href="/hi/clinic-software">clinic plan</a> की बुनियाद है।</p>
<h2>IPD में क्या आता है?</h2><p>भर्ती, bed, ward, nursing notes, दवा के order, discharge और discharge summary। इलाज के साथ bill जुड़ता रहता है और discharge पर invoice बनता है। IPD <a href="/hi/nursing-home-software">Nursing Home</a> और <a href="/hi/hospital-management-software">hospital</a> plan में आता है।</p>
<h2>Billing कैसे होती है?</h2><p>GST bill बनाएँ, cash, UPI या card लें, refund दर्ज करें और दिन बंद करें। इससे desk की दिनभर की वसूली साफ़ दिखती है।</p>
<h2>Appointment और reminder से क्या मदद मिलती है?</h2><p>मरीज़ online appointment ले सकते हैं। WhatsApp reminder और token से उन्हें आने का समय पता रहता है, जिससे waiting area सँभालना आसान हो सकता है।</p>
<h2>मरीज़ portal क्या है?</h2><p>इसमें मरीज़ का अपना login होता है, staff की screen से अलग। Demo में पूछें कि आपके मरीज़ों को क्या-क्या दिखेगा।</p>
<h2>टीम चलाने में क्या काम आता है?</h2><p>Staff की हाज़िरी और काम का record हर plan में है। Nursing Home और hospital plan में staff chat और आँकड़ों का dashboard भी है।</p>
<h2>और क्या जुड़ा है?</h2><ul><li><a href="/hi/pharmacy-and-lab-software">Pharmacy और lab portal</a></li><li><a href="/hi/ai-medical-scribe-india">हिंदी और अंग्रेज़ी में AI scribe</a></li><li><a href="/hi/pricing">Plan के हिसाब से कीमत</a></li></ul>`,
      faq: [['क्या हर plan में सब सुविधाएँ हैं?', 'नहीं। सुविधाएँ plan के प्रकार और level पर निर्भर हैं।'], ['क्या clinic plan में IPD है?', 'नहीं। IPD Nursing Home और hospital plan में आता है।'], ['क्या WhatsApp reminder हैं?', 'हाँ।'], ['क्या मरीज़ online appointment ले सकते हैं?', 'हाँ।']]
    },
    'about-contact': {
      title: 'ScribeKare के बारे में और संपर्क', desc: 'ScribeKare Technologies Private Limited, support ईमेल और demo फ़ॉर्म। Plan {{from}} सालाना से।',
      h1: 'हमारे बारे में और संपर्क', form: true,
      lead: 'ScribeKare को ScribeKare Technologies Private Limited भारत के clinic, Nursing Home और hospital के लिए बनाती है। इसके plan {{from}} सालाना से शुरू होते हैं, GST अलग।',
      body: `<h2>हम क्या बना रहे हैं?</h2><p>इलाज के एक दिन में काम कई हाथों से गुज़रता है: registration, token, vitals, doctor, bill, फिर दवा या test। हर कदम अलग register या program में हो तो वही जानकारी बार-बार लिखनी पड़ती है और मरीज़ इंतज़ार करता है। ScribeKare इन कदमों को जोड़े रखता है, ताकि अगला व्यक्ति वहीं से आगे बढ़े।</p>
<p>लिखने में मरीज़ का समय जाता है, इसलिए हम AI scribe भी बनाते हैं। वह हिंदी या अंग्रेज़ी में बोली गई बात से draft बनाता है। Doctor उसे जाँचकर पक्का करते हैं।</p>
<h2>हम किनके साथ काम करते हैं?</h2><p><a href="/hi/clinic-software">Clinic</a> को तेज़ queue, prescription और billing चाहिए। <a href="/hi/nursing-home-software">Nursing Home</a> को भर्ती, bed और discharge भी। <a href="/hi/hospital-management-software">Hospital</a> को यही काम ज़्यादा doctor और bed के साथ।</p>
<h2>Demo माँगने के बाद क्या होता है?</h2><p>नीचे का फ़ॉर्म भेजें, हमारी टीम आपके दिए फ़ोन या ईमेल पर संपर्क करेगी। यह बताना मदद करता है कि कितने doctor हैं, महीने में लगभग कितने consultation होते हैं, क्या आप मरीज़ भर्ती करते हैं और staff कौन सी भाषा ज़्यादा बोलता है।</p>
<p>पहले से plan चुनना ज़रूरी नहीं है। “अभी तय नहीं” चुनें, या पहले <a href="/hi/pricing">कीमत वाला page</a> देखें। Free trial 7 दिन या पहले 200 मरीज़ तक है।</p>
<h2>Support से कैसे जुड़ें?</h2><p><a href="mailto:support@scribekare.com">support@scribekare.com</a> पर ईमेल करें। अपने hospital या clinic का नाम और ज़रूरत लिखें। ईमेल में मरीज़ का नाम, report या इलाज की जानकारी न भेजें।</p>`,
      faq: [['क्या demo से पहले plan चुनना ज़रूरी है?', 'नहीं। फ़ॉर्म में “अभी तय नहीं” चुन सकते हैं।'], ['Support ईमेल क्या है?', 'support@scribekare.com']]
    }
  }
};