"""Client review and rating views for completed ToolUp bookings."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import TemplateView

from accounts.mixins import ClientRequiredMixin
from accounts.ui_data import serialize_booking
from bookings.models import Booking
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
            rating=rating,
            comment=comment,
        )
        tech_name = booking.technician.user.get_full_name() or booking.technician.user.username
        messages.success(
            request,
            f"Thank you! Your {rating}-star review for {tech_name} has been published.",
        )
        return redirect("technician_detail", pk=booking.technician_id)
