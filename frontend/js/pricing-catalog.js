/* Marketing pricing for the public home page. Separate from tier-catalog.js (labels for old inquiry keys). */
(function () {
  'use strict';

  var PRICE_NOTE = 'All prices are per year. GST is charged as applicable.';
  var PRICE_PLACEHOLDER = 'X'; // shown wherever a price is not decided yet (year1 / year2 = null)

  var SCRIBE_CREDITS = ['Scribe credits visible on the dashboard', 'Extra credits can be added'];

  var CLINIC_BASIC = [
    'Receptionist, doctor and compounder logins',
    'Patient registration and token queue',
    'Online appointments',
    'Vitals recording (by the compounder or the doctor)',
    'Consultation and prescriptions with QR verification',
    'GST billing (cash, UPI, card), refunds and day-end closing',
    'WhatsApp reminders and tokens',
    'Patient portal',
    'Audit trail and staff attendance'
  ];

  var NH_BASIC = [
    'Everything in Clinic Plus',
    'IPD: admissions, beds and wards',
    'Discharge and discharge summary',
    'Nursing notes and medicine orders for admitted patients',
    'Live bill and automatic invoice at discharge',
    'Emergency intake',
    'Referral of patients to other hospitals',
    'Consent forms',
    'Medico-legal case (MLC) records',
    'Staff chat',
    'Analytics dashboard',
    'Unlimited staff logins',
    { t: 'Pre-filled templates for prescriptions, diagnoses and discharge summaries', soon: true },
    { t: 'IPD order sets', soon: true }
  ];

  // Hospitals list is provisional: edit here.
  var H_BASIC = [
    'Everything in Nursing Home Basic',
    'Built for multi-doctor hospitals: 6 doctors included',
    'Setup support from our team',
    { t: 'Maternity management', soon: true },
    { t: 'OT and surgery documentation', soon: true },
    { t: 'Blood bank', soon: true }
  ];

  function norm(list) {
    return list.map(function (i) { return typeof i === 'string' ? { t: i } : i; });
  }
  // One-line summary of what each plan adds (shown on the plan cards). Edit here.
  var TIER_NOTES = {
    clinic_basic: 'Everyday clinic workflow',
    clinic_plus: 'Adds lab and pharmacy',
    clinic_dictation: 'Adds AI dictation',
    clinic_consultation: 'Adds AI consultation recording',
    nursing_home_basic: 'Adds admissions (IPD)',
    nursing_home_dictation: 'Adds AI dictation',
    nursing_home_full_recording: 'Adds AI consultation recording',
    hospital_basic: 'Built for multi-doctor hospitals',
    hospital_dictation: 'Adds AI dictation',
    hospital_full_recording: 'Adds AI consultation recording'
  };

  function tier(type, key, label, y1, y2, includes) {
    return { key: type + '_' + key, label: label, note: TIER_NOTES[type + '_' + key] || '', year1: y1, year2: y2, includes: norm(includes) };
  }

  var hospitalTypes = [
    {
      key: 'clinic', label: 'Clinic', maxDoctors: 2, maxBeds: 0,
      size: '1 doctor included, a 2nd doctor can be added.',
      icon: 'home', facts: ['1 doctor (+1 optional)', 'Receptionist and compounder', 'Outpatient (OPD) clinic'],
      tagline: 'For single-doctor clinics.',
      tiers: [
        tier('clinic', 'basic', 'Basic', 18999, 16999, CLINIC_BASIC),
        tier('clinic', 'plus', 'Plus', 30999, 28999, [
          'Everything in Basic',
          'Lab portal: test catalog, sample tracking, results with High/Low and critical flags, QR-verified reports',
          'Pharmacy portal: stock by batch and expiry, per-pack billing, Schedule H1 and X registers, returns',
          'Needs separate lab and pharmacy staff'
        ]),
        tier('clinic', 'dictation', 'Dictation', 48999, 46999, [
          'Everything in Plus',
          'AI scribe in dictation mode: the doctor dictates diagnosis, medicines and tests (limit 2 minutes per consultation)',
          'The doctor reviews and confirms every line'
        ].concat(SCRIBE_CREDITS)),
        tier('clinic', 'consultation', 'Consultation', 75999, 73999, [
          'Everything in Plus',
          'AI scribe with full consultation recording: the doctor and patient just talk, and the prescription is drafted from the conversation',
          'The doctor reviews and confirms'
        ].concat(SCRIBE_CREDITS))
      ]
    },
    {
      key: 'nursing_home', label: 'Nursing Home', maxDoctors: 4, maxBeds: 15,
      size: '3 doctors included, a 4th can be added. Up to 15 beds.',
      icon: 'bed', facts: ['3 doctors (+1 optional)', 'Up to 15 beds', 'Admissions (IPD) included'],
      tagline: 'For nursing homes with admissions.',
      tiers: [
        tier('nursing_home', 'basic', 'Basic', 64999, 59999, NH_BASIC),
        tier('nursing_home', 'dictation', 'Dictation', 118999, 113999, [
          'Everything in Basic',
          'AI scribe in dictation mode (2 minutes per consultation), shared by all doctors',
          'Monthly credit pool shown on the dashboard',
          'Extra credits available'
        ]),
        tier('nursing_home', 'full_recording', 'Consultation', 169999, 164999, [
          'Everything in Basic',
          'AI scribe with full consultation recording, shared by all doctors',
          'Monthly credit pool shown on the dashboard',
          'Extra credits available'
        ])
      ]
    },
    {
      key: 'hospital', label: 'Hospital', maxDoctors: 7,
      size: '6 doctors included, a 7th can be added. Unlimited beds.',
      icon: 'building', facts: ['6 doctors (+1 optional)', 'Unlimited beds', 'Setup support from our team'],
      tagline: 'For hospitals with 6 or more doctors.',
      tiers: [
        tier('hospital', 'basic', 'Basic', 184999, 174999, H_BASIC),
        tier('hospital', 'dictation', 'Dictation', 292999, 282999, [
          'Everything in Hospital Basic',
          'AI scribe in dictation mode (2 minutes per consultation), shared by all doctors',
          'Monthly credit pool shown on the dashboard',
          'Extra credits available'
        ]),
        tier('hospital', 'full_recording', 'Consultation', 359999, 349999, [
          'Everything in Hospital Basic',
          'AI scribe with full consultation recording, shared by all doctors',
          'Monthly credit pool shown on the dashboard',
          'Extra credits available'
        ])
      ]
    },
    {
      key: 'enterprise', label: 'Enterprise',
      size: 'Hospital groups and large organisations.',
      icon: 'layers', facts: ['Hospital groups', 'Large organisations', 'Plan built around your needs'],
      tagline: 'Pricing is set around your needs.',
      tiers: []
    }
  ];

  function formatINR(n) {
    return '\u20B9' + Number(n).toLocaleString('en-IN');
  }
  function priceText(n) {
    return n == null ? PRICE_PLACEHOLDER : formatINR(n);
  }
  function lowestYear1(type) {
    var v = type.tiers.map(function (t) { return t.year1; }).filter(function (x) { return x != null; });
    return v.length ? Math.min.apply(null, v) : null;
  }

  // Readable label for a plan_inquiries.requested_tier key. Old keys fall back to tierLabel().
  function planInquiryLabel(key) {
    if (key === 'enterprise') {
      // old catalog also has an 'enterprise' key; marketing wording is the same
      return 'Enterprise';
    }
    for (var i = 0; i < hospitalTypes.length; i++) {
      var h = hospitalTypes[i];
      for (var j = 0; j < h.tiers.length; j++) {
        if (h.tiers[j].key === key) return h.label + ': ' + h.tiers[j].label;
      }
    }
    return (typeof window.tierLabel === 'function') ? window.tierLabel(key) : (key || '');
  }

  window.PRICING = {
    PRICE_NOTE: PRICE_NOTE,
    PRICE_PLACEHOLDER: PRICE_PLACEHOLDER,
    hospitalTypes: hospitalTypes,
    formatINR: formatINR,
    priceText: priceText,
    lowestYear1: lowestYear1
  };
  window.planInquiryLabel = planInquiryLabel;
})();