"""Tests for ToolUp verified service directory and live partial search."""

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from services.models import ServiceCategory
from technicians.models import TechnicianProfile


class LiveDirectoryPartialTests(TestCase):
    """Verify directory returns HTML partial for XHR/partial live search requests."""

    def setUp(self) -> None:
        self.category = ServiceCategory.objects.create(
            name="Plumbing",
            slug="plumbing",
            description="Pipe leaks and drains",
        )
        self.tech_user = CustomUser.objects.create_user(
            username="live_plumber",
            email="live.plumber@example.com",
            password="StrongPassword123!",
            first_name="Rico",
            last_name="Navarro",
            role=CustomUser.Role.TECHNICIAN,
        )
        self.tech_profile = TechnicianProfile.objects.create(
            user=self.tech_user,
            category=self.category,
            barangay="Lahug",
            bio="Burst pipe and faucet repair specialist",
            hourly_rate=Decimal("450.00"),
            is_verified=True,
            is_accepting_bookings=True,
        )

    def test_directory_partial_returns_component_without_full_page_shell(self) -> None:
        # Unauthenticated guest is redirected to login
        guest_resp = self.client.get(reverse("directory"), {"q": "faucet", "partial": "1"})
        self.assertEqual(guest_resp.status_code, 302)

        client_user = CustomUser.objects.create_user(
            username="partial_client",
            email="partial.client@example.com",
            password="StrongPassword123!",
            role=CustomUser.Role.CLIENT,
        )
        self.client.force_login(client_user)
        response = self.client.get(
            reverse("directory"),
            {"q": "faucet", "partial": "1"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rico Navarro")
        self.assertNotContains(response, "<!DOCTYPE html>")

    def test_service_provider_blocked_from_hiring_directory_while_client_and_admin_allowed(self) -> None:
        client_user = CustomUser.objects.create_user(
            username="dir_client",
            email="dir.client@example.com",
            password="StrongPassword123!",
            role=CustomUser.Role.CLIENT,
        )
        admin_user = CustomUser.objects.create_user(
            username="dir_admin",
            email="dir.admin@example.com",
            password="StrongPassword123!",
            role=CustomUser.Role.ADMIN,
        )
        dir_url = reverse("directory")

        # Service Provider is blocked (403)
        self.client.force_login(self.tech_user)
        self.assertEqual(self.client.get(dir_url).status_code, 403)

        # Client and Admin can access (200)
        self.client.force_login(client_user)
        self.assertEqual(self.client.get(dir_url).status_code, 200)
        self.client.force_login(admin_user)
        self.assertEqual(self.client.get(dir_url).status_code, 200)
