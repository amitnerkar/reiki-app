
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any


import bleach
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template_string, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .models import AnalyticsEvent, BlogPost, Booking, User
from .payments import RazorpayConfig, create_order, verify_signature
from .security import csrf_token, require_csrf
from .tasks_queue import enqueue_http_task


import smtplib
import ssl
from email.message import EmailMessage

bp = Blueprint("web", __name__)

ALLOWED_HTML_TAGS = [
    "p", "br", "hr",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "strong", "b", "em", "i", "u", "s",
    "blockquote", "pre", "code",
    "ul", "ol", "li",
    "a", "img",
    "table", "thead", "tbody", "tr", "th", "td",
]
ALLOWED_HTML_ATTRIBUTES = {
    "a": ["href", "title", "target", "rel"],
    "img": ["src", "alt", "title", "width", "height"],
    "th": ["colspan", "rowspan"],
    "td": ["colspan", "rowspan"],
}
ALLOWED_HTML_PROTOCOLS = ["http", "https", "mailto"]


BASE_TMPL = """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8"/>
    <meta name="viewport" content="width=device-width, initial-scale=1"/>
    <title>{{ title or "Reiki Marketplace" }}</title>

    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">

    <style>
      :root{
        --bg0: #f6fbfb;
        --bg1: #f4f7ff;
        --ink: #0f172a;
        --muted: rgba(15,23,42,.65);
        --card: rgba(255,255,255,.78);
        --stroke: rgba(15,23,42,.08);
        --shadow: 0 16px 40px rgba(15,23,42,.10);
        --brand: #3b82f6;
        --brand2: #14b8a6;
        --brand3: #a78bfa;
      }

      html, body { height: 100%; }
      body {
        color: var(--ink);
        background:
          radial-gradient(1100px 600px at 12% 8%, rgba(20,184,166,.18), transparent 55%),
          radial-gradient(900px 520px at 88% 12%, rgba(167,139,250,.18), transparent 55%),
          radial-gradient(900px 520px at 45% 92%, rgba(59,130,246,.12), transparent 60%),
          linear-gradient(180deg, var(--bg0), var(--bg1));
      }

      .navbar {
        backdrop-filter: blur(10px);
        background: rgba(255,255,255,.75) !important;
        border-bottom: 1px solid var(--stroke) !important;
      }

      .brand { font-weight: 900; letter-spacing: .2px; }
      .muted { color: var(--muted); }

      .card {
        border: 1px solid var(--stroke);
        border-radius: 18px;
        background: var(--card);
        box-shadow: var(--shadow);
      }

      .nav-pill { border-radius: 999px; }

      .badge-soft {
        background: rgba(59,130,246,.14);
        color: rgb(30,64,175);
      }

      .badge-soft-green {
        background: rgba(20,184,166,.16);
        color: rgb(15,118,110);
      }

      .btn-rounded { border-radius: 14px; }

      .btn-primary {
        background: linear-gradient(135deg, rgba(59,130,246,1), rgba(20,184,166,1));
        border: 0;
      }

      .btn-primary:hover { filter: brightness(.98); }
      .btn-outline-dark, .btn-outline-danger { border-radius: 14px; }
      .form-control, .form-select, .form-check-input { border-radius: 14px; }
      .table { border-radius: 18px; overflow: hidden; }

      footer { color: rgba(15,23,42,.55); }
      a { text-decoration: none; }
      a:hover { text-decoration: underline; }
    </style>
  </head>

  <body>
    <nav class="navbar navbar-expand-lg">
      <div class="container py-2">
        <a class="navbar-brand brand" href="{{ url_for('web.home') }}">🪷 Reiki Marketplace</a>

        <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#navMain">
          <span class="navbar-toggler-icon"></span>
        </button>

        <div class="collapse navbar-collapse" id="navMain">
          <ul class="navbar-nav me-auto ms-2">
            <li class="nav-item"><a class="nav-link" href="{{ url_for('web.about') }}">About Reiki</a></li>
            <li class="nav-item"><a class="nav-link" href="{{ url_for('web.faqs') }}">FAQs</a></li>
            <li class="nav-item"><a class="nav-link" href="{{ url_for('web.blogs') }}">Blogs</a></li>
          </ul>

          <div class="ms-auto d-flex gap-2 align-items-center">
            {% if current_user.is_authenticated %}
              <span class="badge badge-soft nav-pill px-3 py-2">{{ current_user.display_name() }}</span>
              <span class="badge {% if current_user.role == 'healer' %}badge-soft-green{% else %}badge-soft{% endif %} nav-pill px-3 py-2">
                {{ current_user.role|upper }}
              </span>

              {% if current_user.role == 'patient' %}
                <a class="btn btn-primary btn-sm btn-rounded" href="{{ url_for('web.healers') }}">Find healers</a>
              {% endif %}

              {% if current_user.role == 'healer' %}
                <a class="btn btn-primary btn-sm btn-rounded" href="{{ url_for('web.healer_pricing') }}">Pricing</a>
              {% endif %}

              {% if current_user.role == 'admin' %}
                <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.new_blog') }}">Write blog</a>
                <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.analytics') }}">Analytics</a>
              {% endif %}

              <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.profile') }}">Profile</a>
              <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.bookings') }}">My bookings</a>

              <form method="post" action="{{ url_for('web.logout') }}" class="m-0">
                <input type="hidden" name="csrf_token" value="{{ csrf }}">
                <button class="btn btn-outline-danger btn-sm btn-rounded" type="submit">Logout</button>
              </form>
            {% else %}
              <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.login') }}">Login</a>
              <a class="btn btn-primary btn-sm btn-rounded" href="{{ url_for('web.register') }}">Register</a>
            {% endif %}
          </div>
        </div>
      </div>
    </nav>

    <main class="container my-4">
      {% with messages = get_flashed_messages(with_categories=true) %}
        {% if messages %}
          <div class="mb-3">
            {% for cat, msg in messages %}
              <div class="alert alert-{{ cat if cat else 'info' }} mb-2" role="alert">{{ msg }}</div>
            {% endfor %}
          </div>
        {% endif %}
      {% endwith %}

      {{ body|safe }}
    </main>

    <footer class="container pb-4">
      <div class="small text-center muted">© {{ year }} Reiki Marketplace</div>
    </footer>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js"></script>
  </body>
</html>
"""

def render_page(*, title: str, body: str, **ctx: Any):
    year = datetime.utcnow().year
    return render_template_string(BASE_TMPL, title=title, body=body, csrf=csrf_token(), year=year, **ctx)






def _require_role(role: str) -> None:
    if not current_user.is_authenticated:
        abort(401)
    if getattr(current_user, "role", "") != role:
        abort(403)


def _require_any_role(*roles: str) -> None:
    if not current_user.is_authenticated:
        abort(401)
    if getattr(current_user, "role", "") not in set(roles):
        abort(403)



def _session_label(minutes: int) -> str:
    return "1 hour" if minutes == 60 else f"{minutes} minutes"


def _healer_rate_map(healer: User) -> dict[int, Decimal]:
    rates: dict[int, Decimal] = {}
    if healer.rate_15_min is not None:
        rates[15] = Decimal(healer.rate_15_min)
    if healer.rate_30_min is not None:
        rates[30] = Decimal(healer.rate_30_min)
    if healer.rate_45_min is not None:
        rates[45] = Decimal(healer.rate_45_min)
    if healer.rate_60_min is not None:
        rates[60] = Decimal(healer.rate_60_min)
    return rates


def _get_rate_for_minutes(healer: User, minutes: int) -> Decimal | None:
    return _healer_rate_map(healer).get(minutes)


def _slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value.lower()).strip()
    value = re.sub(r"[-\s]+", "-", value)
    return value[:220].strip("-") or "blog-post"


def _unique_blog_slug(title: str, post_id: int | None = None) -> str:
    base = _slugify(title)
    slug = base
    counter = 2

    while True:
        stmt = db.select(BlogPost).where(BlogPost.slug == slug)
        existing = db.session.execute(stmt).scalar_one_or_none()
        if not existing or (post_id is not None and existing.id == post_id):
            return slug
        slug = f"{base[:210]}-{counter}"
        counter += 1


def _sanitize_blog_html(value: str) -> str:
    cleaned = bleach.clean(
        value or "",
        tags=ALLOWED_HTML_TAGS,
        attributes=ALLOWED_HTML_ATTRIBUTES,
        protocols=ALLOWED_HTML_PROTOCOLS,
        strip=True,
    )
    cleaned = re.sub(r'<a(?![^>]*\brel=)', '<a rel="nofollow noopener noreferrer"', cleaned)
    cleaned = re.sub(r'<a(?![^>]*\btarget=)', '<a target="_blank"', cleaned)
    return cleaned.strip()



def _html_to_plain_text(value: str) -> str:
    plain = bleach.clean(value or "", tags=[], strip=True)
    return " ".join(plain.split())


def _client_ip() -> str:
    forwarded_for = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    if forwarded_for:
        return forwarded_for
    return request.remote_addr or ""


def _format_datetime(value: datetime | None) -> str:
    if not value:
        return "Not scheduled"
    return value.strftime("%d %b %Y, %I:%M %p")


def _parse_booking_datetime(date_raw: str, time_raw: str) -> datetime:
    return datetime.strptime(f"{date_raw} {time_raw}", "%Y-%m-%d %H:%M")


def _smtp_config() -> dict[str, Any]:
    return {
        "host": os.getenv("SMTP_HOST", "").strip(),
        "port": int(os.getenv("SMTP_PORT", "587")),
        "username": os.getenv("SMTP_USERNAME", "").strip(),
        "password": os.getenv("SMTP_PASSWORD", "").strip(),
        "sender": os.getenv("MAIL_FROM", "").strip() or os.getenv("SMTP_USERNAME", "").strip(),
        "use_tls": os.getenv("SMTP_USE_TLS", "true").strip().lower() in {"1", "true", "yes"},
    }


def _can_send_email() -> bool:
    cfg = _smtp_config()
    return bool(cfg["host"] and cfg["port"] and cfg["sender"])


