from datetime import date, timedelta

from booking.availability import free_slots, working_days
from booking.models import Appointment, Service, TimeOff
from tests.conftest import NOW, local, make_staff

MONDAY = date(2027, 1, 4)


def times(slots):
    return [s.start.strftime("%H:%M") for s in slots]


def appointment(service, staff, start, status=Appointment.Status.BOOKED):
    return Appointment.objects.create(
        service=service, staff=staff, start=start, end=start + service.duration, price=1,
        customer_name="X", customer_phone="0300 0000000", status=status)


def test_slots_fit_inside_working_blocks(haircut, ayesha):
    slots = times(free_slots(haircut, MONDAY, now=NOW))
    # 10-13 block: last 60-minute start is 12:00. Nothing runs into the 13-14 lunch break.
    assert slots[:3] == ["10:00", "10:15", "10:30"]
    assert "12:00" in slots and "12:15" not in slots and "13:00" not in slots
    assert slots[-1] == "17:00"
    assert len(slots) == 9 + 13  # 10:00-12:00 and 14:00-17:00 every 15 minutes


def test_booked_appointment_blocks_overlapping_starts(haircut, ayesha):
    appointment(haircut, ayesha, local(2027, 1, 4, 10, 30))  # 10:30-11:30
    slots = times(free_slots(haircut, MONDAY, now=NOW))
    assert "10:00" not in slots and "11:15" not in slots
    assert "11:30" in slots  # starts exactly when the other ends


def test_cancelled_appointment_frees_the_time(haircut, ayesha):
    appointment(haircut, ayesha, local(2027, 1, 4, 10, 30), Appointment.Status.CANCELLED)
    assert "10:30" in times(free_slots(haircut, MONDAY, now=NOW))


def test_time_off_blocks(haircut, ayesha):
    TimeOff.objects.create(staff=ayesha, start=local(2027, 1, 4, 14), end=local(2027, 1, 4, 23))
    slots = times(free_slots(haircut, MONDAY, now=NOW))
    assert slots[-1] == "12:00"


def test_minimum_notice(haircut, ayesha):
    slots = times(free_slots(haircut, MONDAY, now=local(2027, 1, 4, 10, 20)))
    assert slots[0] == "11:30"  # 10:20 + 60 minutes notice = 11:20, next step 11:30


def test_past_and_beyond_window_days_have_no_slots(haircut, ayesha):
    assert free_slots(haircut, MONDAY - timedelta(days=1), now=NOW) == []
    assert free_slots(haircut, MONDAY + timedelta(days=31), now=NOW) == []
    assert free_slots(haircut, MONDAY + timedelta(days=30), now=NOW) != []


def test_days_off(haircut):
    make_staff("Weekdays only", [haircut], days=range(5))
    sunday = MONDAY + timedelta(days=6)
    assert free_slots(haircut, sunday, now=NOW) == []
    assert working_days(haircut) == {0, 1, 2, 3, 4}


def test_anyone_available_combines_staff(haircut, ayesha, hira):
    appointment(haircut, ayesha, local(2027, 1, 4, 10, 0))
    slots = free_slots(haircut, MONDAY, now=NOW)
    first = slots[0]
    assert first.start == local(2027, 1, 4, 10, 0) and first.staff_ids == [hira.pk]
    later = next(s for s in slots if s.start == local(2027, 1, 4, 14, 0))
    assert sorted(later.staff_ids) == sorted([ayesha.pk, hira.pk])


def test_only_staff_who_offer_the_service(haircut, ayesha):
    facial = Service.objects.create(name="Facial", duration_minutes=30, price=1000)
    assert free_slots(facial, MONDAY, now=NOW) == []
    assert free_slots(haircut, MONDAY, staff=ayesha, now=NOW) != []


def test_inactive_service_or_staff(haircut, ayesha):
    ayesha.active = False
    ayesha.save()
    assert free_slots(haircut, MONDAY, now=NOW) == []
    ayesha.active = True
    ayesha.save()
    haircut.active = False
    haircut.save()
    assert free_slots(haircut, MONDAY, now=NOW) == []


def test_slot_step_follows_business_setting(business, haircut, ayesha):
    business.slot_minutes = 30
    business.save()
    assert times(free_slots(haircut, MONDAY, now=NOW))[:3] == ["10:00", "10:30", "11:00"]
