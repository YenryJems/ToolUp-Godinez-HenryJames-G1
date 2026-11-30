"""Technician profile, verification upload, and admin verification queue views."""

import mimetypes
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.generic import TemplateView

from accounts.mixins import AdminRequiredMixin, TechnicianRequiredMixin
from accounts.models import CustomUser
from accounts.ui_data import (
    build_client_readiness_list,
    build_readiness_list,
    ensure_default_categories,
    ensure_technician_profile,
    get_categories_with_counts,
    get_taken_slots,
    serialize_document,
    serialize_review,
    serialize_technician,
)
from config.constants import CEBU_CITY_BARANGAY_NAMES, CEBU_CITY_BARANGAY_SET, TIME_SLOTS
from reviews.models import Review
from services.models import ServiceCategory
from technicians.models import TechnicianProfile, VerificationDocument
from technicians.storage import (
    SupabaseStorageError,
    create_signed_download_url,
    is_supabase_path,
    is_supabase_storage_configured,
    upload_verification_document,
)


class TechnicianPublicProfileView(LoginRequiredMixin, TemplateView):
    """Authenticated profile view displaying a verified technician's bio, slots, and reviews."""

    template_name = "technicians/profile_detail.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        profile = (
            TechnicianProfile.objects.select_related("user", "category")
            .filter(pk=self.kwargs["pk"], user__is_active=True)
            .first()
        )
        if profile is None:
            raise Http404("Verified service provider profile not found.")

        user = self.request.user
        can_preview_unverified = user.is_authenticated and (
            profile.user_id == user.pk or user.is_admin_role
        )
        if not profile.is_verified and not can_preview_unverified:
            raise Http404("Verified service provider profile not found.")

        taken = get_taken_slots(profile, timezone.localdate())
        reviews = (
            Review.objects.select_related("client", "reviewer")
            .filter(
                Q(technician=profile)
                | Q(reviewee=profile.user, direction=Review.Direction.CLIENT_TO_PROVIDER)
            )
            .distinct()
        )
        approved_labels = [
            doc.get_document_type_display()
            for doc in profile.verification_documents.filter(
                status=VerificationDocument.Status.APPROVED
            )
        ]

        context["technician"] = serialize_technician(profile, taken_slots=taken)
        context["is_preview_unverified"] = not profile.is_verified
        context["reviews"] = [serialize_review(r) for r in reviews]
        context["time_slots"] = TIME_SLOTS
        context["verified_docs"] = approved_labels or [
            "Trade License",
            "Barangay Clearance",
            "Government ID",
        ]
        return context


class TechnicianServiceOptionsView(TechnicianRequiredMixin, TemplateView):
    """Allow Technicians to edit their category, Cebu barangay, bio, rate, and availability."""

    template_name = "technicians/profile_form.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        ensure_default_categories()
        profile = ensure_technician_profile(self.request.user)
        context["tech_profile"] = serialize_technician(profile)
        context["categories"] = get_categories_with_counts()
        context["barangays"] = CEBU_CITY_BARANGAY_NAMES
        return context

    def post(self, request, *args, **kwargs):
        ensure_default_categories()
        profile = ensure_technician_profile(request.user)
        category_slug = request.POST.get("category", "").strip()
        barangay = request.POST.get("barangay", "").strip()
        raw_rate = request.POST.get("hourly_rate", "").strip()
        bio = request.POST.get("bio", "").strip()
        is_accepting = "is_accepting_bookings" in request.POST

        category = ServiceCategory.objects.filter(slug=category_slug).first()
        if category is None:
            messages.error(request, "Please choose a valid service category.")
            return self.get(request, *args, **kwargs)

        if barangay not in CEBU_CITY_BARANGAY_SET:
            messages.error(request, "Please select a valid Cebu City barangay.")
            return self.get(request, *args, **kwargs)

        try:
            rate = Decimal(raw_rate)
            if rate < 0:
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            messages.error(request, "Hourly rate must be a non-negative amount.")
            return self.get(request, *args, **kwargs)

        if not bio:
            messages.error(request, "Please enter a trade bio describing the issues you handle.")
            return self.get(request, *args, **kwargs)

        with transaction.atomic():
            profile.category = category
            profile.barangay = barangay
            profile.hourly_rate = rate
            profile.bio = bio
            profile.is_accepting_bookings = is_accepting
            profile.save(
                update_fields=["category", "barangay", "hourly_rate", "bio", "is_accepting_bookings"]
            )
            extra_slugs = [
                s.strip()
                for s in request.POST.getlist("specialties")
                if s.strip() and s.strip() != category.slug
            ]
            extra_cats = list(ServiceCategory.objects.filter(slug__in=extra_slugs))
            profile.specialties.set(extra_cats)
        messages.success(request, "Your service options and specialties have been saved.")
        return redirect("technician_profile_edit")