def _send_email(*, to_email: str, subject: str, body: str) -> None:
    cfg = _smtp_config()
    if not _can_send_email():
        raise RuntimeError("SMTP is not configured")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["sender"]
    msg["To"] = to_email
    msg.set_content(body)

    if cfg["use_tls"]:
        with smtplib.SMTP(cfg["host"], cfg["port"]) as server:
            server.starttls(context=ssl.create_default_context())
            if cfg["username"] and cfg["password"]:
                server.login(cfg["username"], cfg["password"])
            server.send_message(msg)
    else:
        with smtplib.SMTP_SSL(cfg["host"], cfg["port"], context=ssl.create_default_context()) as server:
            if cfg["username"] and cfg["password"]:
                server.login(cfg["username"], cfg["password"])
            server.send_message(msg)


def _booking_email_body(*, booking: Booking, patient: User, healer: User) -> str:
    return (
        f"Booking Confirmation\n\n"
        f"Booking ID: #{booking.id}\n"
        f"Patient: {patient.display_name()}\n"
        f"Healer: {healer.display_name()}\n"
        f"Session: {_session_label(booking.session_minutes)}\n"
        f"Scheduled for: {_format_datetime(booking.scheduled_for)}\n"
        f"Amount: INR {Decimal(booking.amount_inr):.2f}\n"
        f"Status: {booking.status}\n"
    )


def _send_booking_notifications(*, booking: Booking, patient: User, healer: User) -> None:
    subject = f"Booking #{booking.id} confirmed"
    body = _booking_email_body(booking=booking, patient=patient, healer=healer)
    _send_email(to_email=patient.email, subject=subject, body=body)
    _send_email(to_email=healer.email, subject=subject, body=body)

def _can_healer_mark_booking_done(booking: Booking) -> bool:
    return (
        booking.provider_user_id == current_user.id
        and booking.status == Booking.STATUS_PAID
        and booking.scheduled_for is not None
        and booking.scheduled_for <= datetime.utcnow()
    )




def _track_event(event_name: str, **meta: Any) -> None:
    try:
        event = AnalyticsEvent(
            event_name=event_name[:64],
            path=(request.path or "")[:255],
            method=(request.method or "GET")[:10],
            user_id=current_user.id if getattr(current_user, "is_authenticated", False) else None,
            user_role=(getattr(current_user, "role", "") or "")[:16] if getattr(current_user, "is_authenticated", False) else "",
            ip_address=_client_ip()[:64],
            user_agent=(request.user_agent.string or "")[:255],
            referrer=(request.referrer or "")[:255],
            meta_json=json.dumps(meta, default=str)[:4000],
        )
        db.session.add(event)
        db.session.commit()
    except Exception:
        db.session.rollback()


def _analytics_summary(days: int = 7) -> dict[str, Any]:
    since = datetime.utcnow() - timedelta(days=days)

    total_page_views = db.session.execute(
        db.select(func.count(AnalyticsEvent.id)).where(
            AnalyticsEvent.event_name == "page_view",
            AnalyticsEvent.created_at >= since,
        )
    ).scalar_one()

    total_registrations = db.session.execute(
        db.select(func.count(AnalyticsEvent.id)).where(
            AnalyticsEvent.event_name == "register_success",
            AnalyticsEvent.created_at >= since,
        )
    ).scalar_one()

    total_logins = db.session.execute(
        db.select(func.count(AnalyticsEvent.id)).where(
            AnalyticsEvent.event_name == "login_success",
            AnalyticsEvent.created_at >= since,
        )
    ).scalar_one()

    total_bookings = db.session.execute(
        db.select(func.count(AnalyticsEvent.id)).where(
            AnalyticsEvent.event_name == "booking_created",
            AnalyticsEvent.created_at >= since,
        )
    ).scalar_one()

    top_pages = db.session.execute(
        db.select(
            AnalyticsEvent.path,
            func.count(AnalyticsEvent.id).label("hits"),
        )
        .where(
            AnalyticsEvent.event_name == "page_view",
            AnalyticsEvent.created_at >= since,
        )
        .group_by(AnalyticsEvent.path)
        .order_by(func.count(AnalyticsEvent.id).desc(), AnalyticsEvent.path.asc())
        .limit(10)
    ).all()

    top_events = db.session.execute(
        db.select(
            AnalyticsEvent.event_name,
            func.count(AnalyticsEvent.id).label("hits"),
        )
        .where(AnalyticsEvent.created_at >= since)
        .group_by(AnalyticsEvent.event_name)
        .order_by(func.count(AnalyticsEvent.id).desc(), AnalyticsEvent.event_name.asc())
        .limit(10)
    ).all()

    return {
        "days": days,
        "total_page_views": total_page_views or 0,
        "total_registrations": total_registrations or 0,
        "total_logins": total_logins or 0,
        "total_bookings": total_bookings or 0,
        "top_pages": top_pages,
        "top_events": top_events,
    }


ANALYTICS_TMPL = """
<div class="d-flex align-items-end justify-content-between mb-3">
  <div>
    <h2 class="mb-1 section-title">Analytics</h2>
    <div class="muted">Internal app events for the last {{ summary.days }} days.</div>
  </div>
  <form method="get" class="d-flex gap-2">
    <select class="form-select" name="days">
      <option value="7" {% if summary.days == 7 %}selected{% endif %}>7 days</option>
      <option value="30" {% if summary.days == 30 %}selected{% endif %}>30 days</option>
      <option value="90" {% if summary.days == 90 %}selected{% endif %}>90 days</option>
    </select>
    <button class="btn btn-outline-dark btn-rounded" type="submit">Apply</button>
  </form>
</div>

<div class="row g-3 mb-4">
  <div class="col-md-6 col-lg-3">
    <div class="card p-3">
      <div class="muted small">Page views</div>
      <div class="fs-3 fw-bold">{{ summary.total_page_views }}</div>
    </div>
  </div>
  <div class="col-md-6 col-lg-3">
    <div class="card p-3">
      <div class="muted small">Registrations</div>
      <div class="fs-3 fw-bold">{{ summary.total_registrations }}</div>
    </div>
  </div>
  <div class="col-md-6 col-lg-3">
    <div class="card p-3">
      <div class="muted small">Logins</div>
      <div class="fs-3 fw-bold">{{ summary.total_logins }}</div>
    </div>
  </div>
  <div class="col-md-6 col-lg-3">
    <div class="card p-3">
      <div class="muted small">Bookings created</div>
      <div class="fs-3 fw-bold">{{ summary.total_bookings }}</div>
    </div>
  </div>
</div>

<div class="row g-3">
  <div class="col-lg-6">
    <div class="card p-4 h-100">
      <h3 class="h5 section-title mb-3">Top pages</h3>
      <div class="table-responsive">
        <table class="table align-middle mb-0">
          <thead>
            <tr>
              <th>Path</th>
              <th class="text-end">Views</th>
            </tr>
          </thead>
          <tbody>
            {% for row in summary.top_pages %}
              <tr>
                <td>{{ row.path or '/' }}</td>
                <td class="text-end">{{ row.hits }}</td>
              </tr>
            {% else %}
              <tr>
                <td colspan="2" class="muted">No data yet.</td>
              </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
  </div>

  <div class="col-lg-6">
    <div class="card p-4 h-100">
      <h3 class="h5 section-title mb-3">Top events</h3>
      <div class="table-responsive">
        <table class="table align-middle mb-0">
          <thead>
            <tr>
              <th>Event</th>
              <th class="text-end">Count</th>
            </tr>
          </thead>
          <tbody>
            {% for row in summary.top_events %}
              <tr>
                <td>{{ row.event_name }}</td>
                <td class="text-end">{{ row.hits }}</td>
              </tr>
            {% else %}
              <tr>
                <td colspan="2" class="muted">No data yet.</td>
              </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>
"""


def _can_view_analytics() -> bool:
    return current_user.is_authenticated and current_user.role == "admin"



@bp.before_app_request
def _csrf_guard():
    require_csrf()


@bp.before_app_request
def _analytics_page_view_tracker():
    if request.endpoint == "static":
        return
    if request.path.startswith("/static/"):
        return
    if request.method != "GET":
        return
    if request.endpoint == "web.analytics":
        return
    if getattr(g, "_page_view_tracked", False):
        return

    g._page_view_tracked = True
    _track_event("page_view")


@bp.get("/analytics")
@login_required
def analytics():
    if not _can_view_analytics():
        abort(403)

    days_raw = (request.args.get("days") or "7").strip()
    days = 7
    if days_raw in {"7", "30", "90"}:
        days = int(days_raw)

    summary = _analytics_summary(days=days)
    return render_page(
        title="Analytics",
        body=render_template_string(ANALYTICS_TMPL, summary=summary),
    )


@bp.get("/")
def home():
    if current_user.is_authenticated:
        role_to_endpoint = {
            "patient": "web.healers",
            "healer": "web.bookings",
            "admin": "web.analytics",
        }
        endpoint = role_to_endpoint.get(current_user.role, "web.login")
        return redirect(url_for(endpoint))

    body = """
    <div class="hero-photo mb-4">
      <img src="{{ url_for('static', filename='img/hero.jpg') }}" alt="Reiki healing - calm and soothing"/>

      <div class="hero-content">
        <div class="hero-kicker mb-3">
          <span class="icon-dot"></span>
          <span class="small">Relax • Reset • Restore</span>
        </div>

        <div class="row">
          <div class="col-lg-7">
            <h1 class="hero-title mb-2">Reiki Healing, made simple</h1>
            <p class="hero-lead mb-4">
              Discover verified healers, book sessions, and build a calm wellness routine — at your pace.
            </p>

            <div class="d-flex flex-wrap gap-2">
              <a class="btn btn-primary btn-rounded" href="{{ url_for('web.register') }}">Create account</a>
              <a class="btn btn-outline-light btn-rounded" href="{{ url_for('web.login') }}"
                 style="border-radius:14px;border-color:rgba(255,255,255,.45);color:rgba(255,255,255,.92);">
                Login
              </a>
              <a class="btn btn-outline-light btn-rounded" href="{{ url_for('web.about') }}"
                 style="border-radius:14px;border-color:rgba(255,255,255,.45);color:rgba(255,255,255,.92);">
                Learn Reiki
              </a>
              <a class="btn btn-outline-light btn-rounded" href="{{ url_for('web.blogs') }}"
                 style="border-radius:14px;border-color:rgba(255,255,255,.45);color:rgba(255,255,255,.92);">
                Read Blogs
              </a>
            </div>

            <div class="mt-3 small" style="color:rgba(255,255,255,.75);">
              Gentle wellness support — not a replacement for medical care.
            </div>
          </div>

          <div class="col-lg-5 mt-4 mt-lg-0">
            <div class="feature-card">
              <div class="fw-semibold mb-1">How it works</div>
              <ol class="mb-0 muted">
                <li>Register as <b>Patient</b> or <b>Healer</b></li>
                <li>Patients: browse healers → create booking</li>
                <li>Healers: manage bookings and set pricing</li>
              </ol>
            </div>

            <div class="feature-card mt-3">
              <div class="fw-semibold mb-1">Wellness articles</div>
              <div class="muted small">
                Read Reiki tips, session guidance, energy wellness ideas, and healer-written blog posts.
              </div>
              <div class="mt-2">
                <a class="btn btn-primary btn-sm btn-rounded" href="{{ url_for('web.blogs') }}">Browse blogs</a>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
    """
    return render_page(title="Welcome", body=render_template_string(body))


