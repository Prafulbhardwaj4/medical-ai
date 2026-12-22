"""Records we must keep (invoices, notes, frozen documents, our own bills): never hard-deleted, edits are logged.

Why: GST records are kept for 72 months (6 years) from the annual return due date, and frozen electronic data is
enough. To cancel a bill, void it with a credit note.
  * Deleting a protected row (one by one or in bulk) raises RetentionError.
  * Changing the money fields of an invoice / note, or re-freezing a document, writes an audit row automatically.
  * Our own subscription bills cannot be edited at all, except being marked void.
Scripts that must wipe data (demo reset, test cleanup) use:  with allow_hard_delete(): ..."""
import contextvars
import json
from contextlib import contextmanager

from sqlalchemy import event, inspect as sa_inspect
from sqlalchemy.orm import Session

_allow = contextvars.ContextVar("allow_hard_delete", default=False)


class RetentionError(RuntimeError):
    pass


@contextmanager
def allow_hard_delete():
    token = _allow.set(True)
    try:
        yield
    finally:
        _allow.reset(token)


def _audit(connection, hospital_id, action, target_type, target_id, label, details):
    from app.models.audit_log import AuditLog
    from app.utils.timezone import now_ist_naive
    connection.execute(AuditLog.__table__.insert().values(
        actor_name="System", actor_role="system", hospital_id=hospital_id, action=action, target_type=target_type,
        target_id=target_id, target_label=label, details=details, created_at=now_ist_naive()))


def _changed(target, cols):
    state = sa_inspect(target)
    out = {}
    for c in cols:
        h = state.attrs[c].history
        if h.has_changes():
            out[c] = {"old": h.deleted[0] if h.deleted else None, "new": h.added[0] if h.added else None}
    return out


def register_retention_guards():
    from app.models.company import SubscriptionDocument
    from app.models.credit_debit_note import CreditDebitNote
    from app.models.document_snapshot import DocumentSnapshot
    from app.models.invoice import Invoice
    from app.models.subscription_payment import SubscriptionPayment

    protected = (Invoice, CreditDebitNote, DocumentSnapshot, SubscriptionDocument, SubscriptionPayment)

    def block_delete(mapper, connection, target):
        if not _allow.get():
            raise RetentionError(f"{type(target).__name__} {getattr(target, 'id', '')} cannot be deleted. Void it with a credit note instead.")

    for model in protected:
        event.listen(model, "before_delete", block_delete)

    @event.listens_for(Session, "do_orm_execute")
    def block_bulk_delete(state):
        if state.is_delete and not _allow.get():
            mapper = state.bind_mapper
            if mapper is not None and mapper.class_ in protected:
                raise RetentionError(f"Rows of {mapper.class_.__name__} cannot be deleted in bulk. Void with a credit note instead.")

    invoice_cols = ("items_json", "grand_total", "subtotal", "gst_total", "receipt_number", "payment_method", "place_of_supply", "patient_id")

    @event.listens_for(Invoice, "before_update")
    def log_invoice_edit(mapper, connection, target):
        diff = _changed(target, invoice_cols)
        if diff:
            slim = {k: v for k, v in diff.items() if k != "items_json"}
            if "items_json" in diff:
                slim["items_json"] = "changed"
            _audit(connection, target.hospital_id, "invoice_edited", "invoice", target.id, target.receipt_number, json.dumps(slim, default=str))

    @event.listens_for(CreditDebitNote, "before_update")
    def log_note_edit(mapper, connection, target):
        diff = _changed(target, ("amount", "reason", "note_type", "note_number", "invoice_id"))
        if diff:
            _audit(connection, target.hospital_id, "credit_debit_note_edited", "credit_debit_note", target.id, target.note_number, json.dumps(diff, default=str))

    @event.listens_for(DocumentSnapshot, "before_update")
    def log_snapshot_refreeze(mapper, connection, target):
        if _changed(target, ("data",)):
            _audit(connection, target.hospital_id, "document_refrozen", "document_snapshot", target.id, target.number,
                   json.dumps({"doc_type": target.doc_type, "ref_key": target.ref_key, "version": target.version}))

    @event.listens_for(SubscriptionDocument, "before_update")
    def lock_subscription_document(mapper, connection, target):
        locked = ("hospital_id", "payment_id", "doc_kind", "number", "financial_year", "issued_on", "taxable_value", "tax_total", "total", "snapshot", "against_id")
        if _changed(target, locked):
            raise RetentionError("A subscription bill cannot be edited. Void it with a credit note and issue a new one.")