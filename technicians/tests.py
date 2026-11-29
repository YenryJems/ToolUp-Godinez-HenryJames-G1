"""Tests for private Supabase Storage verification document uploads and signed-URL previews."""

import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from services.models import ServiceCategory
from technicians.models import TechnicianProfile, VerificationDocument
from technicians.storage import (
    create_signed_download_url,
    is_supabase_path,
    is_supabase_storage_configured,
    parse_supabase_path,
    upload_verification_document,
)


def _mock_http_response(status: int = 200, payload: dict | None = None):
    resp = MagicMock()
    resp.status = status
    resp.read.return_value = json.dumps(payload or {}).encode("utf-8")
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class SupabaseStorageAdapterTests(TestCase):
    """Verify private Supabase Storage upload, signed-URL signing, and 403 preview enforcement."""

    def setUp(self) -> None:
        self.category = ServiceCategory.objects.create(
            name="Plumbing",
            slug="plumbing",
            description="Pipe repairs",
        )
        self.provider_user = CustomUser.objects.create_user(
            username="sb_provider",
            email="sb.provider@example.com",
            password="StrongPassword123!",
            first_name="Mateo",
            last_name="Cruz",
            role=CustomUser.Role.TECHNICIAN,
        )
        self.provider_profile = TechnicianProfile.objects.create(
            user=self.provider_user,
            category=self.category,
            barangay="Lahug",
            bio="Plumber",
            hourly_rate=Decimal("450.00"),
        )
        self.client_user = CustomUser.objects.create_user(
            username="sb_client",
            email="sb.client@example.com",
            password="StrongPassword123!",
            first_name="Clara",
            last_name="Lim",
            role=CustomUser.Role.CLIENT,
        )
        self.admin_user = CustomUser.objects.create_user(
            username="sb_admin",
            email="sb.admin@example.com",
            password="StrongPassword123!",
            first_name="Ada",
            last_name="Admin",
            role=CustomUser.Role.ADMIN,
        )

    @override_settings(
        SUPABASE_URL="https://ltcreifkwezxaolvhmgx.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="replace-with-supabase-service-role-key",
    )
    def test_placeholder_key_is_not_treated_as_configured(self) -> None:
        self.assertFalse(is_supabase_storage_configured())

    @override_settings(
        SUPABASE_URL="https://ltcreifkwezxaolvhmgx.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="eyJ-real-service-role-secret",
        SUPABASE_STORAGE_BUCKET="verification-documents",
    )
    @patch("technicians.storage.urllib.request.urlopen")
    def test_upload_and_signed_url_helpers_and_view_access_control(self, mock_urlopen) -> None:
        self.assertTrue(is_supabase_storage_configured())
        mock_urlopen.return_value = _mock_http_response(200, {"Key": "ok"})

        sample = SimpleUploadedFile("gov_id.png", b"png-bytes", content_type="image/png")
        stored_uri = upload_verification_document(sample, "providers/user_1", "GOVERNMENT_ID")
        self.assertTrue(is_supabase_path(stored_uri))
        bucket, obj_path = parse_supabase_path(stored_uri)
        self.assertEqual(bucket, "verification-documents")
        self.assertIn("providers/user_1/government_id/", obj_path)

        # Provider uploads through view -> stored as supabase:// URI
        self.client.force_login(self.provider_user)
        upload_resp = self.client.post(
            reverse("technician_verification"),
            {
                "document_type": "GOVERNMENT_ID",
                "file_path": SimpleUploadedFile("id_scan.png", b"png-bytes", content_type="image/png"),
            },
            follow=True,
        )
        self.assertEqual(upload_resp.status_code, 200)
        doc = VerificationDocument.objects.get(technician=self.provider_profile)
        self.assertTrue(is_supabase_path(doc.file_path.name))

        # Signed URL helper builds full HTTPS signed URL
        mock_urlopen.return_value = _mock_http_response(
            200, {"signedURL": "/object/sign/verification-documents/path?token=abc123"}
        )
        signed = create_signed_download_url(doc.file_path.name, expires_in=120)
        self.assertEqual(
            signed,
            "https://ltcreifkwezxaolvhmgx.supabase.co/storage/v1/object/sign/verification-documents/path?token=abc123",
        )

        # Unrelated client is blocked (403) before any signed URL is issued
        preview_url = reverse("document_preview", args=[doc.pk])
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(f"{preview_url}?raw=1").status_code, 403)

        # Owner and Admin receive 302 redirect to the temporary signed URL
        self.client.force_login(self.provider_user)
        raw_owner = self.client.get(f"{preview_url}?raw=1")
        self.assertEqual(raw_owner.status_code, 302)
        self.assertIn("token=abc123", raw_owner["Location"])

        self.client.force_login(self.admin_user)
        raw_admin = self.client.get(f"{preview_url}?raw=1")
        self.assertEqual(raw_admin.status_code, 302)
        self.assertIn("token=abc123", raw_admin["Location"])