@bp.get("/about")
def about():
    body = """
    <div class="card p-4 mb-4">
      <h1 class="section-title mb-2">About Reiki</h1>
      <p class="muted mb-4">
        Reiki is a Japanese energy-healing practice popularized in the early 20th century by Mikao Usui.
        Many people use it as a gentle wellness practice for relaxation and stress support.
      </p>

      <div class="row g-3">
        <div class="col-lg-7">
          <div class="glass p-4 h-100">
            <h2 class="h5 section-title mb-2">A short history</h2>
            <ul class="muted mb-0">
              <li><b>Early 1900s:</b> Mikao Usui develops and teaches Reiki in Japan.</li>
              <li><b>Lineages:</b> Students carry the practice forward through teaching lineages.</li>
              <li><b>Global spread:</b> Reiki becomes widely practiced internationally.</li>
            </ul>
            <div class="mt-3 small muted">
              Note: Reiki is a wellness practice and not a substitute for medical treatment.
            </div>
          </div>
        </div>

        <div class="col-lg-5">
          <div class="glass p-4 h-100">
            <h2 class="h5 section-title mb-2">What a session feels like</h2>
            <p class="muted mb-0">
              Sessions are typically calm. The practitioner may use gentle hand positions
              (hands-on or hands-near). Many clients report feeling deeply relaxed.
            </p>
          </div>
        </div>
      </div>

      <div class="mt-4 d-flex flex-wrap gap-2">
        <a class="btn btn-primary btn-rounded" href="{{ url_for('web.register') }}">Get started</a>
        <a class="btn btn-outline-dark btn-rounded" href="{{ url_for('web.faqs') }}">Read FAQs</a>
      </div>
    </div>
    """
    return render_page(title="About Reiki", body=render_template_string(body))


@bp.get("/faqs")
def faqs():
    body = """
    <div class="card p-4 faq mb-4 shadow-sm">
      <div class="text-center mb-4">
        <h1 class="section-title mb-2">Reiki Healing - Complete FAQ Guide</h1>
        <div class="muted">Helpful answers for first-time visitors, clients, and learners.</div>
      </div>

      <div class="row g-3 mb-4">
        <div class="col-md-3 col-6">
          <img src="{{ url_for('static', filename='img/reiki_what_is.jpg') }}" class="img-fluid rounded-4 faq-top-img" alt="What is Reiki">
        </div>
        <div class="col-md-3 col-6">
          <img src="{{ url_for('static', filename='img/reiki_history.jpg') }}" class="img-fluid rounded-4 faq-top-img" alt="History of Reiki">
        </div>
        <div class="col-md-3 col-6">
          <img src="{{ url_for('static', filename='img/reiki_chakras.jpg') }}" class="img-fluid rounded-4 faq-top-img" alt="Reiki Chakras">
        </div>
        <div class="col-md-3 col-6">
          <img src="{{ url_for('static', filename='img/reiki_healing.jpg') }}" class="img-fluid rounded-4 faq-top-img" alt="Reiki Healing">
        </div>
      </div>

      <div class="accordion" id="faqAccordion">
        <div class="accordion-item">
          <h2 class="accordion-header" id="heading1">
            <button class="accordion-button" type="button" data-bs-toggle="collapse" data-bs-target="#faq1" aria-expanded="true" aria-controls="faq1">
              1. What is Reiki?
            </button>
          </h2>
          <div id="faq1" class="accordion-collapse collapse show" aria-labelledby="heading1" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <div class="row g-3 align-items-start">
                <div class="col-md-4">
                  <img src="{{ url_for('static', filename='img/reiki_what_is.jpg') }}" class="img-fluid rounded-4 mb-2" alt="What is Reiki">
                </div>
                <div class="col-md-8">
                  <p><strong>Reiki</strong> is a gentle energy healing practice that supports relaxation, balance, and overall well-being.</p>
                  <p>The word Reiki is commonly explained as:</p>
                  <ul>
                    <li><strong>Rei</strong> - universal</li>
                    <li><strong>Ki</strong> - life force energy</li>
                  </ul>
                  <p>Many people use Reiki to support emotional calmness, inner peace, and stress relief.</p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="accordion-item">
          <h2 class="accordion-header" id="heading2">
            <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#faq2" aria-expanded="false" aria-controls="faq2">
              2. What is the history of Reiki?
            </button>
          </h2>
          <div id="faq2" class="accordion-collapse collapse" aria-labelledby="heading2" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <div class="row g-3 align-items-start">
                <div class="col-md-4">
                  <img src="{{ url_for('static', filename='img/reiki_history.jpg') }}" class="img-fluid rounded-4 mb-2" alt="History of Reiki">
                </div>
                <div class="col-md-8">
                  <p>Reiki was developed in Japan in the early 20th century by <strong>Mikao Usui</strong>.</p>
                  <p>According to Reiki tradition, he experienced a deep spiritual awakening after meditation and developed a healing system that later spread across the world.</p>
                  <p>Today Reiki is practiced globally as a complementary wellness method.</p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="accordion-item">
          <h2 class="accordion-header" id="heading3">
            <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#faq3" aria-expanded="false" aria-controls="faq3">
              3. How does Reiki work?
            </button>
          </h2>
          <div id="faq3" class="accordion-collapse collapse" aria-labelledby="heading3" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <div class="row g-3 align-items-start">
                <div class="col-md-4">
                  <img src="{{ url_for('static', filename='img/reiki_chakras.jpg') }}" class="img-fluid rounded-4 mb-2" alt="How Reiki works">
                </div>
                <div class="col-md-8">
                  <p>Reiki is based on the idea that life energy flows through the body and that stress or imbalance may affect overall wellness.</p>
                  <p>During a session, the practitioner gently places hands on or above the body to support relaxation and energetic balance.</p>
                  <p>People may experience warmth, calmness, tingling, emotional release, or simply deep rest.</p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="accordion-item">
          <h2 class="accordion-header" id="heading4">
            <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#faq4" aria-expanded="false" aria-controls="faq4">
              4. What can Reiki help with?
            </button>
          </h2>
          <div id="faq4" class="accordion-collapse collapse" aria-labelledby="heading4" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <p>People often seek Reiki for support with:</p>
              <ul>
                <li><strong>Stress relief</strong></li>
                <li><strong>Relaxation</strong></li>
                <li><strong>Better sleep</strong></li>
                <li><strong>Emotional balance</strong></li>
                <li><strong>Mental clarity</strong></li>
                <li><strong>Inner peace</strong></li>
                <li><strong>Spiritual well-being</strong></li>
              </ul>
              <p><strong>Important:</strong> Reiki is a complementary wellness practice and is not a replacement for medical diagnosis or treatment.</p>
            </div>
          </div>
        </div>

        <div class="accordion-item">
          <h2 class="accordion-header" id="heading5">
            <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#faq5" aria-expanded="false" aria-controls="faq5">
              5. What happens during a Reiki session?
            </button>
          </h2>
          <div id="faq5" class="accordion-collapse collapse" aria-labelledby="heading5" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <p>Sessions are usually peaceful and relaxing. You remain fully clothed while sitting or lying comfortably.</p>
              <p>The practitioner may use light touch or hands-above-the-body positions. A session commonly lasts between 20 and 60 minutes.</p>
              <p>Some people feel deeply relaxed immediately, while others notice subtle changes over time.</p>
            </div>
          </div>
        </div>

        <div class="accordion-item">
          <h2 class="accordion-header" id="heading6">
            <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#faq6" aria-expanded="false" aria-controls="faq6">
              6. Does distance Reiki really work?
            </button>
          </h2>
          <div id="faq6" class="accordion-collapse collapse" aria-labelledby="heading6" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <p>Many Reiki practitioners and clients believe Reiki can be offered remotely through intention and energetic connection.</p>
              <p>Distance Reiki is popular for people who prefer receiving a session from home or who are located in another city or country.</p>
            </div>
          </div>
        </div>

        <div class="accordion-item">
          <h2 class="accordion-header" id="heading7">
            <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" data-bs-target="#faq7" aria-expanded="false" aria-controls="faq7">
              7. Is Reiki safe?
            </button>
          </h2>
          <div id="faq7" class="accordion-collapse collapse" aria-labelledby="heading7" data-bs-parent="#faqAccordion">
            <div class="accordion-body muted">
              <div class="row g-3 align-items-start">
                <div class="col-md-4">
                  <img src="{{ url_for('static', filename='img/reiki_healing.jpg') }}" class="img-fluid rounded-4 mb-2" alt="Reiki safety">
                </div>
                <div class="col-md-8">
                  <p>Reiki is generally considered gentle and non-invasive.</p>
                  <p>It is commonly used as a supportive wellness practice alongside other forms of care.</p>
                  <p>If you have a medical condition, ongoing symptoms, or mental health concerns, you should also consult a qualified healthcare professional.</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="mt-4 pt-2 border-top">
        <div class="d-flex flex-wrap gap-2">
          <a class="btn btn-primary btn-rounded" href="{{ url_for('web.register') }}">Get Started</a>
          <a class="btn btn-outline-dark btn-rounded" href="{{ url_for('web.about') }}">About Reiki</a>
          <a class="btn btn-outline-primary btn-rounded" href="{{ url_for('web.blogs') }}">Browse Blogs</a>
        </div>
      </div>
    </div>

    <style>
      .faq .accordion-item {
        border: 1px solid rgba(0,0,0,.08);
        border-radius: 16px;
        overflow: hidden;
        margin-bottom: 14px;
      }

      .faq .accordion-button {
        font-weight: 600;
        padding: 1rem 1.15rem;
      }

      .faq .accordion-button:not(.collapsed) {
        background: linear-gradient(90deg, rgba(108,99,255,.08), rgba(0,188,212,.08));
        color: #222;
        box-shadow: none;
      }

      .faq .accordion-body {
        line-height: 1.7;
      }

      .faq-top-img {
        height: 160px;
        width: 100%;
        object-fit: cover;
      }

      .btn-rounded {
        border-radius: 999px;
        padding-left: 1rem;
        padding-right: 1rem;
      }

      @media (max-width: 768px) {
        .faq-top-img {
          height: 130px;
        }
      }
    </style>
    """
    return render_page(title="FAQs", body=render_template_string(body))


