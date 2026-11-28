"""Django Admin registration for Booking, JobPost, and JobRequest."""

from django.contrib import admin

from .models import Booking, JobPost, JobRequest


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    """Admin configuration for service bookings."""

    list_display = ("id", "client", "technician", "service_date", "time_slot", "status", "created_at")
    list_filter = ("status", "service_date", "time_slot")
    search_fields = ("client__username", "technician__user__username", "service_address", "issue_description")


@admin.register(JobPost)
class JobPostAdmin(admin.ModelAdmin):
    """Admin configuration for map-pinned Client job posts."""

    list_display = ("id", "title", "client", "category", "barangay", "workforce_needed", "is_locked", "status")
    list_filter = ("status", "is_locked", "category", "barangay")
    search_fields = ("title", "description", "address", "client__username")


@admin.register(JobRequest)
class JobRequestAdmin(admin.ModelAdmin):
    """Admin configuration for Service Provider job requests."""

    list_display = ("id", "job", "provider", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("job__title", "provider__username", "message")
