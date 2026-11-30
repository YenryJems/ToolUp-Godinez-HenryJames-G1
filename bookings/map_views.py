"""Interactive Cebu City 75|25 job map views and JSON endpoints."""

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from accounts.mixins import ClientRequiredMixin, TechnicianRequiredMixin
from accounts.models import CustomUser
from accounts.ui_data import ensure_default_categories, get_categories_with_counts
from bookings.models import JobPost, JobRequest
from config.constants import (
    CEBU_BARANGAY_COORDS,
    CEBU_CITY_BARANGAY_NAMES,
    CEBU_CITY_BARANGAY_SET,
    CEBU_CITY_CENTER,
    get_barangay_coords,
)
from reviews.models import Review
from services.models import ServiceCategory
from technicians.models import TechnicianProfile, VerificationDocument


def _is_ajax(request) -> bool:
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


def _resolve_role_mode(user) -> str:
    if not user.is_authenticated:
        return "guest"
    if user.is_admin_role:
        return "admin"
    if user.is_technician:
        return "provider"
    return "client"


def _user_approved_doc_labels(user: CustomUser) -> list[str]:
    docs_qs = VerificationDocument.objects.filter(
        status=VerificationDocument.Status.APPROVED
    ).filter(Q(user=user) | Q(technician__user=user))
    labels: list[str] = []
    for doc in docs_qs:
        label = doc.get_document_type_display()
        if label not in labels:
            labels.append(label)
    return labels


def _serialize_job_request(req: JobRequest) -> dict:
    provider = req.provider
    tech_profile = getattr(provider, "technician_profile", None)
    avg_rating = 0.0
    review_count = 0
    category_name = "Service Provider"
    barangay = provider.barangay or "Cebu City"
    profile_url = ""
    is_verified = provider.is_verified

    if tech_profile is not None:
        agg = Review.objects.filter(
            Q(technician=tech_profile)
            | Q(reviewee=provider, direction=Review.Direction.CLIENT_TO_PROVIDER)
        ).aggregate(avg=Avg("rating"), total=Count("id", distinct=True))
        avg_rating = float(agg["avg"] or 0.0)
        review_count = agg["total"] or 0
        category_name = tech_profile.category.name
        barangay = tech_profile.barangay
        profile_url = reverse("technician_detail", args=[tech_profile.pk])
        is_verified = is_verified or tech_profile.is_verified

    has_client_review = Review.objects.filter(
        job_request=req, direction=Review.Direction.CLIENT_TO_PROVIDER
    ).exists()

    return {
        "id": req.pk,
        "provider_id": provider.pk,
        "provider_name": provider.get_full_name().strip() or provider.username,
        "provider_username": provider.username,
        "category_name": category_name,
        "barangay": barangay,
        "is_verified": is_verified,
        "avg_rating": f"{avg_rating:.1f}",
        "review_count": review_count,
        "verified_docs": _user_approved_doc_labels(provider),
        "profile_url": profile_url,
        "message": req.message,
        "status": req.status,
        "created_at": timezone.localtime(req.created_at).strftime("%b %d, %Y %I:%M %p"),
        "decision_url": reverse("map_request_decision", args=[req.pk]),
        "complete_url": reverse("map_request_complete", args=[req.pk]),
        "review_url": reverse("job_request_review", args=[req.pk]),
        "has_client_review": has_client_review,
    }


