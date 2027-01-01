/* Counter sale card for a standalone pharmacy. Text is set with textContent only. */
(function () {
  if ((getDoctor() || {}).facility_type !== 'pharmacy') return;
  var home = document.getElementById('pharmacy-home-view');
  if (!home) return;
  var hi = false;
  try { hi = localStorage.getItem('ms_ph_lang') === 'hi'; } catch (e) { }
  var T = hi ? { title: 'Counter बिक्री', name: 'Patient का नाम', mobile: 'Mobile नंबर', med: 'दवा खोजें', qty: 'मात्रा', bill: 'Bill बनाएँ', remove: 'हटाएँ', recent: 'हाल के bills', pdf: 'Invoice', saved: 'Bill बन गया', empty: 'कम से कम एक दवा जोड़ें।', fail: 'Bill नहीं बन सका।', pay: 'भुगतान',
    notice: 'मैंने ग्राहक को बताया है: bill और ScribeKare account के लिए नाम और mobile नंबर रखा जाएगा, और login की जानकारी WhatsApp पर भेजी जाएगी।',
    name_required: 'नाम लिखें।', mobile_invalid: '10 अंकों का सही mobile नंबर लिखें।', notice_required: 'पहले ग्राहक को सूचना बताएँ।', out_of_stock: 'Stock कम है।', medicine_not_found: 'दवा या उसका दाम नहीं मिला।', schedule_register_required: 'Schedule H1 या X दवा counter बिक्री में नहीं बेची जा सकती।' }
    : { title: 'Counter sale', name: 'Patient name', mobile: 'Mobile number', med: 'Search medicine', qty: 'Quantity', bill: 'Create bill', remove: 'Remove', recent: 'Recent bills', pdf: 'Invoice', saved: 'Bill created', empty: 'Add at least one medicine.', fail: 'Could not create the bill.', pay: 'Payment',
    notice: 'I have told the customer: their name and mobile number are kept for the bill and a ScribeKare account, and login details are sent on WhatsApp.',
    name_required: 'Enter the name.', mobile_invalid: 'Enter a valid 10-digit mobile number.', notice_required: 'Tell the customer the notice first.', out_of_stock: 'Not enough stock.', medicine_not_found: 'Medicine or its price not found.', schedule_register_required: 'Schedule H1 and X medicines cannot be sold as a counter sale.' };
  function el(tag, props, kids) {
    var n = Object.assign(document.createElement(tag), props || {});
    (kids || []).forEach(function (k) { n.append(k); });
    return n;
  }
  function input(label, type) { return el('input', { className: 'form-control', type: type || 'text', placeholder: label, ariaLabel: label }); }
  var cart = new Map(), timer;
  var name = input(T.name), mobile = input(T.mobile, 'tel'), search = input(T.med, 'search');
  var pay = el('select', { className: 'form-control', ariaLabel: T.pay }, ['cash', 'upi', 'card'].map(function (v) { return el('option', { value: v, textContent: v.toUpperCase() }); }));
  var found = el('div'), lines = el('div'), recent = el('div'), tick = el('input', { type: 'checkbox' });
  var send = el('button', { type: 'button', className: 'btn btn-primary', textContent: T.bill });

  function draw() {
    lines.replaceChildren.apply(lines, Array.from(cart.values()).map(function (c) {
      var qty = input(T.qty, 'number');
      Object.assign(qty, { min: 1, value: c.quantity, oninput: function () { c.quantity = parseInt(qty.value, 10) || 0; } });
      qty.style.maxWidth = '110px';
      return el('div', { style: 'display:flex;gap:8px;align-items:center;margin:6px 0' }, [el('span', { style: 'flex:1', textContent: c.label }), qty,
        el('button', { type: 'button', className: 'btn btn-outline btn-sm', textContent: T.remove, onclick: function () { cart.delete(c.id); draw(); } })]);
    }));
  }
  search.oninput = function () {
    clearTimeout(timer);
    timer = setTimeout(async function () {
      var q = search.value.trim();
      if (q.length < 2) return found.replaceChildren();
      var rows = await api('GET', '/pharmacy/medicines/search?q=' + encodeURIComponent(q));
      if (q !== search.value.trim()) return;
      found.replaceChildren.apply(found, rows.map(function (m) {
        var label = [m.brand_names || m.generic_name, m.strength, m.price == null ? '' : '₹' + m.price].filter(Boolean).join(' · ');
        return el('button', { type: 'button', className: 'btn btn-outline btn-sm', style: 'margin:4px 4px 0 0', textContent: '+ ' + label,
          onclick: function () { if (!cart.has(m.id)) cart.set(m.id, { id: m.id, label: label, quantity: 1 }); search.value = ''; found.replaceChildren(); draw(); } });
      }));
    }, 300);
  };
  async function pdf(id) {
    var w = window.open('', '_blank');
    var res = await fetch(BASE + '/pharmacy-billing/sales/' + id + '/pdf', { headers: { Authorization: 'Bearer ' + getToken() } });
    if (!res.ok) { if (w) w.close(); return toast(T.fail, 'error'); }
    var url = URL.createObjectURL(await res.blob());
    if (w) w.location = url; else location.href = url;
  }
  async function load() {
    var rows = await api('GET', '/pharmacy-billing/sales');
    recent.replaceChildren.apply(recent, rows.slice(0, 10).map(function (r) {
      return el('div', { style: 'display:flex;gap:8px;justify-content:space-between;margin:6px 0' }, [
        el('span', { textContent: r.receipt_number + ' · ' + r.patient_name + ' · ₹' + r.grand_total }),
        el('button', { type: 'button', className: 'btn btn-outline btn-sm', textContent: T.pdf, onclick: function () { pdf(r.invoice_id); } })]);
    }));
  }
  send.onclick = async function () {
    var items = Array.from(cart.values()).map(function (c) { return { medicine_id: c.id, quantity: c.quantity }; });
    if (!items.length || items.some(function (i) { return i.quantity < 1; })) return toast(T.empty, 'error');
    if (!tick.checked) return toast(T.notice_required, 'error');
    if (name.value.trim().length < 2) return toast(T.name_required, 'error');
    send.disabled = true;
    try {
      await api('POST', '/pharmacy-billing/sales', { patient_name: name.value.trim(), mobile: mobile.value, notice_shown: true, payment_method: pay.value, items: items });
      toast(T.saved, 'success');
      cart.clear(); draw(); name.value = ''; mobile.value = ''; tick.checked = false;
      load();
    } catch (e) { toast(T[e.message] || T.fail, 'error'); }
    send.disabled = false;
  };
  home.prepend(el('div', { className: 'card', style: 'margin-bottom:16px;display:grid;gap:10px' }, [
    el('h2', { textContent: T.title, style: 'margin:0' }), name, mobile, search, found, lines, pay,
    el('label', { style: 'display:flex;gap:8px;align-items:flex-start' }, [tick, el('span', { textContent: T.notice })]),
    send, el('h3', { textContent: T.recent }), recent]));
  load();
})();