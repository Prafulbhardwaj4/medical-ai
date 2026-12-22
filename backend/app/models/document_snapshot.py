from sqlalchemy import Column, Integer, String, DateTime, Boolean, ForeignKey, UniqueConstraint, Index
from app.database import Base
from app.utils.field_crypto import EncryptedText
from app.utils.timezone import now_ist_naive


class DocumentSnapshot(Base):
    """A document kept as frozen TEXT (the exact inputs of its PDF as they were when it was issued).
    No PDF is ever stored: Export builds the PDF in memory from this text, any number of times.
    Never hard-deleted: a legitimate change re-freezes the row (version + 1) and the change is audit-logged."""
    __tablename__ = "document_snapshots"
    __table_args__ = (
        UniqueConstraint("doc_type", "ref_key", name="uq_document_snapshot_ref"),
        Index("ix_document_snapshots_patient_day", "patient_id", "issued_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    doc_type = Column(String, nullable=False)   # prescription | test_report | combined_test_report | radiology_report | invoice | credit_debit_note
    ref_key = Column(String, nullable=False)    # e.g. rx:123, inv:45, lab:9:ab12cd34
    number = Column(String, nullable=True)      # token / receipt / note / report number shown to people
    issued_at = Column(DateTime, nullable=False, default=now_ist_naive)
    version = Column(Integer, nullable=False, default=1)
    stale = Column(Boolean, nullable=False, default=False)  # set when the document legitimately changed; the next use re-freezes
    data = Column(EncryptedText, nullable=False)            # JSON: frozen args + issued_at
    created_at = Column(DateTime, nullable=False, default=now_ist_naive)
    updated_at = Column(DateTime, nullable=False, default=now_ist_naive, onupdate=now_ist_naive)