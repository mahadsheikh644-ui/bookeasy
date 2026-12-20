from datetime import date, datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from booking import services
from booking.availability import bookable_dates, free_slots, working_days
from booking.forms import BookingForm
from booking.models import Appointment, Business, Service, StaffMember

DATES_SHOWN = 14


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _parse_start(value: str | None) -> datetime | None:
    try:
        start = datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
    if start is not None and timezone.is_naive(start):
        start = timezone.make_aware(start)
    return start


def _redirect(request, url):
    """Full redirect for normal requests; HTMX needs a header instead of a 302."""
    if request.headers.get("HX-Request"):
        response = HttpResponse()
        response["HX-Redirect"] = url
        return response
    return redirect(url)


def book(request):
    """The whole booking flow on one page. Each choice is a query parameter
    (?service=&staff=&date=&start=), so the page works without JavaScript, links can be shared,
    and the back button works. HTMX swaps just the booking panel for a smooth feel."""
    business = Business.get()
    ctx = {"services": Service.objects.filter(active=True)}

    service = None
    if request.GET.get("service", "").isdigit():
        service = Service.objects.filter(pk=request.GET["service"], active=True).first()
    if service is None:
        return render(request, "booking/book.html", ctx)
    ctx["service"] = service
    ctx["staff_options"] = list(service.staff.filter(active=True))

    staff_param = request.GET.get("staff", "")
    staff = None
    if staff_param.isdigit():
        staff = next((s for s in ctx["staff_options"] if s.pk == int(staff_param)), None)
        if staff is None:
            return render(request, "booking/book.html", ctx)
    elif staff_param != "any":
        return render(request, "booking/book.html", ctx)
    ctx.update(staff=staff, staff_param=staff_param)

    open_days = working_days(service, staff)
    dates = [d for d in bookable_dates(business)][:DATES_SHOWN]
    ctx["dates"] = [(d, d.weekday() in open_days) for d in dates]
    day = _parse_date(request.GET.get("date"))
    if day is None or day not in dates:
        day = next((d for d, is_open in ctx["dates"] if is_open and free_slots(service, d, staff)),
                   dates[0])
    ctx["day"] = day
    ctx["slots"] = free_slots(service, day, staff)

    start = _parse_start(request.GET.get("start"))
    if start is not None:
        if any(slot.start == start for slot in ctx["slots"]):
            ctx["start"] = start
            ctx["form"] = BookingForm(request.POST or None)
        else:
            ctx["slot_error"] = "That time is no longer available. Please pick another."

    if request.method == "POST" and "start" in ctx:
        form = ctx["form"]
        if form.is_valid():
            data = {k: v for k, v in form.cleaned_data.items() if k != "website"}
            try:
                appointment = services.book(service=service, start=start, staff=staff, **data)
            except services.SlotTaken as exc:
                ctx.pop("start")
                ctx["slot_error"] = str(exc)
                ctx["slots"] = free_slots(service, day, staff)
            else:
                return _redirect(request, appointment.get_absolute_url() + "?new=1")
    return render(request, "booking/book.html", ctx)


def manage(request, token):
    appointment = get_object_or_404(Appointment.objects.select_related("service", "staff"), token=token)
    return render(request, "booking/manage.html", {
        "appointment": appointment,
        "is_new": request.GET.get("new") == "1",
        "can_cancel": appointment.can_cancel_online(),
    })


@require_POST
def cancel(request, token):
    appointment = get_object_or_404(Appointment, token=token)
    try:
        services.cancel(appointment, by_customer=True)
        messages.success(request, "Your appointment has been cancelled. We've sent you a confirmation.")
    except services.CannotCancel as exc:
        messages.error(request, str(exc))
    return redirect("manage", token=token)


@login_required
def dashboard(request):
    today = timezone.localdate()
    day = _parse_date(request.GET.get("date")) or today
    staff_list = list(StaffMember.objects.filter(active=True))
    staff_id = request.GET.get("staff", "")

    appointments = (Appointment.objects.filter(start__date=day)
                    .select_related("service", "staff").order_by("start"))
    if staff_id.isdigit():
        appointments = appointments.filter(staff_id=int(staff_id))

    day_qs = Appointment.objects.filter(start__date=day)
    month_start = today.replace(day=1)
    month = Appointment.objects.filter(start__date__gte=month_start, start__date__lte=today)
    month_counts = month.aggregate(
        done=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)),
        no_show=Count("pk", filter=Q(status=Appointment.Status.NO_SHOW)),
    )
    finished = month_counts["done"] + month_counts["no_show"]
    stats = {
        "bookings": day_qs.active().count(),
        "revenue": day_qs.filter(status__in=[Appointment.Status.BOOKED, Appointment.Status.COMPLETED])
                         .aggregate(s=Sum("price"))["s"] or 0,
        "next_7_days": Appointment.objects.filter(
            status=Appointment.Status.BOOKED, start__gte=timezone.now(),
            start__date__lt=today + timedelta(days=7)).count(),
        "no_show_rate": round(100 * month_counts["no_show"] / finished) if finished else 0,
    }
    return render(request, "booking/dashboard.html", {
        "day": day, "today": today,
        "prev_day": day - timedelta(days=1), "next_day": day + timedelta(days=1),
        "appointments": appointments, "staff_list": staff_list, "staff_id": staff_id,
        "stats": stats, "statuses": Appointment.Status,
    })


@login_required
@require_POST
def set_status(request, pk):
    appointment = get_object_or_404(Appointment.objects.select_related("service", "staff"), pk=pk)
    status = request.POST.get("status", "")
    if appointment.status == Appointment.Status.CANCELLED:
        return HttpResponse("Cancelled appointments can't be changed.", status=409)
    try:
        services.set_status(appointment, status)
    except (ValueError, services.CannotCancel) as exc:
        return HttpResponse(str(exc), status=400)
    if request.headers.get("HX-Request"):
        return render(request, "booking/partials/appointment_row.html",
                      {"a": appointment, "statuses": Appointment.Status})
    return redirect(reverse("dashboard") + f"?date={timezone.localdate(appointment.start)}")


def health(request):
    return HttpResponse("ok")


