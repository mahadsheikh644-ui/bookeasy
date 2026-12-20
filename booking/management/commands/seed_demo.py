"""Fill an empty database with a made-up salon, so the app can be shown straight away."""

import random
from datetime import time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from booking.availability import free_slots
from booking.models import Appointment, Business, Service, StaffMember, WorkingHours

SERVICES = [
    ("Haircut & blow-dry", "Wash, cut and styling", 45, 2500),
    ("Kids haircut", "Under 12", 30, 1200),
    ("Hair colour (full)", "Includes toner and blow-dry", 120, 9000),
    ("Highlights", "Foils, half head", 90, 7500),
    ("Keratin treatment", "Smooth, frizz-free hair for months", 150, 18000),
    ("Classic facial", "Cleanse, scrub, mask", 60, 4000),
    ("Manicure", "Shape, cuticles and polish", 40, 1800),
    ("Pedicure", "Soak, scrub and polish", 50, 2200),
    ("Bridal makeup trial", "Includes hairstyling", 90, 12000),
]

STAFF = [
    ("Ayesha", "Senior stylist", ["Haircut & blow-dry", "Kids haircut", "Hair colour (full)",
                                  "Highlights", "Keratin treatment"]),
    ("Hira", "Colour specialist", ["Haircut & blow-dry", "Hair colour (full)", "Highlights",
                                   "Bridal makeup trial"]),
    ("Zara", "Beautician", ["Classic facial", "Manicure", "Pedicure", "Bridal makeup trial"]),
]

NAMES = ["Fatima Khan", "Sana Malik", "Maryam Ali", "Amna Siddiqui", "Mahnoor Raza",
         "Iqra Butt", "Hania Sheikh", "Zainab Qureshi", "Rabia Akhtar", "Komal Javed"]


class Command(BaseCommand):
    help = "Create a demo salon with services, staff, hours and some bookings (only if empty)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Add the demo data even if services already exist.")

    @transaction.atomic
    def handle(self, *args, force=False, **options):
        if Service.objects.exists() and not force:
            self.stdout.write("Services already exist; skipping demo data (use --force to add anyway).")
            return

        b = Business.get()
        b.name, b.tagline = "Glow Hair & Beauty", "Salon · DHA Phase 5, Lahore"
        b.phone, b.address = "0300 7654321", "12-C Commercial Area, DHA Phase 5, Lahore"
        b.color = "#be185d"
        b.save()

        services = {}
        for i, (name, desc, minutes, price) in enumerate(SERVICES):
            services[name] = Service.objects.create(name=name, description=desc,
                                                    duration_minutes=minutes, price=price, order=i)
        for i, (name, title, offered) in enumerate(STAFF):
            person = StaffMember.objects.create(name=name, title=title, order=i)
            person.services.set([services[s] for s in offered])
            off_day = 0 if i != 2 else 1  # Mondays off (Zara: Tuesdays)
            for weekday in range(7):
                if weekday == off_day:
                    continue
                # Lunch break 2-3 pm; shorter Sunday.
                if weekday == 6:
                    WorkingHours.objects.create(staff=person, weekday=weekday, start=time(12), end=time(18))
                else:
                    WorkingHours.objects.create(staff=person, weekday=weekday, start=time(11), end=time(14))
                    WorkingHours.objects.create(staff=person, weekday=weekday, start=time(15), end=time(20))

        # Fill roughly a third of the next week's slots, and give the past week some history.
        rng = random.Random(7)
        now = timezone.now()
        created = 0
        for offset in range(-7, 8):
            day = timezone.localdate() + timedelta(days=offset)
            for service in rng.sample(list(services.values()), 5):
                past = offset < 0
                slots = free_slots(service, day, now=now - timedelta(days=9) if past else now)
                if not slots or rng.random() < 0.3:
                    continue
                slot = rng.choice(slots)
                status = Appointment.Status.BOOKED
                if past:
                    status = rng.choices([Appointment.Status.COMPLETED, Appointment.Status.NO_SHOW,
                                          Appointment.Status.CANCELLED], [8, 1, 1])[0]
                name = rng.choice(NAMES)
                Appointment.objects.create(
                    service=service, staff_id=slot.staff_ids[0], start=slot.start,
                    end=slot.start + service.duration, price=service.price, status=status,
                    customer_name=name, customer_phone=f"0300 {rng.randint(1000000, 9999999)}",
                    reminder_sent_at=now if past else None,
                )
                created += 1
        self.stdout.write(self.style.SUCCESS(
            f"Demo salon created: {len(services)} services, {len(STAFF)} staff, {created} appointments."))