BLOGS_TMPL = """
<div class="d-flex align-items-end justify-content-between mb-3">
  <div>
    <h2 class="mb-1 section-title">Blogs</h2>
    <div class="muted">Wellness articles, Reiki guidance, and healer insights.</div>
  </div>
  <div class="d-flex gap-2">
    {% if current_user.is_authenticated and current_user.role == 'admin' %}
      <a class="btn btn-primary btn-rounded" href="{{ url_for('web.new_blog') }}">Write blog</a>
    {% endif %}
  </div>
</div>

<div class="row g-3">
  {% for post in posts %}
    <div class="col-md-6 col-lg-4">
      <div class="card p-3 h-100">
        <div class="d-flex justify-content-between align-items-start gap-2">
          <div class="blog-card-title">{{ post.title }}</div>
          {% if post.is_published %}
            <span class="badge badge-soft-green nav-pill px-3 py-2">LIVE</span>
          {% else %}
            <span class="badge badge-soft nav-pill px-3 py-2">DRAFT</span>
          {% endif %}
        </div>

        <div class="small muted mt-2">
          By {{ post.author.display_name() }} • {{ post.created_at.strftime('%d %b %Y') }}
        </div>

        <div class="muted mt-3">
          {{ post.display_excerpt() }}
        </div>

        <div class="mt-3 d-flex gap-2">
          <a class="btn btn-primary btn-rounded" href="{{ url_for('web.blog_detail', slug=post.slug) }}">Read more</a>
          {% if current_user.is_authenticated and current_user.role == 'admin' and current_user.id == post.author_user_id %}
            <a class="btn btn-outline-dark btn-rounded" href="{{ url_for('web.edit_blog', post_id=post.id) }}">Edit</a>
          {% endif %}
        </div>
      </div>
    </div>
  {% else %}
    <div class="col-12">
      <div class="card p-4">
        <div class="muted">No blog posts published yet.</div>
      </div>
    </div>
  {% endfor %}
</div>
"""


BLOG_DETAIL_TMPL = """
<div class="row justify-content-center">
  <div class="col-lg-9">
    <div class="card p-4">
      <div class="d-flex justify-content-between align-items-start gap-3 flex-wrap">
        <div>
          <h1 class="section-title mb-2">{{ post.title }}</h1>
          <div class="muted small">
            By {{ post.author.display_name() }} • Published {{ post.created_at.strftime('%d %b %Y') }}
            {% if post.updated_at and post.updated_at != post.created_at %}
              • Updated {{ post.updated_at.strftime('%d %b %Y') }}
            {% endif %}
          </div>
        </div>

        <div class="d-flex gap-2">
          <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.blogs') }}">Back</a>
          {% if current_user.is_authenticated and current_user.role == 'admin' and current_user.id == post.author_user_id %}
            <a class="btn btn-primary btn-sm btn-rounded" href="{{ url_for('web.edit_blog', post_id=post.id) }}">Edit</a>
          {% endif %}
        </div>
      </div>

      {% if post.excerpt %}
        <div class="glass p-3 mt-3 muted">{{ post.excerpt }}</div>
      {% endif %}

      <hr>
      <div class="blog-body">{{ post.content|safe }}</div>
    </div>
  </div>
</div>
"""


BLOG_FORM_TMPL = """
<div class="row justify-content-center">
  <div class="col-lg-10">
    <div class="card p-4">
      <div class="d-flex justify-content-between align-items-start">
        <div>
          <h2 class="mb-1 section-title">{{ heading }}</h2>
          <div class="muted">Share Reiki guidance, healing tips, or wellness content.</div>
        </div>
        <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.blogs') }}">Back</a>
      </div>

      <hr>

      <form method="post" action="{{ action_url }}" id="blog-form">
        <input type="hidden" name="csrf_token" value="{{ csrf }}">

        <div class="mb-3">
          <label class="form-label">Title</label>
          <input class="form-control" name="title" required minlength="5" maxlength="200" value="{{ post.title if post else '' }}">
        </div>

        <div class="mb-3">
          <label class="form-label">Excerpt</label>
          <textarea class="form-control" name="excerpt" rows="3" maxlength="500" placeholder="Short summary for blog cards and previews.">{{ post.excerpt if post else '' }}</textarea>
        </div>

        <div class="mb-3">
          <label class="form-label">Content</label>

          <div class="editor-shell">
            <div class="editor-toolbar">
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="bold"><b>B</b></button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="italic"><i>I</i></button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="underline"><u>U</u></button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="formatBlock" data-value="h2">H2</button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="formatBlock" data-value="h3">H3</button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="formatBlock" data-value="p">P</button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="insertUnorderedList">• List</button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="insertOrderedList">1. List</button>
              <button class="btn btn-outline-dark btn-sm" type="button" id="add-link">Link</button>
              <button class="btn btn-outline-dark btn-sm" type="button" id="add-image">Image</button>
              <button class="btn btn-outline-dark btn-sm" type="button" data-cmd="removeFormat">Clear</button>
            </div>

            <div
              id="editor"
              class="editor-content"
              contenteditable="true"
              data-placeholder="Write your full blog post here..."
            >{{ post.content|safe if post else '' }}</div>
          </div>

          <textarea class="form-control d-none" name="content" id="content">{{ post.content if post else '' }}</textarea>
          <div class="form-text muted">Allowed: headings, paragraphs, lists, links, images, code, blockquotes, tables.</div>
        </div>

        <div class="form-check mb-4">
          <input class="form-check-input" type="checkbox" id="is_published" name="is_published" {% if not post or post.is_published %}checked{% endif %}>
          <label class="form-check-label" for="is_published">Publish now</label>
        </div>

        <button class="btn btn-primary btn-rounded" type="submit">{{ submit_label }}</button>
      </form>
    </div>
  </div>
</div>

<script>
  (function () {
    const editor = document.getElementById("editor");
    const hiddenContent = document.getElementById("content");
    const form = document.getElementById("blog-form");

    for (const btn of document.querySelectorAll("[data-cmd]")) {
      btn.addEventListener("click", function () {
        const cmd = this.dataset.cmd;
        const value = this.dataset.value || null;
        document.execCommand(cmd, false, value);
        editor.focus();
      });
    }

    document.getElementById("add-link").addEventListener("click", function () {
      const url = window.prompt("Enter link URL");
      if (!url) return;
      document.execCommand("createLink", false, url);
      editor.focus();
    });

    document.getElementById("add-image").addEventListener("click", function () {
      const url = window.prompt("Enter image URL");
      if (!url) return;
      document.execCommand("insertImage", false, url);
      editor.focus();
    });

    form.addEventListener("submit", function () {
      hiddenContent.value = editor.innerHTML.trim();
    });
  })();
</script>
"""


REGISTER_TMPL = """
<div class="row justify-content-center">
  <div class="col-md-8 col-lg-6">
    <div class="card p-4">
      <h2 class="mb-1 section-title">Create account</h2>
      <p class="muted mb-4">Choose Patient or Healer.</p>

      <form method="post" action="{{ url_for('web.register') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf }}">

        <div class="mb-3">
          <label class="form-label">Full name</label>
          <input class="form-control" name="full_name" required minlength="2" maxlength="120">
        </div>

        <div class="mb-3">
          <label class="form-label">Email</label>
          <input class="form-control" type="email" name="email" required>
        </div>

        <div class="mb-3">
          <label class="form-label">Mobile number</label>
          <input class="form-control" type="text" name="mobile_number" maxlength="20" required>
        </div>

        <div class="mb-3">
          <label class="form-label">Address</label>
          <textarea class="form-control" name="address" rows="3" maxlength="1000"></textarea>
        </div>

        <div class="mb-3">
          <label class="form-label">Role</label>
          <select class="form-select" name="role" required>
            <option value="patient" selected>Patient</option>
            <option value="healer">Healer</option>
          </select>
          <div class="form-text muted">Healers appear in directory if active.</div>
        </div>

        <div class="mb-3">
          <label class="form-label">Password</label>
          <input class="form-control" type="password" name="password" required minlength="8">
        </div>

        <div class="mb-3" id="healerFields" style="display:none;">
          <div class="mb-3">
            <label class="form-label">Reiki level</label>
            <input class="form-control" type="text" name="reiki_level" maxlength="50" placeholder="Level 1 / Level 2 / Master">
          </div>

          <div class="mb-3">
            <label class="form-label">Short description</label>
            <textarea class="form-control" name="short_description" rows="2" maxlength="255" placeholder="Short intro for your profile"></textarea>
          </div>

          <div class="mb-3">
            <label class="form-label">Reiki healing start year</label>
            <input class="form-control" type="number" name="reiki_healing_start_year" min="1900" max="2100" placeholder="2018">
          </div>

          <div class="mb-3">
            <label class="form-label">Healer bio (optional)</label>
            <textarea class="form-control" name="healer_bio" rows="3" placeholder="Your experience, style, certifications..."></textarea>
          </div>
        </div>

        <button class="btn btn-primary btn-rounded w-100" type="submit">Register</button>
      </form>

      <div class="text-center mt-3">
        <span class="muted">Already have an account?</span>
        <a href="{{ url_for('web.login') }}">Login</a>
      </div>
    </div>
  </div>
</div>

<script>
  const roleSel = document.querySelector('select[name="role"]');
  const healerFields = document.getElementById('healerFields');

  function toggleHealer() {
    healerFields.style.display = (roleSel.value === 'healer') ? 'block' : 'none';
  }

  roleSel.addEventListener('change', toggleHealer);
  toggleHealer();
</script>
"""

