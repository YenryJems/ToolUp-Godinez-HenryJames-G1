"""Mutual 1-5 star review and rating models for Clients and Service Providers."""

from django.conf import settings
from django.db import models


class Review(models.Model):
    """1-5 star rating supporting mutual Client <-> Service Provider reviews."""

    class Direction(models.TextChoices):
        CLIENT_TO_PROVIDER = "CLIENT_TO_PROVIDER", "Client to Service Provider"
        PROVIDER_TO_CLIENT = "PROVIDER_TO_CLIENT", "Service Provider to Client"

    booking = models.OneToOneField(
        "bookings.Booking",
        on_delete=models.CASCADE,
        related_name="review",
        null=True,
        blank=True,
    )
    job_request = models.ForeignKey(
        "bookings.JobRequest",
        on_delete=models.CASCADE,
        related_name="reviews",
        null=True,
        blank=True,
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="client_reviews",
        null=True,
        blank=True,
    )
    technician = models.ForeignKey(
        "technicians.TechnicianProfile",
        on_delete=models.CASCADE,
        related_name="technician_reviews",
        null=True,
        blank=True,
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_written",
        null=True,
        blank=True,
    )
    reviewee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_received",
        null=True,
        blank=True,
    )
    direction = models.CharField(
        max_length=25,
        choices=Direction.choices,
        default=Direction.CLIENT_TO_PROVIDER,
    )
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reviews"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="review_rating_1_to_5",
            ),
            models.UniqueConstraint(
                fields=["job_request", "direction"],
                condition=models.Q(job_request__isnull=False),
                name="unique_mutual_review_per_job_request",
            ),
        ]

    def save(self, *args, **kwargs) -> None:
        """Auto-populate reviewer/reviewee from legacy client/technician fields when omitted."""
        if self.reviewer_id is None and self.client_id is not None:
            self.reviewer_id = self.client_id
        if self.reviewee_id is None and self.technician_id is not None:
            self.reviewee_id = self.technician.user_id
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        target = self.booking_id or self.job_request_id
        return f"Review #{self.pk} ({self.rating}/5, {self.direction}) ref #{target}"
