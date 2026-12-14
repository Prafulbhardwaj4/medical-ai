// tier-catalog.js
// Single source of truth for ScribeKare's tier/feature list.
// Mirrors frontend/pages/home.html's #pricing section exactly — home.html
// renders its pricing cards FROM this file (see the render script at the
// bottom of home.html), and the shared Upgrade Modal (upgrade-gate.js)
// also reads from here. If pricing or the feature list changes, edit
// ONLY this file — never hardcode a second copy anywhere else.

const TIER_CATALOG = [
  {
    key: "foundation",
    label: "Foundation",
    yearlyBenefit: "One month of free services \u2014 Pay for 12, get 13 months",
    yearlyPerks: ["One month of free services \u2014 Pay for 12, get 13 months"],
    scope: "Unlimited staff logins, every role",
    comingSoon: false,
    premium: false,
    features: [
      "OPD: registration, token queue, consultation, prescriptions",
      "Lab orders, pharmacy dispense, billing & GST",
      "Pathology / Lab module",
      "Pharmacy module",
      "Online appointment booking",
      "Patient Portal",
    ],
  },
  {
    key: "growth",
    label: "Growth",
    yearlyBenefit: "Extra 2,000 consultations across the year, plus the Radiology Module (Coming Soon)",
    yearlyPerks: [
      "Extra 2,000 consultations across the year (62,000 AI Scribe consultations in total)",
      "Radiology Module (Coming Soon)",
    ],
    scope: "5,000 consultations/month",
    comingSoon: false,
    premium: false,
    features: [
      "Everything in Foundation",
      "IPD / Admissions & ward management unlocked",
      "AI Medical Scribe for OPD (voice-to-prescription)",
      "Staff chat (staff \u2194 admin)",
    ],
  },
  {
    key: "scale",
    label: "Scale",
    // Not sellable yet: set comingSoon to false when ready.
    yearlyBenefit: "5,000 bonus AI Scribe consultations across the year, on top of the 120,000 you already get",
    scope: "10,000 consultations/month",
    comingSoon: true,
    premium: false,
    features: [
      "Everything in Growth",
      "Higher AI Scribe consultation volume",
      "Pregnancy / Maternity management",
      "OT / Surgery clinical documentation",
      "Referrals to other onboarded hospitals",
      "Radiology / Imaging (X-ray, CT, MRI, ultrasound ordering and reports)",
    ],
  },
  {
    key: "enterprise",
    label: "Enterprise",
    yearlyBenefit: "Custom quotation, priced around your hospital's actual consultation volume",
    scope: "Unlimited consultations",
    comingSoon: true,
    premium: true,
    features: [
      "Everything in Scale",
      "AI Scribe for admitted / IPD patients",
      "Blood Bank / transfusion management",
      "Specialty-specific tools (e.g. orthopaedic)",
      "White-glove onboarding \u2014 we set up every staff account, your full test catalog, and medicine list for you",
    ],
  },
];

// Pilot plans are internal (Super Admin only): never listed in TIER_CATALOG, never shown on the
// website. They rank equal to Growth wherever a tier position is compared.
const INTERNAL_TIER_LABELS = { pilot_1: "Pilot 1", pilot_2: "Pilot 2" };
const INTERNAL_TIER_AS = { pilot_1: "growth", pilot_2: "growth" };

function tierLabel(key) {
  const t = TIER_CATALOG.find((t) => t.key === key);
  if (t) return t.label;
  return INTERNAL_TIER_LABELS[key] || "Unknown plan";
}

function tierIndex(key) {
  return TIER_CATALOG.findIndex((t) => t.key === (INTERNAL_TIER_AS[key] || key));
}