@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("web.home"))

    if request.method == "GET":
        return render_page(title="Register", body=render_template_string(REGISTER_TMPL, csrf=csrf_token()))

    full_name = (request.form.get("full_name") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    mobile_number = (request.form.get("mobile_number") or "").strip()
    address = (request.form.get("address") or "").strip()
    role = (request.form.get("role") or "patient").strip().lower()
    password = request.form.get("password") or ""
    reiki_level = (request.form.get("reiki_level") or "").strip()
    short_description = (request.form.get("short_description") or "").strip()
    healer_bio = (request.form.get("healer_bio") or "").strip()

    start_year_raw = (request.form.get("reiki_healing_start_year") or "").strip()
    reiki_healing_start_year: int | None = None
    if start_year_raw:
        try:
            reiki_healing_start_year = int(start_year_raw)
        except ValueError:
            flash("Reiki healing start year must be a valid year.", "danger")
            return redirect(url_for("web.register"))

    if role not in {"patient", "healer"}:
        flash("Invalid role.", "danger")
        return redirect(url_for("web.register"))

    if len(full_name) < 2 or not email or not mobile_number or len(password) < 8:
        flash("Please fill all fields correctly.", "danger")
        return redirect(url_for("web.register"))

    current_year = datetime.utcnow().year
    if reiki_healing_start_year is not None and not (1900 <= reiki_healing_start_year <= current_year):
        flash("Reiki healing start year must be between 1900 and the current year.", "danger")
        return redirect(url_for("web.register"))

    if role == "healer":
        if not reiki_level:
            flash("Reiki level is required for healers.", "danger")
            return redirect(url_for("web.register"))
        if not short_description:
            flash("Short description is required for healers.", "danger")
            return redirect(url_for("web.register"))

    existing = db.session.execute(db.select(User).where(User.email == email)).scalar_one_or_none()
    if existing:
        flash("Email already registered. Please login.", "warning")
        return redirect(url_for("web.login"))

    user = User(
        email=email,
        full_name=full_name,
        mobile_number=mobile_number,
        address=address,
        role=role,
        password_hash=generate_password_hash(password),
        reiki_level=reiki_level if role == "healer" else "",
        short_description=short_description if role == "healer" else "",
        reiki_healing_start_year=reiki_healing_start_year if role == "healer" else None,
        healer_bio=healer_bio if role == "healer" else "",
        healer_active=role == "healer",
    )
    db.session.add(user)
    db.session.commit()

    _track_event(
        "register_success",
        registered_user_id=user.id,
        role=user.role,
    )

    login_user(user)
    flash("Account created.", "success")
    return redirect(url_for("web.home"))


LOGIN_TMPL = """
<div class="row justify-content-center">
  <div class="col-md-8 col-lg-6">
    <div class="card p-4">
      <h2 class="mb-1 section-title">Login</h2>
      <p class="muted mb-4">Welcome back.</p>

      <form method="post" action="{{ url_for('web.login') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf }}">

        <div class="mb-3">
          <label class="form-label">Email</label>
          <input class="form-control" type="email" name="email" required>
        </div>

        <div class="mb-3">
          <label class="form-label">Password</label>
          <input class="form-control" type="password" name="password" required>
        </div>

        <button class="btn btn-primary btn-rounded w-100" type="submit">Login</button>
      </form>

      <div class="text-center mt-3">
        <span class="muted">New here?</span>
        <a href="{{ url_for('web.register') }}">Create an account</a>
      </div>
    </div>
  </div>
</div>
"""


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("web.home"))

    if request.method == "GET":
        return render_page(title="Login", body=render_template_string(LOGIN_TMPL, csrf=csrf_token()))

    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""

    user = db.session.execute(db.select(User).where(User.email == email)).scalar_one_or_none()
    if not user or not check_password_hash(user.password_hash, password):
        flash("Invalid email or password.", "danger")
        return redirect(url_for("web.login"))

    login_user(user)
    _track_event(
        "login_success",
        login_user_id=user.id,
        role=user.role,
    )

    flash("Logged in.", "success")
    return redirect(url_for("web.home"))


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out.", "success")
    return redirect(url_for("web.home"))


@bp.get("/blogs")
def blogs():
    stmt = (
        db.select(BlogPost)
        .where(BlogPost.is_published.is_(True))
        .order_by(BlogPost.created_at.desc())
    )
    posts = db.session.execute(stmt).scalars().all()
    return render_page(title="Blogs", body=render_template_string(BLOGS_TMPL, posts=posts))


@bp.get("/blogs/<slug>")
def blog_detail(slug: str):
    post = db.session.execute(db.select(BlogPost).where(BlogPost.slug == slug)).scalar_one_or_none()
    if not post:
        abort(404)

    can_view_unpublished = (
        current_user.is_authenticated
        and current_user.role == "admin"
        and current_user.id == post.author_user_id
    )
    if not post.is_published and not can_view_unpublished:
        abort(404)

    _track_event(
        "blog_view",
        post_id=post.id,
        slug=post.slug,
        author_user_id=post.author_user_id,
    )
    return render_page(title=post.title, body=render_template_string(BLOG_DETAIL_TMPL, post=post))


@bp.route("/blogs/new", methods=["GET", "POST"])
@login_required
def new_blog():
    _require_role("admin")

    if request.method == "GET":
        return render_page(
            title="Write blog",
            body=render_template_string(
                BLOG_FORM_TMPL,
                heading="Write a blog post",
                submit_label="Create post",
                action_url=url_for("web.new_blog"),
                post=None,
                csrf=csrf_token(),
            ),
        )

    title = (request.form.get("title") or "").strip()
    excerpt = (request.form.get("excerpt") or "").strip()
    content_raw = (request.form.get("content") or "").strip()
    is_published = bool(request.form.get("is_published"))

    if len(title) < 5:
        flash("Title must be at least 5 characters.", "danger")
        return redirect(url_for("web.new_blog"))

    if len(_html_to_plain_text(content_raw)) < 20:
        flash("Content must be at least 20 characters.", "danger")
        return redirect(url_for("web.new_blog"))

    content = _sanitize_blog_html(content_raw)
    if not content:
        flash("Content is required.", "danger")
        return redirect(url_for("web.new_blog"))

    post = BlogPost(
        author_user_id=current_user.id,
        title=title,
        slug=_unique_blog_slug(title),
        excerpt=excerpt[:500],
        content=content,
        is_published=is_published,
    )
    db.session.add(post)
    db.session.commit()

    _track_event(
        "blog_created",
        post_id=post.id,
        slug=post.slug,
    )

    flash("Blog post created successfully.", "success")
    return redirect(url_for("web.blog_detail", slug=post.slug))



@bp.route("/blogs/<int:post_id>/edit", methods=["GET", "POST"])
@login_required
def edit_blog(post_id: int):
    _require_role("admin")

    post = db.session.get(BlogPost, post_id)
    if not post:
        abort(404)
    if post.author_user_id != current_user.id:
        abort(403)

    if request.method == "GET":
        return render_page(
            title="Edit blog",
            body=render_template_string(
                BLOG_FORM_TMPL,
                heading="Edit blog post",
                submit_label="Save changes",
                action_url=url_for("web.edit_blog", post_id=post.id),
                post=post,
                csrf=csrf_token(),
            ),
        )

    title = (request.form.get("title") or "").strip()
    excerpt = (request.form.get("excerpt") or "").strip()
    content_raw = (request.form.get("content") or "").strip()
    is_published = bool(request.form.get("is_published"))

    if len(title) < 5:
        flash("Title must be at least 5 characters.", "danger")
        return redirect(url_for("web.edit_blog", post_id=post.id))

    if len(_html_to_plain_text(content_raw)) < 20:
        flash("Content must be at least 20 characters.", "danger")
        return redirect(url_for("web.edit_blog", post_id=post.id))

    content = _sanitize_blog_html(content_raw)
    if not content:
        flash("Content is required.", "danger")
        return redirect(url_for("web.edit_blog", post_id=post.id))

    post.title = title
    post.slug = _unique_blog_slug(title, post_id=post.id)
    post.excerpt = excerpt[:500]
    post.content = content
    post.is_published = is_published
    db.session.commit()

    _track_event(
        "blog_updated",
        post_id=post.id,
        slug=post.slug,
    )

    flash("Blog post updated successfully.", "success")
    return redirect(url_for("web.blog_detail", slug=post.slug))

HEALER_PRICING_TMPL = """
<div class="row justify-content-center">
  <div class="col-lg-8">
    <div class="card p-4">
      <div class="d-flex justify-content-between align-items-start">
        <div>
          <h2 class="mb-1 section-title">Set pricing</h2>
          <div class="muted">Choose amount, then minute or hour.</div>
        </div>
        <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.bookings') }}">Back</a>
      </div>

      <hr>

      <form method="post" action="{{ url_for('web.healer_pricing') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf }}">

        <div class="mb-3">
          <label class="form-label">Amount (INR)</label>
          <input class="form-control" type="number" name="amount_inr" min="1" step="0.01" required placeholder="Enter amount">
        </div>

        <div class="mb-3">
          <label class="form-label">Charge type</label>
          <select class="form-select" id="unit" name="unit" required>
            <option value="minute" selected>Minute</option>
            <option value="hour">Hour</option>
          </select>
        </div>

        <div class="mb-3">
          <label class="form-label">Duration</label>
          <select class="form-select" id="duration" name="duration" required></select>
        </div>

        <button class="btn btn-primary btn-rounded w-100" type="submit">Save pricing</button>
      </form>

      <hr>

      <h3 class="h5 section-title mb-3">Current rates</h3>
      <ul class="mb-0">
        <li>15 minutes: {% if current_user.rate_15_min is not none %}₹{{ "%.2f"|format(current_user.rate_15_min) }}{% else %}Not set{% endif %}</li>
        <li>30 minutes: {% if current_user.rate_30_min is not none %}₹{{ "%.2f"|format(current_user.rate_30_min) }}{% else %}Not set{% endif %}</li>
        <li>45 minutes: {% if current_user.rate_45_min is not none %}₹{{ "%.2f"|format(current_user.rate_45_min) }}{% else %}Not set{% endif %}</li>
        <li>1 hour: {% if current_user.rate_60_min is not none %}₹{{ "%.2f"|format(current_user.rate_60_min) }}{% else %}Not set{% endif %}</li>
      </ul>
    </div>
  </div>
</div>

<script>
  const unitSelect = document.getElementById("unit");
  const durationSelect = document.getElementById("duration");

  function populateDurations() {
    const options = unitSelect.value === "minute"
      ? [
          { value: "15", label: "15 minutes" },
          { value: "30", label: "30 minutes" },
          { value: "45", label: "45 minutes" }
        ]
      : [
          { value: "1", label: "1 hour" }
        ];

    durationSelect.innerHTML = "";
    for (const item of options) {
      const option = document.createElement("option");
      option.value = item.value;
      option.textContent = item.label;
      durationSelect.appendChild(option);
    }
  }

  unitSelect.addEventListener("change", populateDurations);
  populateDurations();
</script>
"""


