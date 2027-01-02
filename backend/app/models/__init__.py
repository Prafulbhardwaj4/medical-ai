from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.consultation import Consultation
from app.models.hospital_medicine import HospitalMedicine
from app.models.test_order import TestOrder
from app.models.medicine_batch import MedicineBatch
from app.models.medicine_order import MedicineOrder
from app.models.invoice import Invoice
from app.models.notification import Notification
from app.models.portal import PatientAccount, PatientProfileLink, InviteStatus, OTPCode, Appointment
from app.models.doctor_slot import DoctorSlot
from app.models.doctor_availability import DoctorAvailabilityTemplate, DoctorUnavailability
from app.models.admission import Admission, AdmissionMedicationOrder, AdmissionMedicationAdministration, AdmissionCharge, AdmissionMedicationReturn
from app.models.chat_message import ChatMessage
from app.models.admission_ward_type import AdmissionWardType
from app.models.admission_room import AdmissionRoom
from app.models.admission_referral import AdmissionReferral
from app.models.opd_charge import OpdCharge
from app.models.admission_deposit import AdmissionDeposit, AdmissionDepositTopupRequest
from app.models.refund import Refund
from app.models.day_end_close import DayEndClose
from app.models.attendance_coverage import AttendanceCoverage
from app.models.credit_debit_note import CreditDebitNote
from app.models.waiver_request import WaiverRequest
from app.models.invoice_sequence import InvoiceSequence
from app.models.admission_consent import AdmissionConsent
from app.models.suggestion import Suggestion
from app.models.suggestion_reply import SuggestionReply
from app.models.patient_merge_request import PatientMergeRequest
from app.models.patient_allergy import PatientAllergy
from app.models.subscription_payment import SubscriptionPayment
from app.models.hospital_usage_snapshot import HospitalUsageSnapshot
from app.models.consent_record import ConsentRecord
from app.models.admission_progress_note import AdmissionProgressNote
from app.models.cross_hospital_referral import CrossHospitalReferral
from app.models.superadmin_alert_seen import SuperAdminAlertSeen
from app.models.import_batch import ImportBatch, ImportBatchItem, ImportPreview
from app.models.master_test import MasterTest, MasterTestParameter
from app.models.master_medicine import MasterMedicine
from app.models.master_import_preview import MasterImportPreview
from app.models.whatsapp_message import WhatsappMessage
from app.models.patient_reset_code import PatientResetCode
from app.models.staff_reset_code import StaffResetCode
from app.models.phone_change_code import PhoneChangeCode
from app.models.superadmin_event import SuperAdminEvent
from app.models.plan import FacilityLimit, Plan, PlanVariant, PlanFeature, PlanRole, TopupPack
from app.models.credits import HospitalWallet, CreditTopup, TopupRequest, CreditLedger
from app.models.document_snapshot import DocumentSnapshot
from app.models.company import CompanySetting, CompanySequence, SubscriptionDocument
from app.models.pharmacy import PharmacyProfile, PharmacyFile, StockReturn, DestructionRecord, PharmacyVisit, PharmacyPlan, PharmacySignup, PharmacyTier, PharmacyTierHistory
from app.models import indexes  # noqa: F401  (hot-path and safety indexes)

from app.utils.immutability import register_retention_guards
register_retention_guards()  # invoices, notes, frozen documents and our own bills are never hard-deleted