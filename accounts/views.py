"""Views for ToolUp registration, authentication, role dashboards, and user profiles."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DetailView, TemplateView, UpdateView

from bookings.models import Booking, JobPost, JobRequest
from config.constants import CEBU_CITY_BARANGAY_NAMES
from reviews.models import Review
from technicians.models import VerificationDocument
from technicians.storage import (
    SupabaseStorageError,
    is_supabase_storage_configured,
    upload_verification_document,
)

from .forms import CustomLoginForm, CustomUserRegistrationForm, UserProfileUpdateForm
from .mixins import AdminRequiredMixin, ClientRequiredMixin, TechnicianRequiredMixin
from .models import CustomUser
from .ui_data import (
    ensure_default_categories,
    ensure_technician_profile,
    filter_verified_technicians,
    get_categories_with_counts,
    serialize_booking,
    serialize_document,
    serialize_review,
    serialize_technician,
)


class HomeView(TemplateView):
    """Landing view routing logged-in users to their dashboard and guests to ToolUp home."""

    template_name = "accounts/home.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        ensure_default_categories()
        featured = filter_verified_technicians()[:3]
        context["categories"] = get_categories_with_counts()
        context["barangays"] = CEBU_CITY_BARANGAY_NAMES
        context["featured_technicians"] = featured
        return context


class RegisterView(CreateView):
    """Register a new Client or Technician account using Django password hashing."""

    model = CustomUser
    form_class = CustomUserRegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:login")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:dashboard")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
            if self.object.role == CustomUser.Role.TECHNICIAN:
                ensure_technician_profile(self.object)
        messages.success(
            self.request,
            "Account created successfully! Please log in with your new credentials.",
        )
        return response

    def form_invalid(self, form):
        messages.error(
            self.request,
            "Registration failed. Please fix the highlighted fields below.",
        )
        return super().form_invalid(form)


class UserLoginView(LoginView):
    """Authenticate registered users and route them to their role-specific dashboard."""

    authentication_form = CustomLoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        messages.success(self.request, f"Welcome back, {user.first_name or user.username}!")
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(
            self.request,
            "Invalid username or password. Please check your credentials and try again.",
        )
        return super().form_invalid(form)


class UserLogoutView(LogoutView):
    """Terminate the user's session and redirect to the login page."""

    next_page = reverse_lazy("accounts:login")

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been logged out successfully.")
        return response


class DashboardRedirectView(LoginRequiredMixin, View):
    """Dispatch authenticated users strictly to their role-specific dashboard."""

    def get(self, request, *args, **kwargs):
        user = request.user
        if user.is_admin_role:
            return redirect("accounts:admin_dashboard")
        if user.is_technician:
            return redirect("accounts:technician_dashboard")
        return redirect("accounts:client_dashboard")


class ClientDashboardView(ClientRequiredMixin, TemplateView):
    """Role-specific dashboard for Cebu City Client (Homeowner) accounts."""

    template_name = "accounts/client_dashboard.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        selected_status = self.request.GET.get("status", "").strip().upper()
        qs = (
            Booking.objects.select_related(
                "client",
                "technician__user",
                "technician__category",
                "review",
            )
            .filter(client=self.request.user)
            .order_by("-created_at", "-id")
        )
        if selected_status in set(Booking.Status.values):
            qs = qs.filter(status=selected_status)
        else:
            selected_status = ""

        map_jobs = (
            JobPost.objects.select_related("category")
            .prefetch_related("requests__provider__technician_profile")
            .filter(client=self.request.user)
            .order_by("-created_at", "-id")[:8]
        )

        context["barangay_count"] = len(CEBU_CITY_BARANGAY_NAMES)
        context["categories"] = get_categories_with_counts()
        context["barangays"] = CEBU_CITY_BARANGAY_NAMES
        context["selected_status"] = selected_status
        context["client_bookings"] = [serialize_booking(b) for b in qs]
        context["client_map_jobs"] = map_jobs
        return context