@bp.route("/healer/pricing", methods=["GET", "POST"])
@login_required
def healer_pricing():
    _require_role("healer")

    if request.method == "GET":
        return render_page(
            title="Set pricing",
            body=render_template_string(HEALER_PRICING_TMPL, csrf=csrf_token()),
        )

    unit = (request.form.get("unit") or "").strip().lower()
    duration = (request.form.get("duration") or "").strip()
    amount_raw = (request.form.get("amount_inr") or "").strip()

    try:
        amount = Decimal(amount_raw).quantize(Decimal("0.01"))
    except Exception:
        flash("Please enter a valid amount.", "danger")
        return redirect(url_for("web.healer_pricing"))

    if amount <= Decimal("0.00"):
        flash("Amount must be greater than 0.", "danger")
        return redirect(url_for("web.healer_pricing"))

    if unit == "minute":
        if duration == "15":
            current_user.rate_15_min = amount
        elif duration == "30":
            current_user.rate_30_min = amount
        elif duration == "45":
            current_user.rate_45_min = amount
        else:
            flash("Invalid minute duration.", "danger")
            return redirect(url_for("web.healer_pricing"))
    elif unit == "hour":
        if duration == "1":
            current_user.rate_60_min = amount
        else:
            flash("Invalid hour duration.", "danger")
            return redirect(url_for("web.healer_pricing"))
    else:
        flash("Invalid charge type.", "danger")
        return redirect(url_for("web.healer_pricing"))

    db.session.commit()
    flash("Pricing saved successfully.", "success")
    return redirect(url_for("web.healer_pricing"))


HEALERS_TMPL = """
<div class="d-flex align-items-end justify-content-between mb-3">
  <div>
    <h2 class="mb-1 section-title">Healers</h2>
    <div class="muted">Pick a healer and create a booking.</div>
  </div>
  <form class="d-flex gap-2" method="get" action="{{ url_for('web.healers') }}">
    <input class="form-control" name="q" placeholder="Search name/email" value="{{ q or '' }}"/>
    <button class="btn btn-outline-dark btn-rounded" type="submit">Search</button>
  </form>
</div>

<div class="row g-3">
  {% for h in healers %}
    <div class="col-md-6 col-lg-4">
      <div class="card p-3 h-100">
        <div class="d-flex align-items-start justify-content-between">
          <div>
            <div class="fw-semibold">{{ h.display_name() }}</div>
            <div class="muted small">{{ h.email }}</div>
            {% if h.mobile_number %}
              <div class="muted small">{{ h.mobile_number }}</div>
            {% endif %}
          </div>
          <span class="badge badge-soft-green nav-pill px-3 py-2">HEALER</span>
        </div>

        {% if h.reiki_level %}
          <div class="mt-2 small"><b>Reiki level:</b> {{ h.reiki_level }}</div>
        {% endif %}

        {% if h.reiki_healing_start_year %}
          <div class="small muted"><b>Started:</b> {{ h.reiki_healing_start_year }}</div>
        {% endif %}

        {% if h.short_description %}
          <div class="muted small mt-2">{{ h.short_description }}</div>
        {% endif %}

        {% if h.healer_bio %}
          <div class="muted small mt-2">{{ h.healer_bio }}</div>
        {% endif %}

        <div class="mt-3 small">
          <div class="fw-semibold mb-1">Available rates</div>
          {% if h.rate_15_min is not none %}<div class="muted">15 minutes — ₹{{ "%.2f"|format(h.rate_15_min) }}</div>{% endif %}
          {% if h.rate_30_min is not none %}<div class="muted">30 minutes — ₹{{ "%.2f"|format(h.rate_30_min) }}</div>{% endif %}
          {% if h.rate_45_min is not none %}<div class="muted">45 minutes — ₹{{ "%.2f"|format(h.rate_45_min) }}</div>{% endif %}
          {% if h.rate_60_min is not none %}<div class="muted">1 hour — ₹{{ "%.2f"|format(h.rate_60_min) }}</div>{% endif %}
          {% if h.rate_15_min is none and h.rate_30_min is none and h.rate_45_min is none and h.rate_60_min is none %}
            <div class="muted">Pricing not set yet.</div>
          {% endif %}
        </div>

        <div class="mt-3">
          <a class="btn btn-primary btn-rounded w-100" href="{{ url_for('web.new_booking', healer_id=h.id) }}">
            Book this healer
          </a>
        </div>
      </div>
    </div>
  {% else %}
    <div class="col-12">
      <div class="card p-4"><div class="muted">No healers found.</div></div>
    </div>
  {% endfor %}
</div>
"""

@bp.get("/healers")
@login_required
def healers():
    _require_role("patient")
    q = (request.args.get("q") or "").strip().lower()

    stmt = db.select(User).where(User.role == "healer", User.healer_active.is_(True))
    if q:
        stmt = stmt.where((User.email.ilike(f"%{q}%")) | (User.full_name.ilike(f"%{q}%")))

    healers_list = db.session.execute(stmt.order_by(User.full_name.asc())).scalars().all()
    return render_page(title="Healers", body=render_template_string(HEALERS_TMPL, healers=healers_list, q=q))


NEW_BOOKING_TMPL = """
<div class="row justify-content-center">
  <div class="col-lg-7">
    <div class="card p-4">
      <div class="d-flex justify-content-between align-items-start">
        <div>
          <h2 class="mb-1 section-title">New booking</h2>
          <div class="muted">Booking with: <b>{{ healer.display_name() }}</b></div>
        </div>
        <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.healers') }}">Back</a>
      </div>

      <hr/>

      {% if not rate_items %}
        <div class="alert alert-warning mb-0">
          This healer has not set any rates yet.
        </div>
      {% else %}
        <form method="post" action="{{ url_for('web.new_booking', healer_id=healer.id) }}">
          <input type="hidden" name="csrf_token" value="{{ csrf }}">

          <div class="mb-3">
            <label class="form-label">Session duration</label>
            <select class="form-select" id="session_minutes" name="session_minutes" required>
              {% for item in rate_items %}
                <option value="{{ item.minutes }}" data-amount="{{ item.amount }}">
                  {{ item.label }}
                </option>
              {% endfor %}
            </select>
          </div>

          <div class="row g-3">
            <div class="col-md-6">
              <label class="form-label">Session date</label>
              <input
                class="form-control"
                type="date"
                name="session_date"
                min="{{ min_date }}"
                required
              >
            </div>

            <div class="col-md-6">
              <label class="form-label">Session time</label>
              <input
                class="form-control"
                type="time"
                name="session_time"
                min="06:00"
                max="22:00"
                step="900"
                required
              >
            </div>
          </div>

          <div class="mt-3 mb-3">
            <label class="form-label">Rate (INR)</label>
            <input class="form-control" id="display_amount" type="text" readonly>
            <div class="form-text muted">Rate is set automatically from healer pricing.</div>
          </div>

          <button class="btn btn-primary btn-rounded w-100" type="submit">
            Create booking
          </button>
        </form>

        <script>
          const sessionSelect = document.getElementById("session_minutes");
          const amountInput = document.getElementById("display_amount");

          function updateRate() {
            const selected = sessionSelect.options[sessionSelect.selectedIndex];
            const amount = selected.dataset.amount || "0.00";
            amountInput.value = "₹" + Number(amount).toFixed(2);
          }

          sessionSelect.addEventListener("change", updateRate);
          updateRate();
        </script>
      {% endif %}
    </div>
  </div>
</div>
"""


@bp.post("/bookings/<int:booking_id>/complete")
@login_required
def complete_booking(booking_id: int):
    _require_role("healer")

    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if booking.provider_user_id != current_user.id:
        abort(403)

    if booking.status == Booking.STATUS_DONE:
        flash("This session is already marked as done.", "info")
        return redirect(url_for("web.bookings"))

    if booking.status != Booking.STATUS_PAID:
        flash("Only paid sessions can be marked as done.", "warning")
        return redirect(url_for("web.bookings"))

    if booking.scheduled_for is None or booking.scheduled_for > datetime.utcnow():
        flash("You can mark the session as done only after the scheduled time.", "warning")
        return redirect(url_for("web.bookings"))

    booking.status = Booking.STATUS_DONE
    db.session.commit()

    _track_event(
        "booking_done",
        booking_id=booking.id,
        provider_user_id=booking.provider_user_id,
        client_user_id=booking.client_user_id,
    )

    flash(f"Booking #{booking.id} marked as done.", "success")
    return redirect(url_for("web.bookings"))



