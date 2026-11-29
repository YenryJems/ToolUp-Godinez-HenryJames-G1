"""Root URL configuration for ToolUp."""

from django.contrib import admin
from django.contrib.staticfiles.views import serve as staticfiles_serve
from django.urls import include, path, re_path

from accounts.views import ClientPublicProfileView, HomeView
from bookings.map_views import (
    CebuMapView,
    MapJobCreateView,
    MapJobRequestCompleteView,
    MapJobRequestCreateView,
    MapJobRequestDecisionView,
    MapJobsApiView,
    MapJobToggleLockView,
)
from bookings.views import BookingCreateView, BookingDetailView
from reviews.views import JobRequestReviewCreateView, ReviewCreateView
from services.views import ServiceDirectoryView
from technicians.views import (
    AdminVerificationQueueView,
    TechnicianPublicProfileView,
    TechnicianServiceOptionsView,
    TechnicianVerificationUploadView,
    VerificationDocumentPreviewView,
)

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("map/", CebuMapView.as_view(), name="cebu_map"),
    path("map/api/jobs/", MapJobsApiView.as_view(), name="map_jobs_api"),
    path("map/jobs/create/", MapJobCreateView.as_view(), name="map_job_create"),
    path(
        "map/jobs/<int:pk>/toggle-lock/",
        MapJobToggleLockView.as_view(),
        name="map_job_toggle_lock",
    ),
    path(
        "map/jobs/<int:pk>/request/",
        MapJobRequestCreateView.as_view(),
        name="map_job_request",
    ),
    path(
        "map/requests/<int:pk>/decision/",
        MapJobRequestDecisionView.as_view(),
        name="map_request_decision",
    ),
    path(
        "map/requests/<int:pk>/complete/",
        MapJobRequestCompleteView.as_view(),
        name="map_request_complete",
    ),
    path("directory/", ServiceDirectoryView.as_view(), name="directory"),
    path(
        "clients/<int:pk>/",
        ClientPublicProfileView.as_view(),
        name="client_detail",
    ),
    path(
        "technicians/<int:pk>/",
        TechnicianPublicProfileView.as_view(),
        name="technician_detail",
    ),
    path(
        "technicians/profile/edit/",
        TechnicianServiceOptionsView.as_view(),
        name="technician_profile_edit",
    ),
    path(
        "technicians/verification/",
        TechnicianVerificationUploadView.as_view(),
        name="technician_verification",
    ),
    path(
        "technicians/documents/<int:pk>/",
        VerificationDocumentPreviewView.as_view(),
        name="document_preview",
    ),
    path(
        "dashboard/admin/verifications/",
        AdminVerificationQueueView.as_view(),
        name="admin_verification_queue",
    ),
    path(
        "bookings/create/<int:technician_id>/",
        BookingCreateView.as_view(),
        name="booking_create",
    ),
    path(
        "bookings/<int:pk>/",
        BookingDetailView.as_view(),
        name="booking_detail",
    ),
    path(
        "reviews/create/<int:booking_id>/",
        ReviewCreateView.as_view(),
        name="review_create",
    ),
    path(
        "reviews/job-request/<int:request_id>/",
        JobRequestReviewCreateView.as_view(),
        name="job_request_review",
    ),
    path("accounts/", include("accounts.urls")),
    path("admin/", admin.site.urls),
    re_path(r"^static/(?P<path>.*)$", staticfiles_serve, {"insecure": True}),
]
