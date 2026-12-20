"""Page tests run against the real clock, so they book a few days ahead."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from booking.availability import free_slots
from booking.models import Appointment, Service

URL = "/book/"


@pytest.fixture
def slot(haircut, ayesha):
    day = timezone.localdate() + timedelta(days=3)
    return free_slots(haircut, day)[0].start


def step_params(haircut, slot, staff="any"):
    return {"service": haircut.pk, "staff": staff, "date": timezone.localdate(slot).isoformat(),
            "start": timezone.localtime(slot).isoformat()}


DETAILS = {"customer_name": "Maryam", "customer_phone": "0321 5556667", "customer_email": ""}


def test_steps_appear_one_by_one(client, haircut, ayesha, slot):
    page = client.get(URL).content.decode()
    assert "Haircut" in page and "Who would you like?" not in page

    assert f'href="?service={haircut.pk}"' in page and "??" not in page  # links are well formed

    page = client.get(URL, {"service": haircut.pk}).content.decode()
    assert f'href="?service={haircut.pk}&amp;staff={ayesha.pk}"' in page
    assert "Who would you like?" in page and "Anyone available" in page and "Ayesha" in page
    assert "Pick a time" not in page

    page = client.get(URL, {"service": haircut.pk, "staff": ayesha.pk}).content.decode()
    assert "Pick a time" in page and "Your details" not in page

    params = step_params(haircut, slot, ayesha.pk)
    page = client.get(URL, params).content.decode()
    assert "Your details" in page and "Confirm booking" in page


def test_full_booking_flow(client, haircut, ayesha, slot):
    params = step_params(haircut, slot)
    query = "&".join(f"{k}={v}" for k, v in params.items()).replace("+", "%2B")
    response = client.post(f"{URL}?{query}", DETAILS)
    a = Appointment.objects.get()
    assert response.status_code == 302 and response["Location"] == f"/a/{a.token}/?new=1"
    assert a.customer_name == "Maryam" and a.start == slot and a.staff == ayesha

    page = client.get(response["Location"]).content.decode()
    assert "You're booked!" in page and "Cancel appointment" in page


def test_htmx_booking_redirects_with_a_header(client, haircut, ayesha, slot):
    query = "&".join(f"{k}={v}" for k, v in step_params(haircut, slot).items()).replace("+", "%2B")
    response = client.post(f"{URL}?{query}", DETAILS, headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert response["HX-Redirect"].startswith("/a/")


def test_form_errors_are_shown(client, haircut, ayesha, slot):
    query = "&".join(f"{k}={v}" for k, v in step_params(haircut, slot).items()).replace("+", "%2B")
    page = client.post(f"{URL}?{query}", DETAILS | {"customer_phone": "abc"}).content.decode()
    assert "valid phone number" in page
    page = client.post(f"{URL}?{query}", DETAILS | {"website": "spam"}).content.decode()
    assert Appointment.objects.count() == 0


def test_taken_slot_shows_a_message(client, haircut, ayesha, slot):
    query = "&".join(f"{k}={v}" for k, v in step_params(haircut, slot).items()).replace("+", "%2B")
    client.post(f"{URL}?{query}", DETAILS)
    page = client.get(f"{URL}?{query}").content.decode()
    assert "no longer available" in page and "Your details" not in page


def test_bad_parameters_fall_back_gracefully(client, haircut, ayesha):
    for params in ({"service": "999"}, {"service": "x"}, {"service": haircut.pk, "staff": "999"},
                   {"service": haircut.pk, "staff": "any", "date": "not-a-date", "start": "nope"}):
        assert client.get(URL, params).status_code == 200


def test_customer_cancels_from_their_link(client, haircut, ayesha, slot):
    query = "&".join(f"{k}={v}" for k, v in step_params(haircut, slot).items()).replace("+", "%2B")
    client.post(f"{URL}?{query}", DETAILS)
    a = Appointment.objects.get()
    response = client.post(reverse("cancel", args=[a.token]), follow=True)
    assert "has been cancelled" in response.content.decode()
    a.refresh_from_db()
    assert a.status == "cancelled"
    assert client.get("/a/wrong-token/").status_code == 404


@pytest.fixture
def staff_user(db):
    return User.objects.create_user("reception", password="test-pass-123")


def test_dashboard_needs_login(client):
    response = client.get(reverse("dashboard"))
    assert response.status_code == 302 and "/login/" in response["Location"]


def test_dashboard_lists_the_days_appointments(client, staff_user, haircut, ayesha, slot):
    a = Appointment.objects.create(service=haircut, staff=ayesha, start=slot, end=slot + haircut.duration,
                                   price=2500, customer_name="Komal", customer_phone="0300 1")
    client.force_login(staff_user)
    page = client.get(reverse("dashboard"), {"date": timezone.localdate(slot).isoformat()}).content.decode()
    assert "Komal" in page and "Rs 2,500" in page
    assert "Komal" not in client.get(reverse("dashboard")).content.decode()  # today

    response = client.post(reverse("set_status", args=[a.pk]), {"status": "completed"},
                           headers={"HX-Request": "true"})
    assert response.status_code == 200 and 'class="completed"' in response.content.decode()

    client.post(reverse("set_status", args=[a.pk]), {"status": "booked"})  # undo
    client.post(reverse("set_status", args=[a.pk]), {"status": "cancelled"})
    a.refresh_from_db()
    assert a.status == "cancelled"
    response = client.post(reverse("set_status", args=[a.pk]), {"status": "booked"})
    assert response.status_code == 409


def test_login_page_and_health(client, db):
    assert "Staff login" in client.get("/login/").content.decode()
    assert client.get("/health/").content == b"ok"


def test_seed_demo_runs_once(db):
    call_command("seed_demo")
    count = Service.objects.count()
    assert count == 9 and Appointment.objects.exists()
    call_command("seed_demo")
    assert Service.objects.count() == count
