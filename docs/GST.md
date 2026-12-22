# GST in ScribeKare

## Our own bills to hospitals (subscription documents)
- Our company is **not GST-registered** (no bank account yet). An unregistered person cannot issue a tax invoice or
  collect GST, so every subscription document is a **Bill of Supply**: company name, address, PAN, no GSTIN, no tax,
  the hospital's name, address and GSTIN (if it has one), plan, term dates, amount, a sequential number per financial
  year, and the line "Supplier is not registered under GST".
- Registration becomes compulsory only when turnover crosses Rs 20 lakh.
- Prices shown to customers are **excluding GST**.
- Created when the super admin creates or renews a hospital (`issue_for_payment`). Stored as frozen text
  (`subscription_documents.snapshot`). The PDF is built in memory on Export and never saved.
- Numbers: `SKB/26-27/0001` (bill of supply), `SKI/26-27/0001` (tax invoice), `SKC/26-27/0001` (credit note).
  Prefix is a company setting (1 to 3 characters). Each series restarts every financial year (April to March).
  16 characters at most, the GST limit.

## Switching GST on
Company settings has a "GST registered" switch with GSTIN, GST rate (default 18%) and SAC code (default 997331).
- Needs a valid 15-character GSTIN whose PAN part matches the company PAN. The company state is read from the GSTIN.
- From then on **new** documents are Tax Invoices: GSTIN, SAC, CGST + SGST (same state) or IGST (other state),
  tax shown, total = amount + tax.
- Earlier Bills of Supply are never changed. Switching off again makes new documents Bills of Supply again.
- Recipient with no state on file is treated as being in our state (the rule for a recipient without an address).
- The switch change is audit-logged.

## Records and cancelling
- Keep records 72 months (6 years) from the annual return due date. Electronic frozen data is enough.
- Invoices, credit/debit notes, frozen documents, subscription bills and subscription payments are **never
  hard-deleted** (`utils/immutability.py`). To cancel: void with a credit note.
- Edits to an invoice or note (money fields), and re-freezing a document, write an audit row automatically.
  A subscription bill cannot be edited at all.
- Wipe scripts (demo reset, test cleanup) must use `with allow_hard_delete():`.
- Patient anonymisation does not rewrite frozen snapshots yet. Ask the CA whether the 6-year retention rule
  overrides erasure for billing documents.
- E-invoicing (IRN) applies only above Rs 5 crore turnover. Not built. The old `irn_*` invoice columns are unused.

## Hospital patient invoices (`utils/gst.py`)
- A hospital with no GSTIN charges no GST. Rates are blank = 0 until the hospital sets them.
- Healthcare services are exempt.
- Non-ICU room rent above Rs 5,000 per day: GST at the hospital's room rate (5%), on the whole room charge, with **no
  input tax credit** (the line carries `no_itc: true`). ICU/CCU/NICU rooms are exempt.
- Medicines sold to outpatients use each medicine's own rate. Medicines given to an admitted patient are part of
  the exempt care (`apply_gst(..., is_ipd=True)`).
- Rates, HSN/SAC codes and amounts are frozen into each invoice line when it is issued, and the whole invoice is frozen as
  text, so later changes never alter an old invoice.