def serialize_job_post(job: JobPost, viewer) -> dict:
    """Serialize a JobPost for the 75|25 Cebu City map with role-aware fields."""
    role_mode = _resolve_role_mode(viewer)
    client_user = job.client
    client_name = client_user.get_full_name().strip() or client_user.username
    client_docs = _user_approved_doc_labels(client_user)
    client_agg = Review.objects.filter(
        reviewee=client_user,
        direction=Review.Direction.PROVIDER_TO_CLIENT,
    ).aggregate(avg=Avg("rating"), total=Count("id"))

    all_requests = list(job.requests.all())
    approved_count = sum(
        1 for r in all_requests if r.status in {JobRequest.Status.APPROVED, JobRequest.Status.COMPLETED}
    )
    pending_count = sum(1 for r in all_requests if r.status == JobRequest.Status.PENDING)

    my_request = None
    if role_mode == "provider":
        for req in all_requests:
            if req.provider_id == viewer.pk:
                has_provider_review = Review.objects.filter(
                    job_request=req, direction=Review.Direction.PROVIDER_TO_CLIENT
                ).exists()
                my_request = {
                    "id": req.pk,
                    "status": req.status,
                    "message": req.message,
                    "complete_url": reverse("map_request_complete", args=[req.pk]),
                    "review_url": reverse("job_request_review", args=[req.pk]),
                    "has_provider_review": has_provider_review,
                }
                break

    can_manage = (role_mode == "client" and job.client_id == viewer.pk) or role_mode == "admin"
    serialized_requests = (
        [_serialize_job_request(r) for r in all_requests] if can_manage else []
    )

    return {
        "id": job.pk,
        "title": job.title,
        "description": job.description,
        "category_slug": job.category.slug,
        "category_name": job.category.name,
        "category_icon": job.category.icon,
        "workforce_needed": job.workforce_needed,
        "approved_count": approved_count,
        "pending_count": pending_count,
        "barangay": job.barangay,
        "address": job.address,
        "latitude": float(job.latitude),
        "longitude": float(job.longitude),
        "is_locked": job.is_locked,
        "status": job.status,
        "created_at": timezone.localtime(job.created_at).strftime("%b %d, %Y"),
        "client": {
            "id": client_user.pk,
            "name": client_name,
            "barangay": client_user.barangay or job.barangay,
            "contact": client_user.contact_number or "Verified via ToolUp",
            "is_verified": client_user.is_verified,
            "avg_rating": f"{float(client_agg['avg'] or 0.0):.1f}",
            "review_count": client_agg["total"] or 0,
            "profile_url": reverse("client_detail", args=[client_user.pk]),
            "verified_docs": client_docs,
        },
        "is_owner": viewer.is_authenticated and job.client_id == viewer.pk,
        "my_request": my_request,
        "requests": serialized_requests,
        "toggle_lock_url": reverse("map_job_toggle_lock", args=[job.pk]),
        "request_url": reverse("map_job_request", args=[job.pk]),
    }


def query_filtered_jobs(request) -> list[dict]:
    """Return serialized JobPost list filtered by role permissions and query params."""
    role_mode = _resolve_role_mode(request.user)
    qs = (
        JobPost.objects.select_related("client", "category")
        .prefetch_related("requests__provider__technician_profile__category")
        .exclude(status=JobPost.Status.CANCELLED)
    )

    if role_mode == "client":
        qs = qs.filter(client=request.user)
    elif role_mode == "guest":
        qs = qs.filter(is_locked=False, status=JobPost.Status.OPEN)

    query = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    barangay = request.GET.get("barangay", "").strip()
    lock_state = request.GET.get("lock_state", "").strip().lower()

    if category:
        qs = qs.filter(category__slug=category)
    if barangay:
        qs = qs.filter(barangay=barangay)
    if lock_state == "unlocked":
        qs = qs.filter(is_locked=False)
    elif lock_state == "locked":
        qs = qs.filter(is_locked=True)
    if query:
        qs = qs.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(barangay__icontains=query)
            | Q(address__icontains=query)
            | Q(category__name__icontains=query)
        )

    return [serialize_job_post(job, request.user) for job in qs]


class CebuMapView(LoginRequiredMixin, TemplateView):
    """75|25 interactive Cebu City GTA6-style map & job board for authenticated ToolUp roles."""

    template_name = "bookings/cebu_map.html"

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        ensure_default_categories()
        role_mode = _resolve_role_mode(self.request.user)
        jobs = query_filtered_jobs(self.request)

        context["role_mode"] = role_mode
        context["google_maps_api_key"] = getattr(settings, "GOOGLE_MAPS_API_KEY", "")
        context["categories"] = get_categories_with_counts()
        context["barangays"] = CEBU_CITY_BARANGAY_NAMES
        context["cebu_center"] = {
            "lat": CEBU_CITY_CENTER[0],
            "lng": CEBU_CITY_CENTER[1],
        }
        context["barangay_coords"] = {
            name: {"lat": coords[0], "lng": coords[1]}
            for name, coords in CEBU_BARANGAY_COORDS.items()
        }
        context["initial_jobs"] = jobs
        context["initial_jobs_count"] = len(jobs)

        if role_mode == "admin":
            providers = TechnicianProfile.objects.select_related("user", "category").order_by(
                "-is_verified", "user__first_name"
            )
            clients = (
                CustomUser.objects.filter(role=CustomUser.Role.CLIENT)
                .annotate(annotated_job_count=Count("job_posts"))
                .order_by("-is_verified", "first_name", "username")
            )
            context["admin_providers"] = [
                {
                    "id": p.pk,
                    "name": p.user.get_full_name().strip() or p.user.username,
                    "category": p.category.name,
                    "barangay": p.barangay,
                    "is_verified": p.is_verified,
                    "profile_url": reverse("technician_detail", args=[p.pk]),
                }
                for p in providers
            ]
            context["admin_clients"] = [
                {
                    "id": c.pk,
                    "name": c.get_full_name().strip() or c.username,
                    "username": c.username,
                    "barangay": c.barangay or "Cebu City",
                    "is_verified": c.is_verified,
                    "job_count": c.annotated_job_count,
                    "profile_url": reverse("client_detail", args=[c.pk]),
                }
                for c in clients
            ]

        return context


