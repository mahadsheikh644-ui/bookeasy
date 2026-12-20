import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Business(models.Model):
    """Settings for the business. There is exactly one row; edit it in the admin."""

    name = models.CharField(max_length=120, default="My Salon")
    tagline = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=255, blank=True)
    color = models.CharField(max_length=7, default="#7c3aed", help_text="Brand color, e.g. #7c3aed")
    slot_minutes = models.PositiveIntegerField(
        default=15, validators=[MinValueValidator(5)],
        help_text="Start times are offered every this many minutes.")
    booking_window_days = models.PositiveIntegerField(
        default=30, help_text="How far ahead customers can book.")
    min_notice_minutes = models.PositiveIntegerField(
        default=60, help_text="Earliest booking: this many minutes from now.")
    cancel_cutoff_hours = models.PositiveIntegerField(
        default=3, help_text="Customers can cancel online until this many hours before.")
    reminder_hours = models.PositiveIntegerField(
        default=24, help_text="Send the reminder this many hours before the appointment.")

    class Meta:
        verbose_name_plural = "business settings"

    def __str__(self):
        return self.name

    @classmethod
    def get(cls) -> "Business":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def save(self, *args, **kwargs):
        self.pk = 1  # only ever one row
        super().save(*args, **kwargs)


class Service(models.Model):
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    duration_minutes = models.PositiveIntegerField(validators=[MinValueValidator(5)])
    price = models.DecimalField(max_digits=10, decimal_places=0, help_text="In rupees")
    active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    @property
    def duration(self) -> timedelta:
        return timedelta(minutes=self.duration_minutes)


class StaffMember(models.Model):
    name = models.CharField(max_length=120)
    title = models.CharField(max_length=120, blank=True, help_text="e.g. Senior stylist")
    services = models.ManyToManyField(Service, related_name="staff")
    active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "staff member"

    def __str__(self):
        return self.name


class WorkingHours(models.Model):
    """One working block on a weekday. Add two blocks for a day with a lunch break."""

    WEEKDAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"),
                (4, "Friday"), (5, "Saturday"), (6, "Sunday")]

    staff = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="hours")
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    start = models.TimeField()
    end = models.TimeField()

    class Meta:
        ordering = ["weekday", "start"]
        verbose_name_plural = "working hours"

    def clean(self):
        if self.start >= self.end:
            raise ValidationError("End must be after start.")

    def __str__(self):
        return f"{self.get_weekday_display()} {self.start:%H:%M}-{self.end:%H:%M}"


class TimeOff(models.Model):
    """Holidays, sick days, a dentist appointment: the staff member can't be booked then."""

    staff = models.ForeignKey(StaffMember, on_delete=models.CASCADE, related_name="time_off")
    start = models.DateTimeField()
    end = models.DateTimeField()
    reason = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["start"]
        verbose_name_plural = "time off"

    def clean(self):
        if self.start and self.end and self.start >= self.end:
            raise ValidationError("End must be after start.")

    def __str__(self):
        return f"{self.staff}: {self.start:%d %b} - {self.end:%d %b}"


def new_token() -> str:
    return secrets.token_urlsafe(16)


class AppointmentQuerySet(models.QuerySet):
    def active(self):
        """Appointments that block time (cancelled ones free the slot)."""
        return self.exclude(status=Appointment.Status.CANCELLED)

    def overlapping(self, start, end):
        return self.filter(start__lt=end, end__gt=start)


class Appointment(models.Model):
    class Status(models.TextChoices):
        BOOKED = "booked", "Booked"
        COMPLETED = "completed", "Completed"
        NO_SHOW = "no_show", "No-show"
        CANCELLED = "cancelled", "Cancelled"

    service = models.ForeignKey(Service, on_delete=models.PROTECT)
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="appointments")
    start = models.DateTimeField(db_index=True)
    end = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOOKED)
    price = models.DecimalField(max_digits=10, decimal_places=0, help_text="Price when booked")

    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=30)
    customer_email = models.EmailField(blank=True)
    notes = models.CharField(max_length=500, blank=True)

    # Secret link for the customer to view or cancel without an account.
    token = models.CharField(max_length=32, unique=True, default=new_token, editable=False)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    objects = AppointmentQuerySet.as_manager()

    class Meta:
        ordering = ["start"]
        indexes = [models.Index(fields=["staff", "start"])]

    def __str__(self):
        local = timezone.localtime(self.start)
        return f"{self.customer_name}: {self.service} with {self.staff} on {local:%d %b %H:%M}"

    def get_absolute_url(self):
        return reverse("manage", args=[self.token])

    @property
    def is_upcoming(self) -> bool:
        return self.status == self.Status.BOOKED and self.start > timezone.now()

    def can_cancel_online(self, now=None) -> bool:
        now = now or timezone.now()
        cutoff = self.start - timedelta(hours=Business.get().cancel_cutoff_hours)
        return self.status == self.Status.BOOKED and now < cutoff