class TechnicianVerificationUploadView(TechnicianRequiredMixin, TemplateView):
    """Allow Technicians to upload Trade License, Barangay Clearance, and Government ID."""

    template_name = "technicians/verification_upload.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        profile = ensure_technician_profile(self.request.user)
        docs = list(
            VerificationDocument.objects.select_related(
                "technician__user", "technician__category"
            ).filter(technician=profile)
        )
        approved_types = {
            d.document_type for d in docs if d.status == VerificationDocument.Status.APPROVED
        }
        approved_count = len(approved_types)
        context["documents"] = [serialize_document(d) for d in docs]
        context["approved_count"] = approved_count
        context["progress_percent"] = int((approved_count / 3) * 100)
        return context

    def post(self, request, *args, **kwargs):
        profile = ensure_technician_profile(request.user)
        doc_type = request.POST.get("document_type", "").strip()
        uploaded_file = request.FILES.get("file_path")

        if doc_type not in set(VerificationDocument.DocumentType.values):
            messages.error(request, "Invalid verification document type selected.")
            return self.get(request, *args, **kwargs)

        if uploaded_file is None:
            messages.error(request, "Please choose a PDF, JPG, or PNG file to upload.")
            return self.get(request, *args, **kwargs)

        ext = "." + uploaded_file.name.rsplit(".", 1)[-1].lower() if "." in uploaded_file.name else ""
        if ext not in set(settings.ALLOWED_DOCUMENT_EXTENSIONS):
            messages.error(request, "Unsupported file format. Allowed formats: PDF, JPG, PNG.")
            return self.get(request, *args, **kwargs)

        if uploaded_file.size > settings.MAX_DOCUMENT_UPLOAD_BYTES:
            messages.error(request, "File exceeds the 5 MB maximum upload limit.")
            return self.get(request, *args, **kwargs)

        stored_file = uploaded_file
        if is_supabase_storage_configured():
            try:
                stored_file = upload_verification_document(
                    uploaded_file,
                    owner_prefix=f"providers/user_{request.user.pk}",
                    doc_type=doc_type,
                )
            except SupabaseStorageError as exc:
                messages.error(request, f"Could not store credential in private storage: {exc}")
                return self.get(request, *args, **kwargs)

        VerificationDocument.objects.update_or_create(
            technician=profile,
            document_type=doc_type,
            defaults={
                "user": request.user,
                "file_path": stored_file,
                "status": VerificationDocument.Status.PENDING,
                "rejection_reason": "",
            },
        )
        messages.success(
            request,
            f"Credential '{uploaded_file.name}' uploaded and queued for Admin review.",
        )
        return redirect("technician_verification")


