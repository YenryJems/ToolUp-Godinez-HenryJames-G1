"""Tests for ToolUp live booking time-slot partial and JobPost/JobRequest/Mutual Review models."""

from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from bookings.models import Booking, JobPost, JobRequest
from reviews.models import Review
from services.models import ServiceCategory
from technicians.models import TechnicianProfile, VerificationDocument


class LiveBookingSlotPartialTests(TestCase):
    """Verify BookingCreateView returns live slot partial reflecting taken slots."""

    def setUp(self) -> None:
        self.client_user = CustomUser.objects.create_user(
            username="slot_client",
            email="slot.client@example.com",
            password="StrongPassword123!",
            first_name="Lia",
            last_name="Cruz",
            role=CustomUser.Role.CLIENT,
        )
        self.tech_user = CustomUser.objects.create_user(
            username="slot_tech",
            email="slot.tech@example.com",
            password="StrongPassword123!",
            first_name="Ben",
            last_name="Reyes",
            role=CustomUser.Role.TECHNICIAN,
        )
        category = ServiceCategory.objects.create(
            name="Electrical",
            slug="electrical",
            description="Outlets and circuit breakers",
        )
        self.tech_profile = TechnicianProfile.objects.create(
            user=self.tech_user,
            category=category,
            barangay="Mabolo",
            bio="Breaker and outlet repairs",
            hourly_rate=Decimal("500.00"),
            is_verified=True,
            is_accepting_bookings=True,
        )
        self.target_date = timezone.localdate() + timedelta(days=4)
        Booking.objects.create(
            client=self.client_user,
            technician=self.tech_profile,
            service_date=self.target_date,
            time_slot="08:00-10:00",
            service_address="12 Mabolo St, Cebu City",
            issue_description="Breaker trips",
            status=Booking.Status.ACCEPTED,
        )

    def test_booking_slot_partial_marks_taken_slot_disabled(self) -> None:
        self.client.force_login(self.client_user)
        response = self.client.get(
            reverse("booking_create", args=[self.tech_profile.pk]),
            {"date": self.target_date.isoformat(), "partial": "slots"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Booked")
        self.assertContains(response, "Open")
        self.assertNotContains(response, "<!DOCTYPE html>")


class MapJobBoardAndMutualRatingModelTests(TestCase):
    """Verify JobPost, JobRequest, Client verification docs, and mutual 5-star Review rules."""

    def setUp(self) -> None:
        self.category = ServiceCategory.objects.create(
            name="Plumbing",
            slug="plumbing",
            description="Pipe leaks and drains",
        )
        self.client_user = CustomUser.objects.create_user(
            username="map_client",
            email="map.client@example.com",
            password="StrongPassword123!",
            first_name="Cora",
            last_name="Lim",
            role=CustomUser.Role.CLIENT,
            barangay="Lahug",
            is_verified=True,
        )
        self.provider_user = CustomUser.objects.create_user(
            username="map_provider",
            email="map.provider@example.com",
            password="StrongPassword123!",
            first_name="Jun",
            last_name="Diaz",
            role=CustomUser.Role.TECHNICIAN,
            barangay="Mabolo",
            is_verified=True,
        )

    def test_job_post_workforce_constraint_and_unique_job_request(self) -> None:
        with self.assertRaises(IntegrityError), transaction.atomic():
            JobPost.objects.create(
                client=self.client_user,
                category=self.category,
                title="Invalid Zero Workforce",
                description="Needs workers",
                workforce_needed=0,
                barangay="Lahug",
                address="Salinas Dr",
                latitude=Decimal("10.329200"),
                longitude=Decimal("123.905800"),
            )

        job = JobPost.objects.create(
            client=self.client_user,
            category=self.category,
            title="Fix Main Water Pipe",
            description="Main line burst near gate",
            workforce_needed=2,
            barangay="Lahug",
            address="12 Salinas Dr, Lahug, Cebu City",
            latitude=Decimal("10.329200"),
            longitude=Decimal("123.905800"),
        )
        req = JobRequest.objects.create(
            job=job,
            provider=self.provider_user,
            message="Available with helper",
        )
        self.assertEqual(req.status, JobRequest.Status.PENDING)

        with self.assertRaises(IntegrityError), transaction.atomic():
            JobRequest.objects.create(
                job=job,
                provider=self.provider_user,
                message="Duplicate request",
            )

    def test_client_verification_doc_and_mutual_reviews(self) -> None:
        doc = VerificationDocument.objects.create(
            user=self.client_user,
            document_type=VerificationDocument.DocumentType.GOVERNMENT_ID,
            file_path="verification_docs/client_id.jpg",
        )
        self.assertIsNone(doc.technician)
        self.assertEqual(doc.user, self.client_user)

        job = JobPost.objects.create(
            client=self.client_user,
            category=self.category,
            title="Sink Repiping",
            description="Kitchen sink pipe",
            workforce_needed=1,
            barangay="Lahug",
            address="Salinas Dr, Cebu City",
            latitude=Decimal("10.329200"),
            longitude=Decimal("123.905800"),
            status=JobPost.Status.COMPLETED,
        )
        req = JobRequest.objects.create(
            job=job,
            provider=self.provider_user,
            status=JobRequest.Status.COMPLETED,
        )
        r1 = Review.objects.create(
            job_request=req,
            reviewer=self.client_user,
            reviewee=self.provider_user,
            direction=Review.Direction.CLIENT_TO_PROVIDER,
            rating=5,
            comment="Great service provider!",
        )
        r2 = Review.objects.create(
            job_request=req,
            reviewer=self.provider_user,
            reviewee=self.client_user,
            direction=Review.Direction.PROVIDER_TO_CLIENT,
            rating=5,
            comment="Respectful and clear client!",
        )
        self.assertEqual(r1.rating, 5)
        self.assertEqual(r2.rating, 5)
        self.assertEqual(self.provider_user.get_role_display(), "Service Provider")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Review.objects.create(
                job_request=req,
                reviewer=self.client_user,
                reviewee=self.provider_user,
                direction=Review.Direction.CLIENT_TO_PROVIDER,
                rating=4,
                comment="Duplicate direction review",
            )
