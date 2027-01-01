/* Returns: one question first, then only the fields that choice needs. */
(function () {
  if ((getDoctor() || {}).facility_type !== 'pharmacy') return;
  var home = document.getElementById('pharmacy-home-view');
  if (!home) return;
  var hi = false;
  try { hi = localStorage.getItem('ms_ph_lang') === 'hi'; } catch (e) { }
  var T = hi ? { title: 'Returns', ask: 'क्या हुआ?', customer_return: 'ग्राहक बिना इस्तेमाल की दवा लौटा रहा है', dispensing_error: 'हमने गलत दवा दे दी', wholesaler_return: 'Wholesaler को वापस (expired, जल्द expire, खराब)',
    h_customer_return: 'यह दवा quarantine और destruction register में जाएगी। दोबारा बेची नहीं जाएगी।', h_dispensing_error: 'दवा quarantine में जाएगी, कारण दर्ज होगा और महीने की गिनती में जुड़ेगी।', h_wholesaler_return: 'Stock घटेगा। Supplier का credit note नंबर चाहिए।',
    bill: 'Bill चुनें', med: 'दवा चुनें', search: 'दवा खोजें', batch: 'Batch चुनें', nobatch: 'बिना batch वाला stock', qty: 'मात्रा', reason: 'कारण', refund: 'Refund नहीं', cn: 'Supplier credit note नंबर', save: 'Return दर्ज करें', saved: 'दर्ज हो गया', reg: 'Destruction register', errors: 'इस महीने गलत दवा', witness: 'गवाह का नाम', destroy: 'नष्ट किया', print: 'Register print करें', fail: 'नहीं हो सका।',
    reason_required: 'कारण लिखें।', too_many: 'मात्रा ज़्यादा है।', batch_required: 'Batch चुनें।', credit_note_required: 'Credit note नंबर लिखें।', bill_not_found: 'Bill चुनें।' }
    : { title: 'Returns', ask: 'What happened?', customer_return: 'Customer is returning an unused medicine', dispensing_error: 'We gave the wrong medicine', wholesaler_return: 'Return to wholesaler (expired, near expiry, damaged)',
    h_customer_return: 'It goes to quarantine and the destruction register. It is never sold again.', h_dispensing_error: 'It goes to quarantine, the reason is recorded and it counts in the monthly total.', h_wholesaler_return: 'Stock goes down. You need the supplier’s credit note number.',
    bill: 'Choose the bill', med: 'Choose the medicine', search: 'Search medicine', batch: 'Choose batch', nobatch: 'Stock without a batch', qty: 'Quantity', reason: 'Reason', refund: 'No refund', cn: 'Supplier credit note number', save: 'Record return', saved: 'Recorded', reg: 'Destruction register', errors: 'Wrong medicine this month', witness: 'Witness name', destroy: 'Destroyed today', print: 'Print register', fail: 'Could not save.',
    reason_required: 'Enter the reason.', too_many: 'Quantity is too high.', batch_required: 'Choose a batch.', credit_note_required: 'Enter the credit note number.', bill_not_found: 'Choose a bill.' };
  function el(tag, props, kids) { var n = Object.assign(document.createElement(tag), props || {}); (kids || []).forEach(function (k) { n.append(k); }); return n; }
  function field(label, type) { return el('input', { className: 'form-control', type: type || 'text', placeholder: label, ariaLabel: label }); }
  function select(first, rows) { return el('select', { className: 'form-control', ariaLabel: first }, [el('option', { value: '', textContent: first })].concat(rows.map(function (r) { return el('option', { value: r[0], textContent: r[1] }); }))); }
  function button(text, run, cls) { return el('button', { type: 'button', className: 'btn ' + (cls || 'btn-outline'), textContent: text, onclick: run }); }
  var form = el('div', { style: 'display:grid;gap:10px' }), reg = el('div');

  async function choose(type) {
    var medicine = '', invoice = '', qty = field(T.qty, 'number'), reason = field(T.reason), extra, batch, refund;
    qty.min = 1;
    var picks = el('div', { style: 'display:grid;gap:10px' });
    if (type === 'wholesaler_return') {
      var search = field(T.search, 'search'), meds = el('div');
      batch = el('div'); extra = field(T.cn);
      search.onchange = async function () {
        var rows = await api('GET', '/pharmacy/medicines/search?q=' + encodeURIComponent(search.value.trim()));
        var s = select(T.med, rows.map(function (m) { return [m.id, [m.brand_names || m.generic_name, m.strength].filter(Boolean).join(' ')]; }));
        s.onchange = async function () {
          medicine = s.value;
          if (!medicine) return;
          var b = await api('GET', '/pharmacy-returns/batches/' + medicine);
          var pick = select(T.batch, b.map(function (x) { return [x.id, [x.batch_number, x.expiry_date, x.quantity].filter(Boolean).join(' · ')]; }));
          pick.options[0].textContent = b.length ? T.batch : T.nobatch;
          batch.replaceChildren(pick);
        };
        meds.replaceChildren(s);
      };
      picks.append(search, meds, batch, extra);
    } else {
      var sales = await api('GET', '/pharmacy-billing/sales');
      var bill = select(T.bill, sales.map(function (r) { return [r.invoice_id, r.receipt_number + ' · ' + r.patient_name]; })), lines = el('div');
      bill.onchange = async function () {
        invoice = bill.value; medicine = ''; lines.replaceChildren();
        if (!invoice) return;
        var rows = await api('GET', '/pharmacy-returns/bill/' + invoice);
        var s = select(T.med, rows.filter(function (r) { return r.returnable > 0; }).map(function (r) { return [r.medicine_id, r.name + ' (' + r.returnable + ')']; }));
        s.onchange = function () { medicine = s.value; };
        lines.replaceChildren(s);
      };
      refund = select(T.refund, [['cash', 'Refund: CASH'], ['upi', 'Refund: UPI'], ['card', 'Refund: CARD']]);
      picks.append(bill, lines, refund);
    }
    var send = button(T.save, async function () {
      if (!medicine) return toast(T.med, 'error');
      send.disabled = true;
      try {
        await api('POST', '/pharmacy-returns', { return_type: type, reason: reason.value.trim(), medicine_id: Number(medicine), quantity: parseInt(qty.value, 10) || 0,
          invoice_id: Number(invoice) || null, refund_channel: (refund && refund.value) || null,
          batch_id: Number(batch && batch.querySelector('select') && batch.querySelector('select').value) || null,
          supplier_credit_note_no: extra ? extra.value.trim() : '' });
        toast(T.saved, 'success'); form.replaceChildren(); load();
      } catch (e) { toast(T[e.message] || T.fail, 'error'); send.disabled = false; }
    }, 'btn-primary');
    form.replaceChildren(el('strong', { textContent: T[type] }), el('p', { textContent: T['h_' + type] }), picks, qty, reason, send);
  }

  async function load() {
    var data = await api('GET', '/pharmacy-returns/register');
    var table = el('table', { style: 'width:100%;border-collapse:collapse' }, data.rows.map(function (r) {
      var last = el('td');
      if (r.destroyed_on) last.textContent = r.destroyed_on + ' · ' + r.witness;
      else {
        var who = field(T.witness);
        last.append(who, button(T.destroy, async function () {
          var now = istDateStr();
          try { await api('PATCH', '/pharmacy-returns/register/' + r.id, { destroyed_on: now, witness_name: who.value.trim() }); load(); }
          catch (e) { toast(T.witness, 'error'); }
        }));
      }
      return el('tr', {}, [el('td', { textContent: r.quarantined_at.slice(0, 10) }), el('td', { textContent: r.medicine + ' × ' + r.quantity }), el('td', { textContent: r.reason }), last]);
    }));
    reg.replaceChildren(el('p', { textContent: T.errors + ': ' + data.errors_this_month }), el('div', { style: 'overflow-x:auto' }, [table]),
      button(T.print, function () {
        var w = window.open('', '_blank');
        if (!w) return;
        w.document.title = T.reg;
        var copy = table.cloneNode(true);
        copy.querySelectorAll('input,button').forEach(function (n) { n.remove(); });
        copy.border = 1;
        w.document.body.append(el('h2', { textContent: T.reg }), copy);
        w.print();
      }));
  }

  home.append(el('div', { className: 'card', style: 'margin-top:16px;display:grid;gap:10px' }, [
    el('h2', { textContent: T.title, style: 'margin:0' }), el('strong', { textContent: T.ask }),
    button(T.customer_return, function () { choose('customer_return'); }), button(T.dispensing_error, function () { choose('dispensing_error'); }),
    button(T.wholesaler_return, function () { choose('wholesaler_return'); }), form, el('h3', { textContent: T.reg }), reg]));
  load();
})();