"""Booking creation, detail, and status transition views for ToolUp."""

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.generic import TemplateView

from accounts.mixins import ClientRequiredMixin
from accounts.ui_data import (
    TIME_SLOT_LABELS,
    get_taken_slots,
    serialize_booking,
    serialize_technician,
)
from bookings.models import Booking
from config.constants import CEBU_CITY_BARANGAY_NAMES, CEBU_CITY_BARANGAY_SET, TIME_SLOTS
from technicians.models import TechnicianProfile


class BookingCreateView(ClientRequiredMixin, TemplateView):
    """Client form to schedule an available date and fixed time slot with a verified technician."""

    template_name = "bookings/booking_form.html"
    slot_partial_template_name = "components/_slot_picker.html"

    def get_template_names(self) -> list[str]:
        if (
            self.request.method == "GET"
            and (
                self.request.headers.get("X-Requested-With") == "XMLHttpRequest"
                or self.request.GET.get("partial") == "slots"
            )
        ):
            return [self.slot_partial_template_name]
        return [self.template_name]

    def _get_technician_or_404(self) -> TechnicianProfile:
        profile = (
            TechnicianProfile.objects.select_related("user", "category")
            .filter(
                pk=self.kwargs["technician_id"],
                is_verified=True,
                is_accepting_bookings=True,
                user__is_active=True,
            )
            .first()
        )
        if profile is None:
            raise Http404("Bookable verified technician not found.")
        return profile

    def _resolve_selected_date(self) -> date:
        today = timezone.localdate()
        raw_date = (
            self.request.POST.get("service_date")
            or self.request.GET.get("date")
            or ""
        ).strip()
        if raw_date:
            try:
                parsed = date.fromisoformat(raw_date)
                if parsed >= today:
                    return parsed
            except ValueError:
                pass
        return today + timedelta(days=1)

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        profile = self._get_technician_or_404()
        today = timezone.localdate()
        selected_date = self._resolve_selected_date()
        taken = set(get_taken_slots(profile, selected_date))

        slot_options = []
        default_assigned = False
        for code, label in TIME_SLOTS:
            is_taken = code in taken
            is_default = (not is_taken) and (not default_assigned)
            if is_default:
                default_assigned = True
            slot_options.append(
                {
                    "code": code,
                    "label": label,
                    "is_taken": is_taken,
                    "is_default": is_default,
                }
            )

        context["technician"] = serialize_technician(profile, taken_slots=list(taken))
        context["barangays"] = CEBU_CITY_BARANGAY_NAMES
        context["slot_options"] = slot_options
        context["min_date"] = today.isoformat()
        context["default_date"] = selected_date.isoformat()
        return context

    def post(self, request, *args, **kwargs):
        profile = self._get_technician_or_404()
        service_date_raw = request.POST.get("service_date", "").strip()
        time_slot = request.POST.get("time_slot", "").strip()
        barangay = request.POST.get("barangay", "").strip()
        service_address = request.POST.get("service_address", "").strip()
        issue_description = request.POST.get("issue_description", "").strip()

        if profile.user_id == request.user.pk:
            messages.error(request, "You cannot book your own technician profile.")
            return self.get(request, *args, **kwargs)

        try:
            parsed_date = date.fromisoformat(service_date_raw)
            if parsed_date < timezone.localdate():
                raise ValueError()
        except ValueError:
            messages.error(request, "Service date must be today or a future date.")
            return self.get(request, *args, **kwargs)

        if time_slot not in TIME_SLOT_LABELS:
            messages.error(request, "Selected time slot is invalid.")
            return self.get(request, *args, **kwargs)

        if barangay not in CEBU_CITY_BARANGAY_SET or not service_address:
            messages.error(request, "Please provide a valid Cebu City barangay and street address.")
            return self.get(request, *args, **kwargs)

        if not issue_description:
            messages.error(request, "Please describe the household repair issue.")
            return self.get(request, *args, **kwargs)

        full_address = (
            service_address
            if barangay.lower() in service_address.lower()
            else f"{service_address} (Brgy. {barangay}, Cebu City)"
        )

        if time_slot in set(get_taken_slots(profile, parsed_date)):
            messages.error(request, "Selected time slot is already booked for this date.")
            return self.get(request, *args, **kwargs)

        try:
            with transaction.atomic():
                booking = Booking.objects.create(
                    client=request.user,
                    technician=profile,
                    service_date=parsed_date,
                    time_slot=time_slot,
                    service_address=full_address,
                    issue_description=issue_description,
                    status=Booking.Status.PENDING,
                )
        except IntegrityError:
            messages.error(
                request, "Selected time slot was just reserved. Please pick another slot."
            )
            return self.get(request, *args, **kwargs)

        tech_name = profile.user.get_full_name() or profile.user.username
        messages.success(
            request,
            f"Booking #{booking.pk} created for {tech_name} on {service_date_raw} "
            f"({TIME_SLOT_LABELS[time_slot]}).",
        )
        return redirect("booking_detail", pk=booking.pk)


class BookingDetailView(LoginRequiredMixin, TemplateView):
    """Booking details view with strict ownership and Section 9 status transition controls."""

    template_name = "bookings/booking_detail.html"

    def _get_authorized_booking(self) -> Booking:
        booking = get_object_or_404(
            Booking.objects.select_related(
                "client",
                "technician__user",
                "technician__category",
                "review",
            ),
            pk=self.kwargs["pk"],
        )
        user = self.request.user
        is_owner_client = booking.client_id == user.pk
        is_owner_tech = booking.technician.user_id == user.pk
        if not (is_owner_client or is_owner_tech or user.is_admin_role):
            raise PermissionDenied("You do not have permission to view this booking.")
        return booking

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        booking = self._get_authorized_booking()
        context["booking"] = serialize_booking(booking)
        return context

    def post(self, request, *args, **kwargs):
        booking = self._get_authorized_booking()
        action = request.POST.get("action", "").strip()
        status = booking.status
        user = request.user
        next_target = request.POST.get("next", "").strip()

        def _redirect_after():
            if next_target == "dashboard":
                return redirect("accounts:dashboard")
            return redirect("booking_detail", pk=booking.pk)

        if status in {Booking.Status.COMPLETED, Booking.Status.CANCELLED}:
            messages.error(
                request, f"Booking #{booking.pk} is already {status} and cannot be changed."
            )
            return _redirect_after()

        is_owner_tech = user.is_technician and booking.technician.user_id == user.pk
        is_owner_client = user.is_client and booking.client_id == user.pk

        if action in {"accept", "decline", "complete"} and not is_owner_tech:
            raise PermissionDenied("Only the assigned technician can perform this transition.")

        if action == "cancel" and not (is_owner_client or is_owner_tech):
            raise PermissionDenied(
                "Only the booking client or assigned technician can cancel a booking."
            )

        valid_transitions = {
            (Booking.Status.PENDING, "accept"): Booking.Status.ACCEPTED,
            (Booking.Status.PENDING, "decline"): Booking.Status.CANCELLED,
            (Booking.Status.PENDING, "cancel"): Booking.Status.CANCELLED,
            (Booking.Status.ACCEPTED, "complete"): Booking.Status.COMPLETED,
            (Booking.Status.ACCEPTED, "cancel"): Booking.Status.CANCELLED,
        }
        next_status = valid_transitions.get((status, action))
        if next_status is None:
            messages.error(request, f"Transition '{action}' is not allowed from {status}.")
            return _redirect_after()

        booking.status = next_status
        booking.save(update_fields=["status"])
        messages.success(
            request,
            f"Booking #{booking.pk} updated: {status} -> {next_status}.",
        )
        return _redirect_after()
