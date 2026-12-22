from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from app.database import Base
from app.utils.timezone import now_ist_naive


class UpgradeRequest(Base):
    """A hospital admin's actual request to buy a higher tier — distinct
    from the internal staff-to-admin nudge, which is just a Notification
    and never creates one of these. This is what feeds the super admin's
    Upgrade Requests tab so a real person follows up and closes the sale."""
    __tablename__ = "upgrade_requests"

    id = Column(Integer, primary_key=True, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id"), nullable=False)
    requested_by_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    requested_facility_type = Column(String, nullable=False)  # clinic | nursing_home | hospital | enterprise
    requested_plan_code = Column(String, nullable=True)
    forwarded_by_id = Column(Integer, ForeignKey("doctors.id"), nullable=True)  # main doctor/admin who sent a staff member's inquiry on
    message = Column(Text, nullable=True)
    contact_name = Column(String, nullable=False)
    contact_phone = Column(String, nullable=False)
    contact_email = Column(String, nullable=False)
    status = Column(String, default="new", nullable=False)  # new | contacted | closed
    follow_up_notes = Column(Text, nullable=True)
    owner = Column(String, nullable=True)
    next_follow_up_at = Column(DateTime, nullable=True)
    contacted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now_ist_naive, nullable=False)