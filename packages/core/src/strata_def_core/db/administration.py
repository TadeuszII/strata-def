import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from strata_def_core.db.base import JSON_TYPE, Base, allowed_values
from strata_def_core.ids import new_uuid7


##### Report of a user that a verdict was wrong, waiting for or after a review by an admin.
class Feedback(Base):
    ## Table name.
    __tablename__ = "feedback"
    ## Rules between columns and allowed values.
    __table_args__ = (
        CheckConstraint("char_length(comment) <= 1000", name="comment_length"),
        CheckConstraint(
            "(review_status = 'new') = (reviewed_at IS NULL)", name="review_status_matches_time"
        ),
        allowed_values("reported_label", ("phishing", "legit")),
        allowed_values("review_status", ("new", "accepted", "rejected")),
    )

    ## Id of the report, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Scan the report is about; the report is deleted with it.
    scan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"))
    ## What the user says the page is: "phishing" or "legit".
    reported_label: Mapped[str]
    ## Comment of the user, at most 1000 characters; None when not given.
    comment: Mapped[str | None]
    ## State of the review: "new", "accepted" or "rejected".
    review_status: Mapped[str]
    ## Admin who reviewed the report; None before the review.
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id"))
    ## Moment of the review; None exactly with review_status "new".
    reviewed_at: Mapped[datetime | None]
    ## Moment the report was sent.
    created_at: Mapped[datetime]


##### Account of the admin panel.
class Admin(Base):
    ## Table name.
    __tablename__ = "admins"

    ## Id of the account, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Login name, unique.
    login: Mapped[str] = mapped_column(unique=True)
    ## Hash of the password; the password itself is never stored.
    password_hash: Mapped[str]
    ## Whether the account may log in.
    active: Mapped[bool]
    ## Moment the account was created.
    created_at: Mapped[datetime]
    ## Moment of the last login; None before the first one.
    last_login_at: Mapped[datetime | None]


##### Record of one change made by an admin.
class AdminAuditLog(Base):
    ## Table name.
    __tablename__ = "admin_audit_log"

    ## Id of the record, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Admin who made the change.
    admin_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admins.id"))
    ## What was done.
    action: Mapped[str]
    ## What it was done to.
    target: Mapped[str]
    ## Value before the change as JSON; None when there was none.
    old_value: Mapped[Any | None] = mapped_column(JSON_TYPE, nullable=True)
    ## Value after the change as JSON; None when there is none.
    new_value: Mapped[Any | None] = mapped_column(JSON_TYPE, nullable=True)
    ## Moment of the change.
    created_at: Mapped[datetime]
