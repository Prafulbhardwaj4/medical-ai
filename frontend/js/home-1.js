
    document.documentElement.className += ' js';
    /* ==========================================================
       EDIT HERE — "What's coming next" roadmap.
       status: "Planned" or "In progress". No dates. Not a promise.
       icon: any id from the SVG sprite below (i-xxx → "xxx").
       ========================================================== */
    var ROADMAP = [
      { id: "plans", title: "Hospital group view", desc: "One view across all branches of a hospital group, on the same system. Enterprise is priced on demand.", status: "In progress", icon: "layers" },
      { id: "radiology", title: "Radiology department", desc: "Imaging orders, reports and results inside the same patient record.", status: "In progress", icon: "scan" },
      { id: "pay", title: "Patient portal payments", desc: "Patients pay from the portal, so there is no queue at the payment counter.", status: "Planned", icon: "rupee" },
      { id: "voice", title: "Voice assistant appointments", desc: "Patients book and change appointments by talking, in their own language.", status: "Planned", icon: "wave" },
      { id: "abha", title: "ABHA-ready health records", desc: "Records prepared to work with national health ID standards.", status: "Planned", icon: "id" },
      { id: "govt", title: "Support for government hospitals", desc: "Workflows for the way government hospitals run.", status: "Planned", icon: "landmark" },
      { id: "mobile", title: "Mobile app", desc: "ScribeKare on the phones of staff and patients.", status: "Planned", icon: "phone" },
      { id: "kiosk", title: "Self-service check-ins", desc: "Patients check themselves in at the front desk.", status: "Planned", icon: "kiosk" }
    ];
    /* Optional contact details. Leave empty to hide. Example: { email: "hello@yourdomain.in", phone: "+91 98XXXXXXXX" } */
    var CONTACT = { email: "", phone: "" };
  