"""Hot-path and safety indexes that are declared outside the model classes. Imported by app.models."""
from sqlalchemy import Index, text

from app.database import Base
from app.models import (admission, audit_log, chat_message, checkin, consultation, invoice,  # noqa: F401
                        notification, patient, portal, test_order, tutorial_progress)


def _index(name, table, *columns, **options):
    Index(name, *(Base.metadata.tables[table].c[c] for c in columns), **options)


_index("ix_admissions_hospital_status", "admissions", "hospital_id", "status")
_index("ix_admission_medication_dispenses_order_id", "admission_medication_dispenses", "order_id")
_index("ix_audit_logs_hospital_created_at", "audit_logs", "hospital_id", "created_at")
_index("ix_chat_messages_staff_id", "chat_messages", "staff_id")
_index("ix_chat_messages_recipient_id", "chat_messages", "recipient_id")
_index("ix_checkins_hospital_visit_date", "checkins", "hospital_id", "visit_date")
_index("ix_consultations_patient_id", "consultations", "patient_id")
_index("ix_consultations_doctor_id", "consultations", "doctor_id")
_index("ix_invoices_hospital_id", "invoices", "hospital_id")
_index("ix_patients_hospital_id", "patients", "hospital_id")
_index("ix_portal_appointments_hospital_status_time", "portal_appointments", "hospital_id", "status", "requested_time")
_index("ix_test_orders_hospital_status", "test_orders", "hospital_id", "status")
_index("ix_notifications_source_key", "notifications", "hospital_id", "source_key", unique=True)
_index("ix_tutorial_progress_subject_role_page", "tutorial_progress",
       "subject_type", "subject_id", "role", "page", unique=True)
# one admitted patient per bed
_index("uq_admission_bed_active", "admissions", "ward_type_id", "bed_number", unique=True,
       postgresql_where=text("status = 'admitted'"), sqlite_where=text("status = 'admitted'"))