@bp.route("/bookings/new/<int:healer_id>", methods=["GET", "POST"])
@login_required
def new_booking(healer_id: int):
    _require_role("patient")

    healer = db.session.get(User, healer_id)
    if not healer or healer.role != "healer" or not healer.healer_active:
        abort(404)

    rate_map = _healer_rate_map(healer)
    rate_items = [
        {"minutes": minutes, "label": _session_label(minutes), "amount": float(amount)}
        for minutes, amount in sorted(rate_map.items(), key=lambda x: x[0])
    ]

    if request.method == "GET":
        return render_page(
            title="New booking",
            body=render_template_string(
                NEW_BOOKING_TMPL,
                healer=healer,
                csrf=csrf_token(),
                rate_items=rate_items,
                min_date=datetime.utcnow().date().isoformat(),
            ),
        )

    session_minutes_raw = (request.form.get("session_minutes") or "").strip()
    session_date_raw = (request.form.get("session_date") or "").strip()
    session_time_raw = (request.form.get("session_time") or "").strip()

    if session_minutes_raw not in {"15", "30", "45", "60"}:
        flash("Please select a valid session duration.", "danger")
        return redirect(url_for("web.new_booking", healer_id=healer.id))

    if not session_date_raw or not session_time_raw:
        flash("Please select both date and time.", "danger")
        return redirect(url_for("web.new_booking", healer_id=healer.id))

    try:
        scheduled_for = _parse_booking_datetime(session_date_raw, session_time_raw)
    except ValueError:
        flash("Invalid date or time.", "danger")
        return redirect(url_for("web.new_booking", healer_id=healer.id))

    if scheduled_for <= datetime.utcnow():
        flash("Please choose a future date and time.", "danger")
        return redirect(url_for("web.new_booking", healer_id=healer.id))

    if scheduled_for > datetime.utcnow() + timedelta(days=180):
        flash("Please choose a slot within the next 180 days.", "danger")
        return redirect(url_for("web.new_booking", healer_id=healer.id))

    session_minutes = int(session_minutes_raw)
    price_inr = _get_rate_for_minutes(healer, session_minutes)
    if price_inr is None:
        flash("Selected duration is not available for this healer.", "danger")
        return redirect(url_for("web.new_booking", healer_id=healer.id))

    booking = Booking(
        client_user_id=current_user.id,
        provider_user_id=healer.id,
        session_minutes=session_minutes,
        amount_inr=price_inr,
        scheduled_for=scheduled_for,
        status=Booking.STATUS_CREATED,
    )
    db.session.add(booking)
    db.session.commit()

    _track_event(
        "booking_created",
        booking_id=booking.id,
        provider_user_id=booking.provider_user_id,
        client_user_id=booking.client_user_id,
        session_minutes=booking.session_minutes,
        amount_inr=str(booking.amount_inr),
    )


    try:
        _send_booking_notifications(booking=booking, patient=current_user, healer=healer)
    except Exception as exc:
        current_app.logger.warning("Booking email failed for booking %s: %s", booking.id, exc)
        flash("Booking created, but confirmation email could not be sent.", "warning")

    cfg = RazorpayConfig(
        key_id=os.getenv("RAZORPAY_KEY_ID", ""),
        key_secret=os.getenv("RAZORPAY_KEY_SECRET", ""),
        currency=current_app.config.get("CURRENCY", "INR"),
    )

    if cfg.key_id and cfg.key_secret:
        try:
            order = create_order(amount_inr=Decimal(booking.amount_inr), receipt=f"booking-{booking.id}", cfg=cfg)
            booking.razorpay_order_id = order.get("id")
            db.session.commit()
            flash(
                f"Booking #{booking.id} created for {_session_label(session_minutes)} on {_format_datetime(scheduled_for)}. Proceed to payment.",
                "success",
            )
            return redirect(url_for("web.pay_booking", booking_id=booking.id))
        except Exception as exc:
            flash(f"Booking created, but Razorpay order creation failed: {exc}", "warning")
            return redirect(url_for("web.bookings"))

    flash(
        f"Booking #{booking.id} created for {_session_label(session_minutes)} on {_format_datetime(scheduled_for)} (Razorpay not configured).",
        "warning",
    )
    return redirect(url_for("web.bookings"))

PAY_BOOKING_TMPL = """
<div class="row justify-content-center">
  <div class="col-lg-7">
    <div class="card p-4">
      <div class="d-flex justify-content-between align-items-start">
        <div>
          <h2 class="mb-1 section-title">Pay for booking #{{ booking.id }}</h2>
          <div class="muted">
            Healer: <b>{{ healer.display_name() }}</b><br>
            Session: <b>{{ session_label }}</b><br>
            Amount: <b>₹{{ "%.2f"|format(amount) }}</b>
          </div>
        </div>
        <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.bookings') }}">Back</a>
      </div>

      <hr>

      {% if not razorpay_key_id or not booking.razorpay_order_id %}
        <div class="alert alert-warning mb-0">
          Razorpay is not configured correctly for this booking.
        </div>
      {% else %}
        <button id="rzp-pay-btn" class="btn btn-primary btn-rounded w-100">
          Pay with Razorpay
        </button>

        <form id="verify-form" method="post" action="{{ url_for('web.payment_verify') }}" style="display:none;">
          <input type="hidden" name="csrf_token" value="{{ csrf }}">
          <input type="hidden" name="booking_id" value="{{ booking.id }}">
          <input type="hidden" name="razorpay_order_id" id="razorpay_order_id">
          <input type="hidden" name="razorpay_payment_id" id="razorpay_payment_id">
          <input type="hidden" name="razorpay_signature" id="razorpay_signature">
        </form>

        <script src="https://checkout.razorpay.com/v1/checkout.js"></script>
        <script>
          document.getElementById("rzp-pay-btn").addEventListener("click", function (e) {
            e.preventDefault();

            const options = {
              key: "{{ razorpay_key_id }}",
              amount: {{ amount_paise }},
              currency: "{{ currency }}",
              name: "Reiki Marketplace",
              description: "Booking #{{ booking.id }}",
              order_id: "{{ booking.razorpay_order_id }}",
              handler: function (response) {
                document.getElementById("razorpay_order_id").value = response.razorpay_order_id;
                document.getElementById("razorpay_payment_id").value = response.razorpay_payment_id;
                document.getElementById("razorpay_signature").value = response.razorpay_signature;
                document.getElementById("verify-form").submit();
              },
              prefill: {
                name: "{{ current_user.display_name()|e }}",
                email: "{{ current_user.email|e }}"
              },
              theme: {
                color: "#3b82f6"
              }
            };

            const rzp = new Razorpay(options);
            rzp.open();
          });
        </script>
      {% endif %}
    </div>
  </div>
</div>
"""


@bp.get("/bookings/<int:booking_id>/pay")
@login_required
def pay_booking(booking_id: int):
    _require_role("patient")

    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if booking.client_user_id != current_user.id:
        abort(403)

    if booking.status == "paid":
        flash("This booking is already paid.", "info")
        return redirect(url_for("web.bookings"))

    healer = db.session.get(User, booking.provider_user_id)
    cfg = RazorpayConfig(
        key_id=os.getenv("RAZORPAY_KEY_ID", ""),
        key_secret=os.getenv("RAZORPAY_KEY_SECRET", ""),
        currency=current_app.config.get("CURRENCY", "INR"),
    )

    if not booking.razorpay_order_id and cfg.key_id and cfg.key_secret:
        order = create_order(amount_inr=Decimal(booking.amount_inr), receipt=f"booking-{booking.id}", cfg=cfg)
        booking.razorpay_order_id = order.get("id")
        db.session.commit()

    amount = Decimal(booking.amount_inr)
    amount_paise = int(amount * 100)

    return render_page(
        title="Pay booking",
        body=render_template_string(
            PAY_BOOKING_TMPL,
            booking=booking,
            healer=healer,
            session_label=_session_label(booking.session_minutes),
            amount=float(amount),
            amount_paise=amount_paise,
            currency=cfg.currency,
            razorpay_key_id=cfg.key_id,
            csrf=csrf_token(),
        ),
    )