class MapJobsApiView(LoginRequiredMixin, View):
    """JSON endpoint returning live filtered Cebu City job pins for the map and 25% drawer."""

    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        jobs = query_filtered_jobs(request)
        return JsonResponse(
            {
                "role_mode": _resolve_role_mode(request.user),
                "count": len(jobs),
                "jobs": jobs,
            }
        )


class MapJobCreateView(ClientRequiredMixin, View):
    """Client endpoint to register a new work location and job post directly on the Cebu map."""

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        ensure_default_categories()
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        category_slug = request.POST.get("category", "").strip()
        barangay = request.POST.get("barangay", "").strip()
        address = request.POST.get("address", "").strip()
        raw_workforce = request.POST.get("workforce_needed", "1").strip()
        raw_lat = request.POST.get("latitude", "").strip()
        raw_lng = request.POST.get("longitude", "").strip()

        def _fail(msg: str, status: int = 400):
            if _is_ajax(request):
                return JsonResponse({"ok": False, "error": msg}, status=status)
            messages.error(request, msg)
            return redirect("cebu_map")

        if not title or len(title) < 3:
            return _fail("Please provide a clear job title (at least 3 characters).")
        if not description:
            return _fail("Please describe the work needed at this location.")
        category = ServiceCategory.objects.filter(slug=category_slug).first()
        if category is None:
            return _fail("Please select a valid service category.")
        if barangay not in CEBU_CITY_BARANGAY_SET:
            return _fail("Please select a valid Cebu City barangay.")
        if not address:
            return _fail("Please enter the street address or landmark.")

        try:
            workforce_needed = int(raw_workforce)
            if workforce_needed < 1 or workforce_needed > 50:
                raise ValueError()
        except ValueError:
            return _fail("Workforce needed must be a whole number between 1 and 50.")

        default_lat, default_lng = get_barangay_coords(barangay)
        try:
            latitude = Decimal(raw_lat) if raw_lat else Decimal(f"{default_lat:.6f}")
            longitude = Decimal(raw_lng) if raw_lng else Decimal(f"{default_lng:.6f}")
        except InvalidOperation:
            latitude = Decimal(f"{default_lat:.6f}")
            longitude = Decimal(f"{default_lng:.6f}")

        job = JobPost.objects.create(
            client=request.user,
            category=category,
            title=title,
            description=description,
            workforce_needed=workforce_needed,
            barangay=barangay,
            address=address,
            latitude=latitude,
            longitude=longitude,
            is_locked=False,
            status=JobPost.Status.OPEN,
        )

        if _is_ajax(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": f"Job '{job.title}' pinned in Brgy. {job.barangay}.",
                    "job": serialize_job_post(job, request.user),
                },
                status=201,
            )
        messages.success(request, f"Job '{job.title}' pinned on the Cebu City map.")
        return redirect("cebu_map")


class MapJobToggleLockView(ClientRequiredMixin, View):
    """Allow the owning Client to lock or unlock their registered job against new provider requests."""

    http_method_names = ["post"]

    def post(self, request, pk: int, *args, **kwargs):
        job = get_object_or_404(
            JobPost.objects.select_related("client", "category").prefetch_related(
                "requests__provider__technician_profile__category"
            ),
            pk=pk,
        )
        if job.client_id != request.user.pk:
            raise PermissionDenied("Only the client who posted this job can lock or unlock it.")

        job.is_locked = not job.is_locked
        job.save(update_fields=["is_locked"])
        state_label = "locked (provider requests blocked)" if job.is_locked else "unlocked (open for requests)"

        if _is_ajax(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": f"Job '{job.title}' is now {state_label}.",
                    "job": serialize_job_post(job, request.user),
                }
            )
        messages.success(request, f"Job '{job.title}' is now {state_label}.")
        return redirect("cebu_map")


