# models.py
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import re

from flask_login import UserMixin
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import db, login_manager


def _strip_html_tags(value: str) -> str:
    return re.sub(r"<[^>]+>", " ", value or "").strip()


class User(db.Model, UserMixin):
    __tablename__ = "users"

    ROLE_PATIENT = "patient"
    ROLE_HEALER = "healer"
    ROLE_ADMIN = "admin"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    full_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    role: Mapped[str] = mapped_column(String(16), default=ROLE_PATIENT, nullable=False)

    mobile_number: Mapped[str] = mapped_column(String(20), default="", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reiki_level: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    short_description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    reiki_healing_start_year: Mapped[int | None] = mapped_column(Integer, nullable=True)

    healer_bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    healer_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    rate_15_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    rate_30_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    rate_45_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    rate_60_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    theme: Mapped[str] = mapped_column(String(32), default="midnight", nullable=False)
    high_contrast: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    font_size: Mapped[str] = mapped_column(String(8), default="md", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    blog_posts: Mapped[list["BlogPost"]] = relationship(
        "BlogPost",
        back_populates="author",
        cascade="all, delete-orphan",
        order_by="desc(BlogPost.created_at)",
    )

    def display_name(self) -> str:
        return self.full_name.strip() or self.email

    @property
    def is_patient(self) -> bool:
        return self.role == self.ROLE_PATIENT

    @property
    def is_healer(self) -> bool:
        return self.role == self.ROLE_HEALER

    @property
    def is_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


class Booking(db.Model):
    __tablename__ = "bookings"

    STATUS_CREATED = "created"
    STATUS_PAID = "paid"
    STATUS_PAYMENT_FAILED = "payment_failed"
    STATUS_DONE = "done"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    client_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    provider_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    session_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    amount_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    razorpay_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    razorpay_signature: Mapped[str | None] = mapped_column(String(256), nullable=True)

    status: Mapped[str] = mapped_column(String(32), default=STATUS_CREATED, nullable=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    payout_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    payout_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payout_provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payout_last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    client = relationship("User", foreign_keys=[client_user_id])
    provider = relationship("User", foreign_keys=[provider_user_id])


class BlogPost(db.Model):
    __tablename__ = "blog_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    author_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False, index=True)
    excerpt: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    author: Mapped["User"] = relationship("User", back_populates="blog_posts")

    def plain_text_content(self) -> str:
        return " ".join(_strip_html_tags(self.content).split())

    def display_excerpt(self) -> str:
        text = (self.excerpt or "").strip()
        if text:
            return text
        plain = self.plain_text_content()
        return plain[:157] + "..." if len(plain) > 160 else plain


class AnalyticsEvent(db.Model):
    __tablename__ = "analytics_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    path: Mapped[str] = mapped_column(String(255), default="", nullable=False, index=True)
    method: Mapped[str] = mapped_column(String(10), default="GET", nullable=False)
    user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    user_role: Mapped[str] = mapped_column(String(16), default="", nullable=False, index=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    referrer: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    meta_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    user = relationship("User", foreign_keys=[user_id])