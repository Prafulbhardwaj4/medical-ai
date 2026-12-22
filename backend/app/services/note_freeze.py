"""Credit/debit notes are frozen as text at the moment they are issued, not at the first export."""
import logging

from app.models.hospital import Hospital
from app.models.invoice import Invoice
from app.models.patient import Patient

log = logging.getLogger(__name__)


def freeze_note_now(db, note):
    """Call right after the note is committed. The PDF bytes are thrown away; only the frozen text is kept."""
    try:
        from app.services.pdf_service import generate_credit_debit_note_pdf
        invoice = db.query(Invoice).filter(Invoice.id == note.invoice_id).first()
        patient = db.query(Patient).filter(Patient.id == note.patient_id).first()
        hospital = db.query(Hospital).filter(Hospital.id == note.hospital_id).first()
        generate_credit_debit_note_pdf(note, invoice, hospital, patient)
    except Exception:
        log.exception("Could not freeze note %s now; it will be frozen at first export", getattr(note, "id", None))