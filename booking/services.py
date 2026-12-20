"""Booking and cancelling, with the rules that keep two people out of the same slot."""

from datetime import datetime

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from booking import notifications
from booking.availability import is_free, staff_for
from booking.models import Appointment, Service, StaffMember


class SlotTaken(Exception):
    """Someone else booked this time first (or it is no longer bookable)."""


class CannotCancel(Exception):
    pass


def book(*, service: Service, start: datetime, staff: StaffMember | None, customer_name: str,
         customer_phone: str, customer_email: str = "", notes: str = "",
         now: datetime | None = None) -> Appointment:
    """Book `start` with `staff`, or with whoever is free if `staff` is None.

    The check and the insert run in one transaction with the staff member's row locked
    (PostgreSQL) or the database write-locked (SQLite), so two customers clicking the same
    slot at the same moment can't both get it.
    """
    with transaction.atomic():
        candidates = staff_for(service, staff)
        if staff is None:
            # Spread work fairly: whoever has the fewest bookings that day goes first.
            day = timezone.localdate(start)
            counts = dict(StaffMember.objects.filter(pk__in=[c.pk for c in candidates]).annotate(
                n=Count("appointments", filter=Q(appointments__start__date=day)
                        & ~Q(appointments__status=Appointment.Status.CANCELLED))
            ).values_list("pk", "n"))
            candidates.sort(key=lambda c: (counts.get(c.pk, 0), c.order, c.pk))
        for person in candidates:
            list(StaffMember.objects.select_for_update().filter(pk=person.pk))  # lock
            if is_free(service, person, start, now):
                appointment = Appointment.objects.create(
                    service=service, staff=person, start=start, end=start + service.duration,
                    price=service.price, customer_name=customer_name.strip(),
                    customer_phone=customer_phone.strip(), customer_email=customer_email.strip(),
                    notes=notes.strip(),
                )
                transaction.on_commit(lambda: notifications.notify_booked(appointment))
                return appointment
    raise SlotTaken("Sorry, that time was just taken. Please pick another.")


def cancel(appointment: Appointment, *, by_customer: bool, now: datetime | None = None) -> None:
    if appointment.status != Appointment.Status.BOOKED:
        raise CannotCancel("This appointment is not active.")
    if by_customer and not appointment.can_cancel_online(now):
        raise CannotCancel("It's too close to the appointment to cancel online. Please call us.")
    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_at = now or timezone.now()
    appointment.save(update_fields=["status", "cancelled_at"])
    transaction.on_commit(lambda: notifications.notify_cancelled(appointment))


def set_status(appointment: Appointment, status: str) -> None:
    """Staff marking an appointment completed, no-show, or back to booked."""
    if status == Appointment.Status.CANCELLED:
        cancel(appointment, by_customer=False)
        return
    if status not in (Appointment.Status.BOOKED, Appointment.Status.COMPLETED,
                      Appointment.Status.NO_SHOW):
        raise ValueError(f"Unknown status {status!r}")
    appointment.status = status
    appointment.save(update_fields=["status"])