class TechnicianDashboardView(TechnicianRequiredMixin, TemplateView):
    """Role-specific dashboard for local Technician (Handyman) accounts."""

    template_name = "accounts/technician_dashboard.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        profile = ensure_technician_profile(self.request.user)
        docs = VerificationDocument.objects.select_related(
            "technician__user", "technician__category"
        ).filter(technician=profile)
        reviews = Review.objects.select_related("client").filter(technician=profile)[:5]
        selected_status = self.request.GET.get("status", "").strip().upper()
        all_bookings_qs = (
            Booking.objects.select_related(
                "client",
                "technician__user",
                "technician__category",
                "review",
            )
            .filter(technician=profile)
            .order_by("-created_at", "-id")
        )
        pending_count = all_bookings_qs.filter(status=Booking.Status.PENDING).count()
        accepted_count = all_bookings_qs.filter(status=Booking.Status.ACCEPTED).count()
        completed_count = all_bookings_qs.filter(status=Booking.Status.COMPLETED).count()

        filtered_bookings = all_bookings_qs
        if selected_status in set(Booking.Status.values):
            filtered_bookings = filtered_bookings.filter(status=selected_status)
        else:
            selected_status = ""

        provider_map_requests = (
            JobRequest.objects.select_related("job__client", "job__category")
            .filter(provider=self.request.user)
            .order_by("-created_at", "-id")[:8]
        )
        reviewed_req_ids = set(
            Review.objects.filter(
                reviewer=self.request.user,
                direction=Review.Direction.PROVIDER_TO_CLIENT,
                job_request__in=provider_map_requests,
            ).values_list("job_request_id", flat=True)
        )

        context["tech_profile"] = serialize_technician(profile)
        context["tech_documents"] = [serialize_document(d) for d in docs]
        context["tech_reviews"] = [serialize_review(r) for r in reviews]
        context["tech_bookings"] = [serialize_booking(b) for b in filtered_bookings]
        context["selected_status"] = selected_status
        context["booking_stats"] = {
            "pending": pending_count,
            "accepted": accepted_count,
            "completed": completed_count,
            "total": all_bookings_qs.count(),
        }
        context["provider_map_requests"] = provider_map_requests
        context["reviewed_req_ids"] = reviewed_req_ids
        return context


class AdminDashboardView(AdminRequiredMixin, TemplateView):
    """Role-specific dashboard for Platform Admin accounts and user access management."""

    template_name = "accounts/admin_dashboard.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        all_users_qs = CustomUser.objects.select_related("technician_profile").order_by(
            "-date_joined", "username"
        )
        filtered_users = all_users_qs
        user_q = self.request.GET.get("q", "").strip()
        role_filter = self.request.GET.get("role", "").strip().upper()
        verified_filter = self.request.GET.get("verified", "").strip().lower()

        if role_filter in {CustomUser.Role.CLIENT, CustomUser.Role.TECHNICIAN, CustomUser.Role.ADMIN}:
            filtered_users = filtered_users.filter(role=role_filter)
        else:
            role_filter = ""

        if verified_filter == "yes":
            filtered_users = filtered_users.filter(
                Q(is_verified=True) | Q(technician_profile__is_verified=True)
            )
        elif verified_filter == "no":
            filtered_users = filtered_users.filter(is_verified=False).exclude(
                technician_profile__is_verified=True
            )
        else:
            verified_filter = ""

        if user_q:
            filtered_users = filtered_users.filter(
                Q(username__icontains=user_q)
                | Q(first_name__icontains=user_q)
                | Q(last_name__icontains=user_q)
                | Q(email__icontains=user_q)
            )

        pending_docs_qs = VerificationDocument.objects.select_related(
            "technician__user", "technician__category", "user"
        ).filter(status=VerificationDocument.Status.PENDING)
        bookings_qs = Booking.objects.select_related(
            "client",
            "technician__user",
            "technician__category",
            "review",
        ).order_by("-created_at", "-id")
        context["users_list"] = filtered_users
        context["user_q"] = user_q
        context["role_filter"] = role_filter
        context["verified_filter"] = verified_filter
        context["total_users"] = all_users_qs.count()
        context["client_count"] = all_users_qs.filter(role=CustomUser.Role.CLIENT).count()
        context["technician_count"] = all_users_qs.filter(role=CustomUser.Role.TECHNICIAN).count()
        context["active_users_count"] = all_users_qs.filter(is_active=True).count()
        context["pending_documents"] = [serialize_document(d) for d in pending_docs_qs]
        context["pending_docs_count"] = pending_docs_qs.count()
        context["total_bookings_count"] = bookings_qs.count()
        context["recent_bookings"] = [serialize_booking(b) for b in bookings_qs[:5]]
        return context


class AdminToggleUserActiveView(AdminRequiredMixin, View):
    """Allow Admins to activate or deactivate non-self user accounts."""

    http_method_names = ["post"]

    def post(self, request, pk: int, *args, **kwargs):
        target_user = get_object_or_404(CustomUser, pk=pk)
        if target_user.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own admin account.")
            return redirect("accounts:admin_dashboard")

        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=["is_active"])
        state_label = "activated" if target_user.is_active else "deactivated"
        messages.success(request, f"Account '{target_user.username}' has been {state_label}.")
        return redirect("accounts:admin_dashboard")


class OwnProfileMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Ensure users can only view and edit their own account profile."""

    def test_func(self) -> bool:
        target_pk = self.kwargs.get("pk")
        if target_pk is None:
            return True
        return int(target_pk) == self.request.user.pk

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied("You can only view and edit your own profile.")
        return super().handle_no_permission()

    def get_object(self, queryset=None) -> CustomUser:
        return self.request.user


class ProfileDetailView(OwnProfileMixin, DetailView):
    """Display the currently logged-in user's account profile."""

    model = CustomUser
    template_name = "accounts/profile_detail.html"
    context_object_name = "profile_user"


class ProfileUpdateView(OwnProfileMixin, UpdateView):
    """Allow the currently logged-in user to update their own profile details."""

    model = CustomUser
    form_class = UserProfileUpdateForm
    template_name = "accounts/profile_form.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        messages.success(self.request, "Your profile has been updated successfully.")
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(
            self.request,
            "Could not update your profile. Please fix the errors below.",
        )
        return super().form_invalid(form)


class ClientPublicProfileView(LoginRequiredMixin, TemplateView):
    """Authenticated profile view for Cebu City Clients (Admins have no public profile)."""

    template_name = "accounts/client_public_profile.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        client_user = (
            CustomUser.objects.filter(
                pk=self.kwargs["pk"],
                role=CustomUser.Role.CLIENT,
                is_active=True,
            )
            .first()
        )
        if client_user is None:
            raise Http404("Client profile not found.")

        reviews_qs = Review.objects.select_related("reviewer", "client").filter(
            reviewee=client_user,
            direction=Review.Direction.PROVIDER_TO_CLIENT,
        )
        agg = reviews_qs.aggregate(avg=Avg("rating"), total=Count("id"))
        approved_docs = [
            doc.get_document_type_display()
            for doc in VerificationDocument.objects.filter(
                user=client_user,
                status=VerificationDocument.Status.APPROVED,
            )
        ]
        open_jobs = JobPost.objects.select_related("category").filter(
            client=client_user,
            status=JobPost.Status.OPEN,
        )[:6]

        first = (client_user.first_name or "").strip()
        last = (client_user.last_name or "").strip()
        initials = (
            f"{first[0]}{last[0]}".upper()
            if first and last
            else (first or client_user.username or "CL")[:2].upper()
        )

        context["client_profile"] = {
            "id": client_user.pk,
            "full_name": client_user.get_full_name().strip() or client_user.username,
            "username": client_user.username,
            "initials": initials,
            "barangay": client_user.barangay or "Cebu City",
            "bio": client_user.bio or "Registered Cebu City homeowner on ToolUp.",
            "is_verified": client_user.is_verified,
            "date_joined": client_user.date_joined,
            "avg_rating": f"{float(agg['avg'] or 0.0):.1f}",
            "review_count": agg["total"] or 0,
        }
        context["verified_docs"] = approved_docs
        context["reviews"] = [serialize_review(r) for r in reviews_qs]
        context["open_jobs"] = open_jobs
        return context


class ClientVerificationUploadView(ClientRequiredMixin, TemplateView):
    """Allow Clients to upload Government ID and Barangay Clearance for Admin verification."""

    template_name = "accounts/client_verification.html"

    ALLOWED_CLIENT_DOC_TYPES = {
        VerificationDocument.DocumentType.GOVERNMENT_ID,
        VerificationDocument.DocumentType.BARANGAY_CLEARANCE,
    }

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        docs = list(
            VerificationDocument.objects.select_related("user").filter(user=self.request.user)
        )
        approved_types = {
            d.document_type
            for d in docs
            if d.status == VerificationDocument.Status.APPROVED
            and d.document_type in self.ALLOWED_CLIENT_DOC_TYPES
        }
        approved_count = len(approved_types)
        context["documents"] = [serialize_document(d) for d in docs]
        context["approved_count"] = approved_count
        context["progress_percent"] = int((approved_count / 2) * 100)
        return context

    def post(self, request, *args, **kwargs):
        doc_type = request.POST.get("document_type", "").strip()
        uploaded_file = request.FILES.get("file_path")

        if doc_type not in self.ALLOWED_CLIENT_DOC_TYPES:
            messages.error(request, "Please select Government ID or Barangay Clearance.")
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
                    owner_prefix=f"clients/user_{request.user.pk}",
                    doc_type=doc_type,
                )
            except SupabaseStorageError as exc:
                messages.error(request, f"Could not store credential in private storage: {exc}")
                return self.get(request, *args, **kwargs)

        VerificationDocument.objects.update_or_create(
            user=request.user,
            technician=None,
            document_type=doc_type,
            defaults={
                "file_path": stored_file,
                "status": VerificationDocument.Status.PENDING,
                "rejection_reason": "",
            },
        )
        messages.success(
            request,
            f"Credential '{uploaded_file.name}' uploaded and queued for Admin verification.",
        )
        return redirect("accounts:client_verification")
