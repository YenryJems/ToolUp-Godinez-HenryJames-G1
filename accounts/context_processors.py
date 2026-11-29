"""Lightweight sidebar notification badge counts for authenticated ToolUp users."""

from bookings.models import Booking, JobRequest
from technicians.models import VerificationDocument


def sidebar_badges(request) -> dict:
    """Expose pending review/request counts for the minimalist dashboard sidebar."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}

    if user.is_admin_role:
        return {
            "sidebar_pending_verifications": VerificationDocument.objects.filter(
                status=VerificationDocument.Status.PENDING
            ).count(),
        }

    if user.is_technician:
        profile = getattr(user, "technician_profile", None)
        pending_bookings = (
            Booking.objects.filter(technician=profile, status=Booking.Status.PENDING).count()
            if profile is not None
            else 0
        )
        return {
            "sidebar_pending_bookings": pending_bookings,
        }

    return {
        "sidebar_pending_map_requests": JobRequest.objects.filter(
            job__client=user,
            status=JobRequest.Status.PENDING,
        ).count(),
    }