class MapJobRequestCreateView(TechnicianRequiredMixin, View):
    """Allow a Service Provider to submit a work request for an unlocked Cebu City job."""

    http_method_names = ["post"]

    def post(self, request, pk: int, *args, **kwargs):
        job = get_object_or_404(
            JobPost.objects.select_related("client", "category").prefetch_related(
                "requests__provider__technician_profile__category"
            ),
            pk=pk,
        )
        note = request.POST.get("message", "").strip()

        def _fail(msg: str, status: int = 400):
            if _is_ajax(request):
                return JsonResponse({"ok": False, "error": msg}, status=status)
            messages.error(request, msg)
            return redirect("cebu_map")

        if job.is_locked:
            return _fail("This job is currently locked by the client and cannot accept requests.")
        if job.status != JobPost.Status.OPEN:
            return _fail("This job is no longer open for new requests.")

        try:
            with transaction.atomic():
                JobRequest.objects.create(
                    job=job,
                    provider=request.user,
                    message=note or "Available to take this Cebu City job.",
                    status=JobRequest.Status.PENDING,
                )
        except IntegrityError:
            return _fail("You have already submitted a request for this job.")

        # Reload with updated requests for serialized response
        job = (
            JobPost.objects.select_related("client", "category")
            .prefetch_related("requests__provider__technician_profile__category")
            .get(pk=job.pk)
        )
        if _is_ajax(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": f"Work request sent to {job.client.get_full_name() or job.client.username}.",
                    "job": serialize_job_post(job, request.user),
                },
                status=201,
            )
        messages.success(request, f"Your request for '{job.title}' is now pending client review.")
        return redirect("cebu_map")


class MapJobRequestDecisionView(ClientRequiredMixin, View):
    """Allow the owning Client to approve or disapprove a Service Provider's job request."""

    http_method_names = ["post"]

    def post(self, request, pk: int, *args, **kwargs):
        job_request = get_object_or_404(
            JobRequest.objects.select_related("job__client", "job__category", "provider"),
            pk=pk,
        )
        if job_request.job.client_id != request.user.pk:
            raise PermissionDenied("Only the job owner can approve or disapprove provider requests.")

        decision = request.POST.get("decision", "").strip().lower()
        if decision == "approve":
            job_request.status = JobRequest.Status.APPROVED
            verb = "approved"
        elif decision == "disapprove":
            job_request.status = JobRequest.Status.DISAPPROVED
            verb = "disapproved"
        else:
            msg = "Decision must be either 'approve' or 'disapprove'."
            if _is_ajax(request):
                return JsonResponse({"ok": False, "error": msg}, status=400)
            messages.error(request, msg)
            return redirect("cebu_map")

        with transaction.atomic():
            job_request.save(update_fields=["status"])
        job = (
            JobPost.objects.select_related("client", "category")
            .prefetch_related("requests__provider__technician_profile__category")
            .get(pk=job_request.job_id)
        )
        provider_name = job_request.provider.get_full_name().strip() or job_request.provider.username

        if _is_ajax(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": f"Request from {provider_name} {verb}.",
                    "job": serialize_job_post(job, request.user),
                }
            )
        messages.success(request, f"Request from {provider_name} {verb}.")
        return redirect("cebu_map")


class MapJobRequestCompleteView(LoginRequiredMixin, View):
    """Allow the owning Client or assigned Service Provider to mark an APPROVED map request COMPLETED."""

    http_method_names = ["post"]

    def post(self, request, pk: int, *args, **kwargs):
        job_request = get_object_or_404(
            JobRequest.objects.select_related("job__client", "job__category", "provider"),
            pk=pk,
        )
        is_participant = request.user.pk in {job_request.job.client_id, job_request.provider_id}
        if not is_participant:
            raise PermissionDenied("Only the job client or assigned service provider can complete this request.")

        if job_request.status != JobRequest.Status.APPROVED:
            msg = "Only APPROVED job requests can be marked as completed."
            if _is_ajax(request):
                return JsonResponse({"ok": False, "error": msg}, status=400)
            messages.error(request, msg)
            return redirect("cebu_map")

        job_request.status = JobRequest.Status.COMPLETED
        job_request.save(update_fields=["status"])

        job = (
            JobPost.objects.select_related("client", "category")
            .prefetch_related("requests__provider__technician_profile__category")
            .get(pk=job_request.job_id)
        )
        if _is_ajax(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": "Job marked completed! Both parties can now submit a 1–5 star rating.",
                    "job": serialize_job_post(job, request.user),
                }
            )
        messages.success(request, "Job marked completed! You can now submit a 1–5 star rating.")
        next_url = request.POST.get("next", "").strip()
        if next_url == "dashboard":
            return redirect("accounts:dashboard")
        return redirect("cebu_map")
