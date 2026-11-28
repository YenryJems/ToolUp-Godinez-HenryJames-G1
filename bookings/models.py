"""Booking, map job post, and job request models for ToolUp."""

from django.conf import settings
from django.db import models

from config.constants import CEBU_CITY_BARANGAYS, TIME_SLOTS


class Booking(models.Model):
    """Scheduled service visit requested by a Client for a verified Service Provider."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="client_bookings",
    )
    technician = models.ForeignKey(
        "technicians.TechnicianProfile",
        on_delete=models.CASCADE,
        related_name="technician_bookings",
    )
    service_date = models.DateField()
    time_slot = models.CharField(max_length=20, choices=TIME_SLOTS)
    service_address = models.TextField()
    issue_description = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "bookings"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["technician", "service_date", "time_slot"],
                condition=models.Q(status__in=["PENDING", "ACCEPTED"]),
                name="unique_active_booking_slot",
            ),
        ]

    def __str__(self) -> str:
        return f"Booking #{self.pk} ({self.status}) - {self.service_date} {self.time_slot}"


class JobPost(models.Model):
    """Cebu City map-pinned job registered by a Client for Service Providers to request."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="job_posts",
    )
    category = models.ForeignKey(
        "services.ServiceCategory",
        on_delete=models.PROTECT,
        related_name="job_posts",
    )
    title = models.CharField(max_length=150)
    description = models.TextField()
    workforce_needed = models.PositiveSmallIntegerField(default=1)
    barangay = models.CharField(max_length=100, choices=CEBU_CITY_BARANGAYS)
    address = models.TextField()
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    is_locked = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "job_posts"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(workforce_needed__gte=1),
                name="job_post_workforce_gte_1",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} (Brgy. {self.barangay} - {self.status})"


class JobRequest(models.Model):
    """Request submitted by a Service Provider to work on a Client's unlocked JobPost."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        DISAPPROVED = "DISAPPROVED", "Disapproved"
        COMPLETED = "COMPLETED", "Completed"

    job = models.ForeignKey(
        JobPost,
        on_delete=models.CASCADE,
        related_name="requests",
    )
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="job_requests",
    )
    message = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "job_requests"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["job", "provider"],
                name="unique_job_request_per_provider",
            ),
        ]

    def __str__(self) -> str:
        return f"Request #{self.pk}: {self.provider} -> {self.job.title} ({self.status})"
