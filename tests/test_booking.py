from datetime import timedelta

import pytest
from django.core import mail

from booking import services
from booking.models import Appointment
from booking.notifications import send_due_reminders
from tests.conftest import NOW, local

CUSTOMER = dict(customer_name="Sana", customer_phone="0300 1112223", customer_email="sana@example.com")


def book(service, start, staff=None, **extra):
    return services.book(service=service, start=start, staff=staff, now=NOW, **(CUSTOMER | extra))


def test_book_with_a_chosen_staff_member(haircut, ayesha):
    a = book(haircut, local(2027, 1, 4, 10), ayesha)
    assert a.staff == ayesha and a.status == "booked"
    assert a.end == local(2027, 1, 4, 11) and a.price == 2500
    assert len(a.token) > 15


def test_same_slot_cannot_be_booked_twice(haircut, ayesha):
    book(haircut, local(2027, 1, 4, 10), ayesha)
    with pytest.raises(services.SlotTaken):
        book(haircut, local(2027, 1, 4, 10, 30), ayesha)  # overlaps
    assert Appointment.objects.count() == 1


def test_times_that_are_not_offered_are_rejected(haircut, ayesha):
    with pytest.raises(services.SlotTaken):
        book(haircut, local(2027, 1, 4, 12, 30), ayesha)  # would run into lunch
    with pytest.raises(services.SlotTaken):
        book(haircut, local(2027, 1, 4, 10, 5), ayesha)   # not on the 15-minute grid
    with pytest.raises(services.SlotTaken):
        book(haircut, local(2027, 1, 4, 8, 30), ayesha)   # inside the 60-minute notice


def test_anyone_goes_to_whoever_is_free(haircut, ayesha, hira):
    first = book(haircut, local(2027, 1, 4, 10))
    second = book(haircut, local(2027, 1, 4, 10))
    assert {first.staff, second.staff} == {ayesha, hira}
    with pytest.raises(services.SlotTaken):
        book(haircut, local(2027, 1, 4, 10))


def test_anyone_spreads_work_to_the_least_busy(haircut, ayesha, hira):
    book(haircut, local(2027, 1, 4, 10), ayesha)
    book(haircut, local(2027, 1, 4, 11), ayesha)
    assert book(haircut, local(2027, 1, 4, 15)).staff == hira


def test_booking_sends_confirmation(haircut, ayesha, django_capture_on_commit_callbacks, caplog):
    caplog.set_level("INFO")
    with django_capture_on_commit_callbacks(execute=True):
        a = book(haircut, local(2027, 1, 4, 10), ayesha)
    assert len(mail.outbox) == 1
    assert "Booking confirmed" in mail.outbox[0].subject
    assert a.token in mail.outbox[0].body
    assert "SMS to 0300 1112223" in caplog.text and "is booked for Mon 4 Jan at 10:00 AM" in caplog.text


def test_failed_sms_does_not_lose_the_booking(haircut, ayesha, django_capture_on_commit_callbacks,
                                              monkeypatch):
    def broken(*args):
        raise ConnectionError("gateway down")
    monkeypatch.setattr("booking.notifications.send_sms", broken)
    with django_capture_on_commit_callbacks(execute=True):
        book(haircut, local(2027, 1, 4, 10), ayesha)
    assert Appointment.objects.count() == 1 and len(mail.outbox) == 1


def test_customer_can_cancel_before_the_cutoff(haircut, ayesha, django_capture_on_commit_callbacks):
    a = book(haircut, local(2027, 1, 4, 15), ayesha)
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel(a, by_customer=True, now=local(2027, 1, 4, 11, 59))
    a.refresh_from_db()
    assert a.status == "cancelled" and a.cancelled_at is not None
    assert "cancelled" in mail.outbox[-1].subject
    # The time is free again.
    assert book(haircut, local(2027, 1, 4, 15), ayesha).status == "booked"


def test_customer_cannot_cancel_after_the_cutoff(haircut, ayesha):
    a = book(haircut, local(2027, 1, 4, 15), ayesha)
    with pytest.raises(services.CannotCancel, match="call us"):
        services.cancel(a, by_customer=True, now=local(2027, 1, 4, 12, 1))
    services.cancel(a, by_customer=False)  # staff still can
    with pytest.raises(services.CannotCancel):
        services.cancel(a, by_customer=False)


def test_staff_status_changes(haircut, ayesha):
    a = book(haircut, local(2027, 1, 4, 10), ayesha)
    services.set_status(a, "completed")
    assert Appointment.objects.get(pk=a.pk).status == "completed"
    with pytest.raises(ValueError):
        services.set_status(a, "deleted")


def test_reminders_are_sent_once_and_only_when_due(haircut, ayesha, hira):
    tomorrow = book(haircut, local(2027, 1, 5, 10), ayesha)
    next_week = book(haircut, local(2027, 1, 11, 10), ayesha)
    cancelled = book(haircut, local(2027, 1, 5, 10), hira)
    services.cancel(cancelled, by_customer=False)
    mail.outbox.clear()

    now = local(2027, 1, 4, 10, 30)  # 23.5 hours before tomorrow's appointment
    assert send_due_reminders(now) == 1
    assert send_due_reminders(now + timedelta(minutes=5)) == 0
    assert len(mail.outbox) == 1 and "Reminder" in mail.outbox[0].subject
    tomorrow.refresh_from_db()
    next_week.refresh_from_db()
    assert tomorrow.reminder_sent_at == now and next_week.reminder_sent_at is None


def test_no_reminder_right_after_a_last_minute_booking(haircut, ayesha):
    # Booked this morning for this afternoon: the confirmation was just sent, so a "reminder"
    # minutes later would only be noise.
    today = book(haircut, local(2027, 1, 4, 15), ayesha)
    Appointment.objects.filter(pk=today.pk).update(created_at=NOW)
    mail.outbox.clear()
    assert send_due_reminders(NOW + timedelta(minutes=5)) == 0
    assert mail.outbox == []
