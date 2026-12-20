"""Works out which start times can be booked.

A start time is free for a staff member when the whole service fits inside one of their working
blocks for that weekday, it doesn't overlap a booked appointment or time off, and it respects the
business's minimum notice and booking window.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from booking.models import Appointment, Business, Service, StaffMember, TimeOff


@dataclass
class Slot:
    start: datetime
    staff_ids: list[int] = field(default_factory=list)


def bookable_dates(business: Business, today: date | None = None) -> list[date]:
    today = today or timezone.localdate()
    return [today + timedelta(days=i) for i in range(business.booking_window_days + 1)]


def staff_for(service: Service, staff: StaffMember | None = None) -> list[StaffMember]:
    qs = service.staff.filter(active=True)
    if staff is not None:
        qs = qs.filter(pk=staff.pk)
    return list(qs.prefetch_related("hours"))


def _aware(day: date, t: time) -> datetime:
    return timezone.make_aware(datetime.combine(day, t), timezone.get_current_timezone())


def free_slots(service: Service, day: date, staff: StaffMember | None = None,
               now: datetime | None = None) -> list[Slot]:
    """Free start times on `day` for `service`, with which staff members can take each one."""
    business = Business.get()
    now = now or timezone.now()
    today = timezone.localdate(now)
    if not service.active or day < today or day > today + timedelta(days=business.booking_window_days):
        return []

    people = staff_for(service, staff)
    if not people:
        return []
    earliest = now + timedelta(minutes=business.min_notice_minutes)
    day_start = _aware(day, time.min)
    day_end = day_start + timedelta(days=1)

    busy: dict[int, list[tuple[datetime, datetime]]] = defaultdict(list)
    ids = [p.pk for p in people]
    for staff_id, start, end in (Appointment.objects.active().overlapping(day_start, day_end)
                                 .filter(staff_id__in=ids).values_list("staff_id", "start", "end")):
        busy[staff_id].append((start, end))
    for staff_id, start, end in (TimeOff.objects.filter(staff_id__in=ids, start__lt=day_end,
                                                        end__gt=day_start)
                                 .values_list("staff_id", "start", "end")):
        busy[staff_id].append((start, end))

    step = timedelta(minutes=business.slot_minutes)
    length = service.duration
    slots: dict[datetime, Slot] = {}
    for person in people:
        for block in person.hours.all():
            if block.weekday != day.weekday():
                continue
            block_end = _aware(day, block.end)
            t = _aware(day, block.start)
            while t + length <= block_end:
                if t >= earliest and not any(s < t + length and e > t for s, e in busy[person.pk]):
                    slots.setdefault(t, Slot(t)).staff_ids.append(person.pk)
                t += step
    return [slots[k] for k in sorted(slots)]


def is_free(service: Service, staff: StaffMember, start: datetime, now: datetime | None = None) -> bool:
    day = timezone.localdate(start)
    return any(slot.start == start for slot in free_slots(service, day, staff, now))


def working_days(service: Service, staff: StaffMember | None = None) -> set[int]:
    """Weekdays on which someone who offers the service works (to grey out closed days)."""
    return {block.weekday for person in staff_for(service, staff) for block in person.hours.all()}
