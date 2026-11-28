"""Service directory and search views for ToolUp."""

from django.views.generic import TemplateView

from accounts.ui_data import (
    ensure_default_categories,
    filter_verified_technicians,
    get_categories_with_counts,
)
from config.constants import CEBU_CITY_BARANGAY_NAMES


class ServiceDirectoryView(TemplateView):
    """Searchable and filterable Cebu City verified technician directory."""

    template_name = "services/directory.html"
    partial_template_name = "components/_directory_results.html"

    def get_template_names(self) -> list[str]:
        if (
            self.request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or self.request.GET.get("partial") == "1"
        ):
            return [self.partial_template_name]
        return [self.template_name]

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        ensure_default_categories()
        query = self.request.GET.get("q", "").strip()
        selected_category = self.request.GET.get("category", "").strip()
        selected_barangay = self.request.GET.get("barangay", "").strip()

        context["query"] = query
        context["selected_category"] = selected_category
        context["selected_barangay"] = selected_barangay
        context["categories"] = get_categories_with_counts()
        context["barangays"] = CEBU_CITY_BARANGAY_NAMES
        context["technicians"] = filter_verified_technicians(
            query=query,
            category=selected_category,
            barangay=selected_barangay,
        )
        return context
