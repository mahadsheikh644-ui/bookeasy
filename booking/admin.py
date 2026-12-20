from django.contrib import admin

from booking.models import Appointment, Business, Service, StaffMember, TimeOff, WorkingHours


@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    fieldsets = [
        (None, {"fields": ["name", "tagline", "phone", "address", "color"]}),
        ("Booking rules", {"fields": ["slot_minutes", "booking_window_days", "min_notice_minutes",
                                      "cancel_cutoff_hours", "reminder_hours"]}),
    ]

    def has_add_permission(self, request):
        return not Business.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ["name", "duration_minutes", "price", "active", "order"]
    list_editable = ["price", "active", "order"]


class WorkingHoursInline(admin.TabularInline):
    model = WorkingHours
    extra = 1


class TimeOffInline(admin.TabularInline):
    model = TimeOff
    extra = 0


@admin.register(StaffMember)
class StaffMemberAdmin(admin.ModelAdmin):
    list_display = ["name", "title", "active", "order"]
    list_editable = ["active", "order"]
    filter_horizontal = ["services"]
    inlines = [WorkingHoursInline, TimeOffInline]


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ["start", "customer_name", "customer_phone", "service", "staff", "status", "price"]
    list_filter = ["status", "staff", "service"]
    search_fields = ["customer_name", "customer_phone", "customer_email"]
    date_hierarchy = "start"
    readonly_fields = ["token", "created_at", "cancelled_at", "reminder_sent_at"]
