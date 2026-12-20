"""Confirmation, cancellation and reminder messages by email and SMS."""

import base64
import json
import logging
import urllib.parse
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F, Q
from django.utils import timezone

from booking.models import Appointment, Business

log = logging.getLogger("booking.notifications")


# ---------- SMS ----------

def send_sms(to: str, body: str) -> None:
    if settings.SMS_BACKEND == "twilio":
        _send_twilio(to, body)
    else:
        log.info("SMS to %s: %s", to, body)


def _send_twilio(to: str, body: str) -> None:
    sid, token = settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    data = urllib.parse.urlencode({"To": to, "From": settings.TWILIO_FROM_NUMBER, "Body": body})
    request = urllib.request.Request(url, data=data.encode(), method="POST")
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    request.add_header("Authorization", f"Basic {auth}")
    with urllib.request.urlopen(request, timeout=15) as response:
        log.info("SMS sent to %s: %s", to, json.load(response).get("sid"))


# ---------- messages ----------

def _when(appointment: Appointment) -> str:
    return timezone.localtime(appointment.start).strftime("%a %d %b at %I:%M %p").replace(" 0", " ")


def _link(appointment: Appointment) -> str:
    return settings.SITE_URL + appointment.get_absolute_url()


def _send(appointment: Appointment, subject: str, text: str) -> None:
    """Send by SMS and, if we have an address, email. A failure is logged, never raised:
    a broken SMS gateway must not stop a booking from being saved."""
    business = Business.get()
    try:
        send_sms(appointment.customer_phone, f"{business.name}: {text}")
    except Exception:
        log.exception("SMS to %s failed", appointment.customer_phone)
    if appointment.customer_email:
        body = (f"Hi {appointment.customer_name},\n\n{text}\n\n"
                f"{business.name}\n{business.address}\n{business.phone}")
        try:
            send_mail(f"{subject} - {business.name}", body, None, [appointment.customer_email])
        except Exception:
            log.exception("Email to %s failed", appointment.customer_email)


def notify_booked(appointment: Appointment) -> None:
    _send(appointment, "Booking confirmed",
          f"Your {appointment.service} with {appointment.staff} is booked for {_when(appointment)}. "
          f"View or cancel: {_link(appointment)}")


def notify_cancelled(appointment: Appointment) -> None:
    _send(appointment, "Booking cancelled",
          f"Your {appointment.service} on {_when(appointment)} has been cancelled. "
          f"Book again any time: {settings.SITE_URL}/book/")


def notify_reminder(appointment: Appointment) -> None:
    _send(appointment, "Reminder",
          f"Reminder: {appointment.service} with {appointment.staff} on {_when(appointment)}. "
          f"Can't make it? Cancel here: {_link(appointment)}")


def send_due_reminders(now=None) -> int:
    """Send reminders for booked appointments starting within the reminder window. Safe to run
    as often as you like and from several workers: each reminder is claimed before sending."""
    now = now or timezone.now()
    window = timedelta(hours=Business.get().reminder_hours)
    due = Appointment.objects.filter(
        status=Appointment.Status.BOOKED, reminder_sent_at__isnull=True,
        start__gt=now, start__lte=now + window,
        # Booked inside the reminder window: the confirmation is recent enough, so no reminder.
        created_at__lt=F("start") - window,
    )
    sent = 0
    for appointment in due.select_related("service", "staff"):
        # Claim it: only one worker's update matches while reminder_sent_at is still empty.
        claimed = Appointment.objects.filter(
            Q(pk=appointment.pk) & Q(reminder_sent_at__isnull=True)
        ).update(reminder_sent_at=now)
        if claimed:
            notify_reminder(appointment)
            sent += 1
    return sent
