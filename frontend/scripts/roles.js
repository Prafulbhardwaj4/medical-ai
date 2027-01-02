// Features page role switcher. Used by build.js; Hindi comes from i18n/hi.js
const R = [
  [6, 'building', 'Hospital admin', 'Control and visibility across the hospital.', 'guessing who did what, and attendance on paper.',
    ['Give each person their own login, limited to their role', 'Check who did what in the audit trail', 'See staff attendance without a paper register', 'Manage beds, wards, admissions and discharge', 'Watch each admitted patient’s bill as it grows', 'Keep team messages inside staff chat'],
    [['Receptionist', 'Registered a patient'], ['Doctor', 'Confirmed a prescription'], ['Pharmacy', 'Dispensed medicines']]],
  [1, 'users', 'Reception', 'The front desk, without the register.', 'paper registers, token slip pads and the bill book.',
    ['Register a patient and hand over a token in one go', 'Keep the waiting area calm with a token queue', 'Handle online bookings: arrivals, rescheduling, cancellations and refunds', 'Raise GST invoices and take cash, UPI or card', 'Record every waiver and refund', 'Close the day with your cash tallied'],
    [['Token 12', 'Now consulting'], ['Token 13', 'Waiting'], ['Token 14', 'Waiting']]],
  [2, 'clip', 'Doctor', 'Less typing. More time with the patient.', 'handwritten prescriptions and rewriting notes after OPD.',
    ['Start informed: your queue already shows the nurse’s vitals', 'Speak naturally, even in mixed languages, and get a drafted note', 'Stay in charge: nothing is final until you confirm', 'Issue prescriptions anyone can verify by QR code', 'Order lab tests without leaving the consultation', 'Refer an admitted patient to another hospital (Nursing Home and Hospital plans)'],
    [['Complaint', 'Fever, 3 days'], ['BP', '120/80'], ['Prescription', 'Waiting for your confirmation']]],
  [3, 'pulse', 'Nurse', 'Vitals first, so the doctor starts informed.', 'vitals on loose paper and nursing notes in a file.',
    ['Record vitals before the patient walks in to the doctor', 'Send vitals straight to the doctor’s queue', 'Keep nursing notes for admitted patients in one place', 'Track medicine orders for admitted patients', 'Mark attendance in the same system'],
    [['BP', '120/80'], ['Pulse', '82'], ['Status', 'Sent to doctor']]],
  [4, 'pill', 'Pharmacy', 'Stock you can trust, bills that are correct.', 'the stock register, the H1 register book and Excel price lists.',
    ['Know every batch and expiry; expired stock is never sold', 'Bill by the pack, correctly', 'Fill Schedule H1 and X registers as you work', 'Record every return', 'Set up fast: tick what you stock from the medicine master list'],
    [['Batch 1', 'In stock'], ['Batch 2', 'Expired, sale blocked'], ['Register', 'Schedule H1']]],
  [5, 'flask', 'Lab', 'From sample to verified report.', 'untracked samples and reports nobody can verify.',
    ['Build your test catalog with panels and parameters', 'Follow every sample from collection onwards', 'Catch High, Low and critical values as you enter results', 'Share report PDFs that can be verified by QR code', 'Change a report openly: every amendment is tracked', 'Set up fast: tick the tests you offer from the master list'],
    [['Sample', 'Collected'], ['Result', 'High'], ['Report', 'Verified']]],
  [7, 'heart', 'Patient', 'Their own records, whenever they need them.', 'phone calls asking for a copy of a report.',
    ['Find visits, prescriptions, bills and reports in one place', 'Book an appointment slot online, without a phone call'],
    [['Visit', 'Completed'], ['Prescription', 'QR verified'], ['Bill', 'Paid']]]
];

module.exports = icon => `<div class="rx reveal">
<div class="rx-tabs" role="tablist" aria-label="Roles" id="roleTabs">${R.map(([n, ic, name], i) => `<button type="button" role="tab" id="rt-${n}" aria-controls="rp-${n}" aria-selected="${!i}"${i ? ' tabindex="-1"' : ''}>${icon(ic)}<span>${name}</span></button>`).join('')}<i class="rx-ind" aria-hidden="true"></i></div>
${R.map(([n, ic, name, tag, was, points, demo], i) => `<div class="card rx-panel" id="rp-${n}" role="tabpanel" aria-labelledby="rt-${n}"${i ? ' hidden' : ''}>
<div class="rx-main"><h3>${name}${n === 4 || n === 5 ? ' <span class="gtag">Clinic Plus and above</span>' : ''}</h3><p class="rx-tl">${tag}</p><ul>${points.map(x => `<li>${icon('check')}<span>${x}${x.startsWith('Speak naturally') ? ' <span class="gtag">AI scribe plans</span>' : ''}${/beds, wards|admitted patient’s bill|nursing notes|medicine orders/.test(x) ? ' <span class="gtag">Nursing Home and Hospital</span>' : ''}${/staff chat|Order lab/.test(x) ? ' <span class="gtag">Clinic Plus and above</span>' : ''}</span></li>`).join('')}</ul><p class="rx-was"><strong>Replaces:</strong> ${was}</p></div>
<div class="rx-demo"><div class="rx-head">${icon(ic)}<span>Sample data</span></div>${demo.map(([a, b], k) => `<p style="--k:${k}"><span>${a}</span><b>${b}</b></p>`).join('')}</div></div>`).join('\n')}
</div>`;