"""Tests for ToolUp live booking time-slot partial endpoint."""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from bookings.models import Booking
from services.models import ServiceCategory
from technicians.models import TechnicianProfile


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