PROFILE_TMPL = """
<div class="row justify-content-center">
  <div class="col-lg-8">
    <div class="card p-4">
      <div class="d-flex justify-content-between align-items-start">
        <div>
          <h2 class="mb-1 section-title">Update profile</h2>
          <div class="muted">Manage your account details.</div>
        </div>
        <a class="btn btn-outline-dark btn-sm btn-rounded" href="{{ url_for('web.home') }}">Back</a>
      </div>

      <hr>

      <form method="post" action="{{ url_for('web.profile') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf }}">

        <div class="mb-3">
          <label class="form-label">Full name</label>
          <input
            class="form-control"
            name="full_name"
            required
            minlength="2"
            maxlength="120"
            value="{{ current_user.full_name }}"
          >
        </div>

        <div class="mb-3">
          <label class="form-label">Email</label>
          <input
            class="form-control"
            type="email"
            name="email"
            required
            value="{{ current_user.email }}"
          >
        </div>

        <div class="mb-3">
          <label class="form-label">Mobile number</label>
          <input
            class="form-control"
            name="mobile_number"
            required
            maxlength="20"
            value="{{ current_user.mobile_number or '' }}"
          >
        </div>

        <div class="mb-3">
          <label class="form-label">Address</label>
          <textarea
            class="form-control"
            name="address"
            rows="3"
            maxlength="1000"
          >{{ current_user.address or '' }}</textarea>
        </div>

        {% if current_user.role == 'healer' %}
          <div class="mb-3">
            <label class="form-label">Reiki level</label>
            <input
              class="form-control"
              name="reiki_level"
              maxlength="50"
              value="{{ current_user.reiki_level or '' }}"
              required
            >
          </div>

          <div class="mb-3">
            <label class="form-label">Short description</label>
            <textarea
              class="form-control"
              name="short_description"
              rows="2"
              maxlength="255"
              required
            >{{ current_user.short_description or '' }}</textarea>
          </div>

          <div class="mb-3">
            <label class="form-label">Reiki healing start year</label>
            <input
              class="form-control"
              type="number"
              name="reiki_healing_start_year"
              min="1900"
              max="2100"
              value="{{ current_user.reiki_healing_start_year if current_user.reiki_healing_start_year is not none else '' }}"
            >
          </div>

          <div class="mb-3">
            <label class="form-label">Healer bio</label>
            <textarea
              class="form-control"
              name="healer_bio"
              rows="4"
            >{{ current_user.healer_bio or '' }}</textarea>
          </div>
        {% endif %}

        <hr>

        <div class="mb-3">
          <label class="form-label">New password</label>
          <input
            class="form-control"
            type="password"
            name="new_password"
            minlength="8"
            placeholder="Leave blank to keep current password"
          >
        </div>

        <div class="mb-4">
          <label class="form-label">Confirm new password</label>
          <input
            class="form-control"
            type="password"
            name="confirm_new_password"
            minlength="8"
            placeholder="Repeat new password"
          >
        </div>

        <button class="btn btn-primary btn-rounded w-100" type="submit">Save changes</button>
      </form>
    </div>
  </div>
</div>
"""


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "GET":
        return render_page(
            title="Update profile",
            body=render_template_string(PROFILE_TMPL, csrf=csrf_token()),
        )

    full_name = (request.form.get("full_name") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    mobile_number = (request.form.get("mobile_number") or "").strip()
    address = (request.form.get("address") or "").strip()

    reiki_level = (request.form.get("reiki_level") or "").strip()
    short_description = (request.form.get("short_description") or "").strip()
    healer_bio = (request.form.get("healer_bio") or "").strip()

    start_year_raw = (request.form.get("reiki_healing_start_year") or "").strip()
    new_password = request.form.get("new_password") or ""
    confirm_new_password = request.form.get("confirm_new_password") or ""

    if len(full_name) < 2 or not email or not mobile_number:
        flash("Please fill all required fields correctly.", "danger")
        return redirect(url_for("web.profile"))

    existing = db.session.execute(
        db.select(User).where(User.email == email, User.id != current_user.id)
    ).scalar_one_or_none()
    if existing:
        flash("Email is already used by another account.", "danger")
        return redirect(url_for("web.profile"))

    reiki_healing_start_year: int | None = None
    if start_year_raw:
        try:
            reiki_healing_start_year = int(start_year_raw)
        except ValueError:
            flash("Reiki healing start year must be a valid year.", "danger")
            return redirect(url_for("web.profile"))

    current_year = datetime.utcnow().year
    if reiki_healing_start_year is not None and not (1900 <= reiki_healing_start_year <= current_year):
        flash("Reiki healing start year must be between 1900 and the current year.", "danger")
        return redirect(url_for("web.profile"))

    if current_user.role == "healer":
        if not reiki_level:
            flash("Reiki level is required for healers.", "danger")
            return redirect(url_for("web.profile"))
        if not short_description:
            flash("Short description is required for healers.", "danger")
            return redirect(url_for("web.profile"))

    if new_password or confirm_new_password:
        if len(new_password) < 8:
            flash("New password must be at least 8 characters.", "danger")
            return redirect(url_for("web.profile"))
        if new_password != confirm_new_password:
            flash("New password and confirm password do not match.", "danger")
            return redirect(url_for("web.profile"))
        current_user.password_hash = generate_password_hash(new_password)

    current_user.full_name = full_name
    current_user.email = email
    current_user.mobile_number = mobile_number
    current_user.address = address

    if current_user.role == "healer":
        current_user.reiki_level = reiki_level
        current_user.short_description = short_description[:255]
        current_user.reiki_healing_start_year = reiki_healing_start_year
        current_user.healer_bio = healer_bio
    else:
        current_user.reiki_level = ""
        current_user.short_description = ""
        current_user.reiki_healing_start_year = None
        current_user.healer_bio = ""

    db.session.commit()
    _track_event(
        "profile_updated",
        updated_user_id=current_user.id,
        role=current_user.role,
    )

    flash("Profile updated successfully.", "success")
    return redirect(url_for("web.profile"))



BOOKINGS_TMPL = """
<div class="d-flex align-items-end justify-content-between mb-3">
  <div>
    <h2 class="mb-1 section-title">My bookings</h2>
    <div class="muted">
      {% if current_user.role == 'patient' %}
        Bookings you created.
      {% else %}
        Bookings created with you.
      {% endif %}
    </div>
  </div>
  {% if current_user.role == 'patient' %}
    <a class="btn btn-primary btn-rounded" href="{{ url_for('web.healers') }}">New booking</a>
  {% endif %}
</div>

<div class="card p-0">
  <div class="table-responsive">
    <table class="table mb-0">
      <thead class="table-light">
        <tr>
          <th>ID</th>
          <th>Healer</th>
          <th>Patient</th>
          <th>Session</th>
          <th>Scheduled for</th>
          <th>Amount</th>
          <th>Status</th>
          <th>Razorpay</th>
          <th>Action</th>
        </tr>
      </thead>
      <tbody>
        {% for r in rows %}
          <tr>
            <td class="fw-semibold">#{{ r.id }}</td>
            <td>{{ r.healer }}</td>
            <td>{{ r.patient }}</td>
            <td>{{ r.session_label }}</td>
            <td>{{ r.scheduled_for }}</td>
            <td>₹{{ "%.2f"|format(r.amount) }}</td>
            <td><span class="badge badge-soft nav-pill px-3 py-2">{{ r.status }}</span></td>
            <td class="small muted">{% if r.order_id %}order: {{ r.order_id }}{% else %}—{% endif %}</td>
            <td>
              {% if current_user.role == 'patient' and r.status != 'paid' and r.order_id %}
                <a class="btn btn-primary btn-sm btn-rounded" href="{{ url_for('web.pay_booking', booking_id=r.id) }}">
                  Pay now
                </a>
              {% elif current_user.role == 'patient' and r.status != 'paid' %}
                <span class="muted small">Order not ready</span>
              {% elif current_user.role == 'healer' and r.can_mark_done %}
                <form method="post" action="{{ url_for('web.complete_booking', booking_id=r.id) }}" class="m-0">
                  <input type="hidden" name="csrf_token" value="{{ csrf }}">
                  <button class="btn btn-success btn-sm btn-rounded" type="submit">
                    Mark done
                  </button>
                </form>
              {% else %}
                —
              {% endif %}
            </td>
          </tr>
        {% else %}
          <tr><td colspan="9" class="muted p-4">No bookings yet.</td></tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
</div>
"""


@bp.get("/bookings")
@login_required
def bookings():
    if current_user.role not in {"patient", "healer"}:
        abort(403)

    if current_user.role == "patient":
        stmt = db.select(Booking).where(Booking.client_user_id == current_user.id).order_by(Booking.id.desc())
    else:
        stmt = db.select(Booking).where(Booking.provider_user_id == current_user.id).order_by(Booking.id.desc())

    bookings_list = db.session.execute(stmt).scalars().all()
    user_ids = {booking.client_user_id for booking in bookings_list} | {booking.provider_user_id for booking in bookings_list}
    users = db.session.execute(db.select(User).where(User.id.in_(user_ids))).scalars().all() if user_ids else []
    by_id = {user.id: user for user in users}

    rows = []
    for booking in bookings_list:
        healer = by_id.get(booking.provider_user_id)
        patient = by_id.get(booking.client_user_id)
        rows.append(
            {
                "id": booking.id,
                "healer": healer.display_name() if healer else f"#{booking.provider_user_id}",
                "patient": patient.display_name() if patient else f"#{booking.client_user_id}",
                "session_label": _session_label(booking.session_minutes),
                "scheduled_for": _format_datetime(booking.scheduled_for),
                "amount": float(booking.amount_inr),
                "status": booking.status,
                "order_id": booking.razorpay_order_id,
                "can_mark_done": current_user.role == "healer" and _can_healer_mark_booking_done(booking),
            }
        )

    return render_page(title="My bookings", body=render_template_string(BOOKINGS_TMPL, rows=rows))


@bp.post("/payment/verify")
@login_required
def payment_verify():
    booking_id_raw = (request.form.get("booking_id") or "0").strip()
    order_id = (request.form.get("razorpay_order_id") or "").strip()
    payment_id = (request.form.get("razorpay_payment_id") or "").strip()
    signature = (request.form.get("razorpay_signature") or "").strip()

    try:
        booking_id = int(booking_id_raw)
    except ValueError:
        abort(400, "Invalid booking ID")

    booking = db.session.get(Booking, booking_id)
    if not booking:
        abort(404)

    if booking.client_user_id != current_user.id:
        abort(403)

    if not booking.razorpay_order_id:
        abort(400, "Booking has no Razorpay order")

    if not order_id or not payment_id or not signature:
        booking.status = Booking.STATUS_PAYMENT_FAILED
        db.session.commit()
        abort(400, "Missing payment verification fields")

    if order_id != booking.razorpay_order_id:
        booking.status = Booking.STATUS_PAYMENT_FAILED
        db.session.commit()
        abort(400, "Order ID mismatch")

    cfg = RazorpayConfig(
        key_id=os.getenv("RAZORPAY_KEY_ID", "").strip(),
        key_secret=os.getenv("RAZORPAY_KEY_SECRET", "").strip(),
        currency=current_app.config.get("CURRENCY", "INR"),
    )

    if not cfg.key_id or not cfg.key_secret:
        current_app.logger.error("Razorpay is not configured")
        abort(500, "Razorpay is not configured")

    if not verify_signature(order_id, payment_id, signature, cfg):
        booking.status = Booking.STATUS_PAYMENT_FAILED
        db.session.commit()
        abort(400, "Payment verification failed")

    booking.razorpay_payment_id = payment_id
    booking.razorpay_signature = signature
    booking.status = Booking.STATUS_PAID

    try:
        _enqueue_payout_task(booking_id=booking.id)
        booking.payout_status = "queued"
        flash(f"Payment verified. Payout queued for booking #{booking.id}.", "success")
    except Exception as exc:
        booking.payout_status = "pending"
        current_app.logger.exception("Failed to enqueue payout for booking_id=%s", booking.id)
        flash(f"Payment verified, but payout queueing failed: {exc}", "warning")

    db.session.commit()

    _track_event(
        "booking_paid",
        booking_id=booking.id,
        provider_user_id=booking.provider_user_id,
        client_user_id=booking.client_user_id,
        amount_inr=str(booking.amount_inr),
    )

    return redirect(url_for("web.bookings"))

def _enqueue_payout_task(*, booking_id: int) -> None:
    cfg = current_app.config
    required = ["GCP_PROJECT_ID", "GCP_LOCATION", "CLOUD_TASKS_QUEUE", "TASKS_TARGET_URL", "TASKS_SHARED_SECRET"]
    if any(not cfg.get(key) for key in required):
        raise RuntimeError(f"Missing Cloud Tasks config keys: {required}")

    enqueue_http_task(
        project_id=cfg["GCP_PROJECT_ID"],
        location=cfg["GCP_LOCATION"],
        queue=cfg["CLOUD_TASKS_QUEUE"],
        url=cfg["TASKS_TARGET_URL"],
        payload={"booking_id": booking_id},
        shared_secret=cfg["TASKS_SHARED_SECRET"],
    )
