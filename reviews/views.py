"""Client review and rating views for completed ToolUp bookings."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import TemplateView

from accounts.mixins import ClientRequiredMixin
from accounts.ui_data import serialize_booking
from bookings.models import Booking, JobRequest
from reviews.models import Review


class ReviewCreateView(ClientRequiredMixin, TemplateView):
    """Client review and 1-5 star rating form for a COMPLETED booking."""

    template_name = "reviews/review_form.html"

    def _get_completed_booking_or_404(self) -> Booking:
        booking = get_object_or_404(
            Booking.objects.select_related(
                "client",
                "technician__user",
                "technician__category",
                "review",
            ),
            pk=self.kwargs["booking_id"],
        )
        if booking.client_id != self.request.user.pk:
            raise PermissionDenied("You can only review your own completed bookings.")
        if booking.status != Booking.Status.COMPLETED:
            raise Http404("Completed booking not found for review.")
        return booking

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        booking = self._get_completed_booking_or_404()
        context["booking"] = serialize_booking(booking)
        return context

    def post(self, request, *args, **kwargs):
        booking = self._get_completed_booking_or_404()
        if hasattr(booking, "review"):
            messages.error(request, "You have already submitted a review for this booking.")
            return redirect("booking_detail", pk=booking.pk)

        raw_rating = request.POST.get("rating", "").strip()
        comment = request.POST.get("comment", "").strip()

        try:
            rating = int(raw_rating)
            if rating < 1 or rating > 5:
                raise ValueError()
        except ValueError:
            messages.error(request, "Rating must be a whole number from 1 to 5.")
            return self.get(request, *args, **kwargs)

        if not comment:
            messages.error(request, "Please enter a brief review comment.")
            return self.get(request, *args, **kwargs)

        Review.objects.create(
            booking=booking,
            client=request.user,
            technician=booking.technician,
            reviewer=request.user,
            reviewee=booking.technician.user,
            direction=Review.Direction.CLIENT_TO_PROVIDER,
            rating=rating,
            comment=comment,
        )
        tech_name = booking.technician.user.get_full_name() or booking.technician.user.username
        messages.success(
            request,
            f"Thank you! Your {rating}-star review for {tech_name} has been published.",
        )
        return redirect("technician_detail", pk=booking.technician_id)


class JobRequestReviewCreateView(LoginRequiredMixin, TemplateView):
    """Mutual 1-5 star rating form for completed Cebu City map JobRequests."""

    template_name = "reviews/mutual_review_form.html"

    def _get_authorized_request(self) -> tuple[JobRequest, str, object]:
        job_request = get_object_or_404(
            JobRequest.objects.select_related(
                "job__client",
                "job__category",
                "provider__technician_profile",
            ),
            pk=self.kwargs["request_id"],
        )
        user = self.request.user
        if job_request.job.client_id == user.pk:
            direction = Review.Direction.CLIENT_TO_PROVIDER
            reviewee = job_request.provider
        elif job_request.provider_id == user.pk:
            direction = Review.Direction.PROVIDER_TO_CLIENT
            reviewee = job_request.job.client
        else:
            raise PermissionDenied("Only participants of this completed job can submit a rating.")

        if job_request.status != JobRequest.Status.COMPLETED:
            raise Http404("Completed job request not found for rating.")
        return job_request, direction, reviewee

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        job_request, direction, reviewee = self._get_authorized_request()
        context["job_request"] = job_request
        context["direction"] = direction
        context["reviewee_name"] = reviewee.get_full_name().strip() or reviewee.username
        context["reviewee_role"] = reviewee.get_role_display()
        context["already_reviewed"] = Review.objects.filter(
            job_request=job_request,
            direction=direction,
        ).exists()
        return context

    def post(self, request, *args, **kwargs):
        job_request, direction, reviewee = self._get_authorized_request()
        if Review.objects.filter(job_request=job_request, direction=direction).exists():
            messages.error(request, "You have already rated this completed job.")
            return redirect("cebu_map")

        raw_rating = request.POST.get("rating", "").strip()
        comment = request.POST.get("comment", "").strip()
        try:
            rating = int(raw_rating)
            if rating < 1 or rating > 5:
                raise ValueError()
        except ValueError:
            messages.error(request, "Rating must be a whole number from 1 to 5.")
            return self.get(request, *args, **kwargs)

        if not comment:
            messages.error(request, "Please enter a brief review comment.")
            return self.get(request, *args, **kwargs)

        tech_profile = getattr(job_request.provider, "technician_profile", None)
        Review.objects.create(
            job_request=job_request,
            reviewer=request.user,
            reviewee=reviewee,
            client=job_request.job.client if direction == Review.Direction.CLIENT_TO_PROVIDER else None,
            technician=tech_profile if direction == Review.Direction.CLIENT_TO_PROVIDER else None,
            direction=direction,
            rating=rating,
            comment=comment,
        )
        reviewee_name = reviewee.get_full_name().strip() or reviewee.username
        messages.success(
            request,
            f"Published your {rating}-star review for {reviewee_name}.",
        )
        if direction == Review.Direction.PROVIDER_TO_CLIENT:
            return redirect("client_detail", pk=reviewee.pk)
        if tech_profile is not None:
            return redirect("technician_detail", pk=tech_profile.pk)
        return redirect("cebu_map")
