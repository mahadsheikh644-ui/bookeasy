from datetime import datetime, time

import pytest
from django.utils import timezone

from booking.models import Business, Service, StaffMember, WorkingHours


def local(y, m, d, hh=0, mm=0):
    return timezone.make_aware(datetime(y, m, d, hh, mm))


# Monday 4 January 2027, 8 am: a fixed "now" so tests don't depend on the real clock.
NOW = local(2027, 1, 4, 8, 0)


@pytest.fixture
def business(db):
    b = Business.get()
    b.name, b.slot_minutes, b.min_notice_minutes = "Test Salon", 15, 60
    b.booking_window_days, b.cancel_cutoff_hours, b.reminder_hours = 30, 3, 24
    b.save()
    return b


@pytest.fixture
def haircut(business):
    return Service.objects.create(name="Haircut", duration_minutes=60, price=2500)


def make_staff(name, services, days=range(7), blocks=((10, 13), (14, 18))):
    person = StaffMember.objects.create(name=name)
    person.services.set(services)
    for weekday in days:
        for start, end in blocks:
            WorkingHours.objects.create(staff=person, weekday=weekday, start=time(start), end=time(end))
    return person


@pytest.fixture
def ayesha(haircut):
    return make_staff("Ayesha", [haircut])


@pytest.fixture
def hira(haircut):
    return make_staff("Hira", [haircut])