class AdminVerificationQueueView(AdminRequiredMixin, TemplateView):
    """Admin review queue for approving/rejecting documents and verifying technicians."""

    template_name = "technicians/admin_verification_queue.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        selected_status = self.request.GET.get("status", "PENDING").strip().upper()
        if selected_status not in {"PENDING", "APPROVED", "REJECTED", "ALL"}:
            selected_status = "PENDING"

        base_qs = VerificationDocument.objects.select_related(
            "technician__user", "technician__category", "user"
        )
        docs_qs = base_qs if selected_status == "ALL" else base_qs.filter(status=selected_status)

        context["selected_status"] = selected_status
        context["documents"] = [serialize_document(d) for d in docs_qs]
        context["counts"] = {
            "PENDING": base_qs.filter(status=VerificationDocument.Status.PENDING).count(),
            "APPROVED": base_qs.filter(status=VerificationDocument.Status.APPROVED).count(),
            "REJECTED": base_qs.filter(status=VerificationDocument.Status.REJECTED).count(),
        }
        context["readiness_list"] = build_readiness_list()
        context["client_readiness_list"] = build_client_readiness_list()
        return context

    @staticmethod
    def _get_object_or_404_int(model, raw_pk, **extra):
        try:
            pk = int(raw_pk)
        except (TypeError, ValueError) as exc:
            raise Http404("Invalid identifier.") from exc
        return get_object_or_404(model, pk=pk, **extra)

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action", "").strip()

        if action == "approve_doc":
            doc = self._get_object_or_404_int(VerificationDocument, request.POST.get("doc_id"))
            doc.status = VerificationDocument.Status.APPROVED
            doc.rejection_reason = ""
            doc.save(update_fields=["status", "rejection_reason"])
            owner_label = doc.technician or doc.user
            messages.success(
                request, f"Approved {doc.get_document_type_display()} for {owner_label}."
            )

        elif action == "reject_doc":
            doc = self._get_object_or_404_int(VerificationDocument, request.POST.get("doc_id"))
            reason = request.POST.get("rejection_reason", "").strip()
            if not reason:
                messages.error(request, "A rejection reason is required when rejecting a document.")
                return redirect("admin_verification_queue")
            doc.status = VerificationDocument.Status.REJECTED
            doc.rejection_reason = reason
            doc.save(update_fields=["status", "rejection_reason"])
            messages.warning(
                request, f"Rejected {doc.get_document_type_display()} with reason: {reason}"
            )

        elif action == "verify_technician":
            tech = self._get_object_or_404_int(TechnicianProfile, request.POST.get("tech_id"))
            approved_types = set(
                tech.verification_documents.filter(
                    status=VerificationDocument.Status.APPROVED
                ).values_list("document_type", flat=True)
            )
            required_types = set(VerificationDocument.DocumentType.values)
            if not required_types.issubset(approved_types):
                messages.error(
                    request,
                    "All three required documents must be APPROVED before verifying this service provider.",
                )
                return redirect("admin_verification_queue")
            with transaction.atomic():
                tech.is_verified = True
                tech.save(update_fields=["is_verified"])
                if not tech.user.is_verified:
                    tech.user.is_verified = True
                    tech.user.save(update_fields=["is_verified"])
            messages.success(request, f"{tech} is now verified and listed in the directory.")

        elif action == "verify_client":
            client_user = self._get_object_or_404_int(
                CustomUser,
                request.POST.get("client_id"),
                role=CustomUser.Role.CLIENT,
            )
            approved_types = set(
                VerificationDocument.objects.filter(
                    user=client_user,
                    status=VerificationDocument.Status.APPROVED,
                ).values_list("document_type", flat=True)
            )
            required_client_types = {
                VerificationDocument.DocumentType.GOVERNMENT_ID,
                VerificationDocument.DocumentType.BARANGAY_CLEARANCE,
            }
            if not required_client_types.issubset(approved_types):
                messages.error(
                    request,
                    "Both Government ID and Barangay Clearance must be APPROVED before verifying this client.",
                )
                return redirect("admin_verification_queue")
            client_user.is_verified = True
            client_user.save(update_fields=["is_verified"])
            messages.success(
                request,
                f"Client '{client_user.get_full_name() or client_user.username}' is now Admin Verified.",
            )

        elif action == "revoke_client":
            client_user = self._get_object_or_404_int(
                CustomUser,
                request.POST.get("client_id"),
                role=CustomUser.Role.CLIENT,
            )
            client_user.is_verified = False
            client_user.save(update_fields=["is_verified"])
            messages.info(
                request,
                f"Verification badge revoked for client '{client_user.get_full_name() or client_user.username}'.",
            )

        else:
            messages.error(request, "Unsupported verification queue action.")

        return redirect("admin_verification_queue")


class VerificationDocumentPreviewView(LoginRequiredMixin, TemplateView):
    """Permission-checked credential viewer restricted strictly to the document owner and Admins."""

    template_name = "technicians/document_preview.html"

    def _get_authorized_document(self) -> VerificationDocument:
        doc = get_object_or_404(
            VerificationDocument.objects.select_related(
                "technician__user", "technician__category", "user"
            ),
            pk=self.kwargs["pk"],
        )
        owner_id = doc.user_id or (doc.technician.user_id if doc.technician_id else None)
        if not (self.request.user.is_admin_role or owner_id == self.request.user.pk):
            raise PermissionDenied("Only the document owner and ToolUp Admins can view credentials.")
        return doc

    def get(self, request, *args, **kwargs):
        doc = self._get_authorized_document()
        if request.GET.get("raw") == "1" and doc.file_path:
            if is_supabase_path(doc.file_path.name):
                signed_url = create_signed_download_url(doc.file_path.name)
                if not signed_url:
                    raise Http404("Signed credential preview URL is currently unavailable.")
                return redirect(signed_url)
            if doc.file_path.storage.exists(doc.file_path.name):
                content_type, _ = mimetypes.guess_type(doc.file_path.name)
                return FileResponse(
                    doc.file_path.open("rb"),
                    content_type=content_type or "application/octet-stream",
                )
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        doc = self._get_authorized_document()
        path_name = doc.file_path.name if doc.file_path else ""
        is_remote = is_supabase_path(path_name)
        file_exists = (
            is_supabase_storage_configured()
            if is_remote
            else bool(path_name and doc.file_path.storage.exists(path_name))
        )
        ext = "." + path_name.rsplit(".", 1)[-1].lower() if "." in path_name else ""
        context["doc"] = serialize_document(doc)
        context["file_exists"] = file_exists
        context["storage_backend"] = "Supabase Private Storage" if is_remote else "Local Storage"
        context["is_image"] = ext in {".jpg", ".jpeg", ".png"}
        context["is_pdf"] = ext == ".pdf"
        return context
