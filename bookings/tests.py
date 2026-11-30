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


class CebuMapViewsAndWorkflowTests(TestCase):
    """End-to-end tests for the 75|25 Cebu City map views, API filtering, and role workflows."""

    def setUp(self) -> None:
        self.plumbing = ServiceCategory.objects.create(
            name="Plumbing",
            slug="plumbing",
            icon="bi-droplet-fill",
            description="Pipe leaks and drains",
        )
        self.electrical = ServiceCategory.objects.create(
            name="Electrical",
            slug="electrical",
            icon="bi-lightning-charge-fill",
            description="Circuit breakers and wiring",
        )
        self.client_user = CustomUser.objects.create_user(
            username="cebu_client",
            email="cebu.client@example.com",
            password="StrongPassword123!",
            first_name="Clara",
            last_name="Santos",
            role=CustomUser.Role.CLIENT,
            barangay="Lahug",
            is_verified=True,
        )
        self.other_client = CustomUser.objects.create_user(
            username="cebu_other_client",
            email="cebu.other@example.com",
            password="StrongPassword123!",
            first_name="Nino",
            last_name="Tan",
            role=CustomUser.Role.CLIENT,
            barangay="Banilad",
        )
        self.provider_user = CustomUser.objects.create_user(
            username="cebu_provider",
            email="cebu.provider@example.com",
            password="StrongPassword123!",
            first_name="Mateo",
            last_name="Reyes",
            role=CustomUser.Role.TECHNICIAN,
            barangay="Lahug",
            is_verified=True,
        )
        self.provider_profile = TechnicianProfile.objects.create(
            user=self.provider_user,
            category=self.plumbing,
            barangay="Lahug",
            bio="Licensed plumber",
            hourly_rate=Decimal("450.00"),
            is_verified=True,
            is_accepting_bookings=True,
        )
        self.admin_user = CustomUser.objects.create_user(
            username="cebu_admin",
            email="cebu.admin@example.com",
            password="StrongPassword123!",
            first_name="Ada",
            last_name="Admin",
            role=CustomUser.Role.ADMIN,
        )
        VerificationDocument.objects.create(
            user=self.client_user,
            technician=None,
            document_type=VerificationDocument.DocumentType.GOVERNMENT_ID,
            file_path="verification_docs/clara_id.png",
            status=VerificationDocument.Status.APPROVED,
        )

    def test_map_page_and_role_workflows_end_to_end(self) -> None:
        map_url = reverse("cebu_map")
        create_url = reverse("map_job_create")
        api_url = reverse("map_jobs_api")

        # Unauthenticated guests are redirected to login (every core feature view requires login)
        guest_resp = self.client.get(map_url)
        self.assertEqual(guest_resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), guest_resp.url)
        self.assertEqual(self.client.get(api_url).status_code, 302)

        # Provider cannot post a client job (403)
        self.client.force_login(self.provider_user)
        self.assertEqual(self.client.post(create_url, {"title": "Unauthorized"}).status_code, 403)

        # Client posts a new job pin via AJAX
        self.client.force_login(self.client_user)
        client_map = self.client.get(map_url)
        self.assertEqual(client_map.status_code, 200)
        self.assertContains(client_map, "Post Job on Map")

        bad_resp = self.client.post(
            create_url,
            {"title": "ab", "category": "plumbing", "barangay": "Lahug"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(bad_resp.status_code, 400)

        create_resp = self.client.post(
            create_url,
            {
                "title": "Urgent Kitchen Pipe Leak",
                "description": "Under-sink elbow pipe leaking badly.",
                "category": "plumbing",
                "workforce_needed": "2",
                "barangay": "Lahug",
                "address": "14 Salinas Drive, near IT Park",
                "latitude": "10.330400",
                "longitude": "123.898900",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(create_resp.status_code, 201)
        job_id = create_resp.json()["job"]["id"]

        # Unrelated client cannot lock or unlock another client's job (403)
        lock_url = reverse("map_job_toggle_lock", args=[job_id])
        self.client.force_login(self.other_client)
        self.assertEqual(self.client.post(lock_url).status_code, 403)

        # Owning client locks the job
        self.client.force_login(self.client_user)
        lock_resp = self.client.post(lock_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(lock_resp.status_code, 200)
        self.assertTrue(lock_resp.json()["job"]["is_locked"])

        # Service Provider sees the job and client docs, but cannot request while locked
        self.client.force_login(self.provider_user)
        api_locked = self.client.get(api_url, {"lock_state": "locked", "q": "Kitchen"})
        self.assertEqual(api_locked.status_code, 200)
        jobs_payload = api_locked.json()["jobs"]
        self.assertEqual(len(jobs_payload), 1)
        self.assertIn("Government ID", jobs_payload[0]["client"]["verified_docs"])

        req_url = reverse("map_job_request", args=[job_id])
        blocked_req = self.client.post(
            req_url,
            {"message": "Ready now"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(blocked_req.status_code, 400)

        # Owning client unlocks the job
        self.client.force_login(self.client_user)
        unlock_resp = self.client.post(lock_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertFalse(unlock_resp.json()["job"]["is_locked"])

        # Service Provider requests the unlocked job, and duplicate request is blocked
        self.client.force_login(self.provider_user)
        req_resp = self.client.post(
            req_url,
            {"message": "Bringing 2-person plumbing crew"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(req_resp.status_code, 201)
        self.assertEqual(req_resp.json()["job"]["my_request"]["status"], "PENDING")

        dup_req = self.client.post(
            req_url,
            {"message": "Second attempt"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(dup_req.status_code, 400)

        job_request = JobRequest.objects.get(job_id=job_id, provider=self.provider_user)
        decision_url = reverse("map_request_decision", args=[job_request.pk])

        # Unrelated client cannot approve/disapprove (403)
        self.client.force_login(self.other_client)
        self.assertEqual(
            self.client.post(decision_url, {"decision": "approve"}).status_code, 403
        )

        # Owning client approves the Service Provider's request
        self.client.force_login(self.client_user)
        approve_resp = self.client.post(
            decision_url,
            {"decision": "approve"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(approve_resp.status_code, 200)
        job_request.refresh_from_db()
        self.assertEqual(job_request.status, JobRequest.Status.APPROVED)

        # Admin sees the map along with Providers and Clients drawer tabs
        self.client.force_login(self.admin_user)
        admin_map = self.client.get(map_url)
        self.assertEqual(admin_map.status_code, 200)
        self.assertContains(admin_map, "Cebu City Overview")
        self.assertContains(admin_map, "Mateo Reyes")
        self.assertContains(admin_map, "Clara Santos")

        # Unrelated user cannot complete the approved map request (403)
        complete_url = reverse("map_request_complete", args=[job_request.pk])
        self.client.force_login(self.other_client)
        self.assertEqual(self.client.post(complete_url).status_code, 403)

        # Owning client marks the approved map request COMPLETED
        self.client.force_login(self.client_user)
        complete_resp = self.client.post(complete_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(complete_resp.status_code, 200)
        job_request.refresh_from_db()
        self.assertEqual(job_request.status, JobRequest.Status.COMPLETED)

        # Mutual 1-5 star ratings: Client -> Service Provider and Service Provider -> Client
        review_url = reverse("job_request_review", args=[job_request.pk])
        self.client.force_login(self.other_client)
        self.assertEqual(self.client.get(review_url).status_code, 403)

        self.client.force_login(self.client_user)
        c2p = self.client.post(
            review_url,
            {"rating": "5", "comment": "Super clean pipe repair on Salinas Drive!"},
            follow=True,
        )
        self.assertRedirects(c2p, reverse("technician_detail", args=[self.provider_profile.pk]))
        self.assertContains(c2p, "Super clean pipe repair on Salinas Drive!")

        self.client.force_login(self.provider_user)
        p2c = self.client.post(
            review_url,
            {"rating": "5", "comment": "Clear instructions and welcoming homeowner."},
            follow=True,
        )
        self.assertRedirects(p2c, reverse("client_detail", args=[self.client_user.pk]))
        self.assertContains(p2c, "Clear instructions and welcoming homeowner.")

    def test_client_public_profile_hides_admin_and_admin_verifies_client(self) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile

        # Unauthenticated guests are redirected to login
        self.assertEqual(
            self.client.get(reverse("client_detail", args=[self.client_user.pk])).status_code,
            302,
        )

        # Authenticated user: Client profile renders (200); Admin & Service Provider return 404
        self.client.force_login(self.provider_user)
        self.assertEqual(
            self.client.get(reverse("client_detail", args=[self.client_user.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("client_detail", args=[self.admin_user.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("client_detail", args=[self.provider_user.pk])).status_code,
            404,
        )

        # Client uploads Government ID & Barangay Clearance; Provider gets 403
        verify_url = reverse("accounts:client_verification")
        self.client.force_login(self.provider_user)
        self.assertEqual(self.client.get(verify_url).status_code, 403)

        self.client.force_login(self.other_client)
        self.assertEqual(self.client.get(verify_url).status_code, 200)
        for doc_type, fname in (
            ("GOVERNMENT_ID", "nino_id.png"),
            ("BARANGAY_CLEARANCE", "nino_brgy.jpg"),
        ):
            self.client.post(
                verify_url,
                {
                    "document_type": doc_type,
                    "file_path": SimpleUploadedFile(fname, b"fake-bytes", content_type="image/png"),
                },
            )

        # Admin approves both client documents and grants Verified Client badge
        self.client.force_login(self.admin_user)
        queue_url = reverse("admin_verification_queue")
        for doc in VerificationDocument.objects.filter(user=self.other_client):
            self.client.post(queue_url, {"action": "approve_doc", "doc_id": str(doc.pk)})
        self.client.post(
            queue_url,
            {"action": "verify_client", "client_id": str(self.other_client.pk)},
        )
        self.other_client.refresh_from_db()
        self.assertTrue(self.other_client.is_verified)


class PD3HardeningSecurityAndIntegrityTests(TestCase):
    """PD3 hardening test suite covering validation, access control, IDOR, XSS, and integrity."""

    def setUp(self) -> None:
        self.category = ServiceCategory.objects.create(
            name="Plumbing",
            slug="plumbing",
            description="Pipe leaks and drains",
        )
        self.client_user = CustomUser.objects.create_user(
            username="pd3_client",
            email="pd3.client@example.com",
            password="StrongPassword123!",
            first_name="Clara",
            last_name="Reyes",
            role=CustomUser.Role.CLIENT,
        )
        self.other_client = CustomUser.objects.create_user(
            username="pd3_other_client",
            email="pd3.other@example.com",
            password="StrongPassword123!",
            first_name="Marco",
            last_name="Tan",
            role=CustomUser.Role.CLIENT,
        )
        self.provider_user = CustomUser.objects.create_user(
            username="pd3_provider",
            email="pd3.provider@example.com",
            password="StrongPassword123!",
            first_name="Mateo",
            last_name="Lim",
            role=CustomUser.Role.TECHNICIAN,
            is_verified=True,
        )
        self.admin_user = CustomUser.objects.create_user(
            username="pd3_admin",
            email="pd3.admin@example.com",
            password="StrongPassword123!",
            first_name="Admin",
            last_name="Mod",
            role=CustomUser.Role.ADMIN,
        )
        self.tech_profile = TechnicianProfile.objects.create(
            user=self.provider_user,
            category=self.category,
            barangay="Lahug",
            bio="Licensed Cebu City plumber.",
            hourly_rate=Decimal("450.00"),
            is_verified=True,
            is_accepting_bookings=True,
        )
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def test_pd3_valid_booking_submission_redirects_after_post(self) -> None:
        self.client.force_login(self.client_user)
        resp = self.client.post(
            reverse("booking_create", args=[self.tech_profile.pk]),
            {
                "service_date": self.tomorrow.isoformat(),
                "time_slot": "08:00-10:00",
                "barangay": "Lahug",
                "service_address": "12 Salinas Drive",
                "issue_description": "Leaking kitchen sink pipe.",
            },
        )
        self.assertEqual(resp.status_code, 302)
        booking = Booking.objects.get(client=self.client_user, technician=self.tech_profile)
        self.assertRedirects(resp, reverse("booking_detail", args=[booking.pk]))

    def test_pd3_invalid_booking_past_date_and_bad_barangay_rejected(self) -> None:
        self.client.force_login(self.client_user)
        past_date = (timezone.localdate() - timedelta(days=2)).isoformat()
        resp_past = self.client.post(
            reverse("booking_create", args=[self.tech_profile.pk]),
            {
                "service_date": past_date,
                "time_slot": "08:00-10:00",
                "barangay": "Lahug",
                "service_address": "12 Salinas Drive",
                "issue_description": "Past date attempt.",
            },
        )
        self.assertEqual(resp_past.status_code, 200)
        self.assertContains(resp_past, "today or a future date")
        self.assertEqual(Booking.objects.count(), 0)

        resp_brgy = self.client.post(
            reverse("booking_create", args=[self.tech_profile.pk]),
            {
                "service_date": self.tomorrow.isoformat(),
                "time_slot": "08:00-10:00",
                "barangay": "Makati City",
                "service_address": "Outside Cebu",
                "issue_description": "Invalid barangay attempt.",
            },
        )
        self.assertEqual(resp_brgy.status_code, 200)
        self.assertContains(resp_brgy, "valid Cebu City barangay")
        self.assertEqual(Booking.objects.count(), 0)

    def test_pd3_double_booking_same_slot_blocked_by_constraint(self) -> None:
        Booking.objects.create(
            client=self.client_user,
            technician=self.tech_profile,
            service_date=self.tomorrow,
            time_slot="10:00-12:00",
            service_address="12 Salinas Drive, Lahug",
            issue_description="Initial booking.",
            status=Booking.Status.PENDING,
        )
        self.client.force_login(self.other_client)
        resp = self.client.post(
            reverse("booking_create", args=[self.tech_profile.pk]),
            {
                "service_date": self.tomorrow.isoformat(),
                "time_slot": "10:00-12:00",
                "barangay": "Lahug",
                "service_address": "99 Gorordo Ave",
                "issue_description": "Double booking attempt.",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "already booked")
        self.assertEqual(Booking.objects.count(), 1)

    def test_pd3_login_required_on_all_core_feature_views(self) -> None:
        protected_urls = [
            reverse("directory"),
            reverse("cebu_map"),
            reverse("map_jobs_api"),
            reverse("technician_detail", args=[self.tech_profile.pk]),
            reverse("client_detail", args=[self.client_user.pk]),
            reverse("booking_create", args=[self.tech_profile.pk]),
            reverse("technician_profile_edit"),
            reverse("technician_verification"),
            reverse("accounts:client_verification"),
            reverse("admin_verification_queue"),
            reverse("accounts:dashboard"),
            reverse("accounts:profile"),
        ]
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Expected login redirect for {url}")
            self.assertIn(reverse("accounts:login"), resp.url)

    def test_pd3_idor_blocked_for_other_users_booking_and_profile(self) -> None:
        booking = Booking.objects.create(
            client=self.client_user,
            technician=self.tech_profile,
            service_date=self.tomorrow,
            time_slot="13:00-15:00",
            service_address="12 Salinas Drive, Lahug",
            issue_description="Private booking.",
            status=Booking.Status.PENDING,
        )
        self.client.force_login(self.other_client)
        self.assertEqual(
            self.client.get(reverse("booking_detail", args=[booking.pk])).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                reverse("booking_detail", args=[booking.pk]),
                {"action": "cancel"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("accounts:profile_by_id", args=[self.client_user.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("accounts:profile_edit_by_id", args=[self.client_user.pk])
            ).status_code,
            403,
        )

    def test_pd3_role_restriction_blocks_provider_from_directory_and_booking_creation(self) -> None:
        self.client.force_login(self.provider_user)
        self.assertEqual(self.client.get(reverse("directory")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("booking_create", args=[self.tech_profile.pk])).status_code,
            403,
        )
        self.assertEqual(self.client.get(reverse("admin_verification_queue")).status_code, 403)

    def test_pd3_post_only_state_changes_reject_get_requests(self) -> None:
        self.client.force_login(self.admin_user)
        self.assertEqual(
            self.client.get(
                reverse("accounts:admin_toggle_user", args=[self.client_user.pk])
            ).status_code,
            405,
        )
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("map_job_create")).status_code, 405)

    def test_pd3_invalid_ids_and_unknown_urls_render_custom_404(self) -> None:
        from django.test import override_settings

        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("booking_detail", args=[999999])).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("technician_detail", args=[999999])).status_code, 404
        )
        self.assertEqual(self.client.get(reverse("client_detail", args=[999999])).status_code, 404)

        # Tampered non-numeric POST ID on Admin Verification Queue returns 404 instead of 500
        self.client.force_login(self.admin_user)
        bad_doc_resp = self.client.post(
            reverse("admin_verification_queue"),
            {"action": "approve_doc", "doc_id": "not-an-int"},
        )
        self.assertEqual(bad_doc_resp.status_code, 404)

        with override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "127.0.0.1"]):
            resp_404 = self.client.get("/this-route-does-not-exist-pd3/")
            self.assertEqual(resp_404.status_code, 404)
            self.assertContains(resp_404, "Page Not Found", status_code=404)

    def test_pd3_map_json_script_escapes_script_injection_without_safe(self) -> None:
        JobPost.objects.create(
            client=self.client_user,
            category=self.category,
            title="</script><script>alert('xss')</script>",
            description="Test XSS escaping in map JSON.",
            workforce_needed=1,
            barangay="Lahug",
            address="12 Salinas Drive",
            latitude=Decimal("10.329200"),
            longitude=Decimal("123.901200"),
            status=JobPost.Status.OPEN,
        )
        self.client.force_login(self.client_user)
        resp = self.client.get(reverse("cebu_map"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "</script><script>alert('xss')</script>")
        self.assertContains(resp, "\\u003C/script\\u003E")

    def test_pd3_standard_features_registration_login_dashboard_profile_work(self) -> None:
        reg_resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "pd3_new_homeowner",
                "first_name": "Elena",
                "last_name": "Cruz",
                "email": "elena.cruz@example.com",
                "role": CustomUser.Role.CLIENT,
                "contact_number": "09171234567",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )
        self.assertRedirects(reg_resp, reverse("accounts:login"))
        login_resp = self.client.post(
            reverse("accounts:login"),
            {"username": "pd3_new_homeowner", "password": "StrongPassword123!"},
            follow=True,
        )
        self.assertRedirects(login_resp, reverse("accounts:client_dashboard"))
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)
        logout_resp = self.client.post(reverse("accounts:logout"))
        self.assertEqual(logout_resp.status_code, 302)
