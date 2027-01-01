from django.urls import path, register_converter
from django.views.generic import TemplateView

from . import accounts, options, reports, sites, views


class Identifier:
    regex = r"[1-9][0-9]{0,17}"
    to_python = staticmethod(int)
    to_url = staticmethod(str)


register_converter(Identifier, "pk")
urlpatterns = [
    path("", sites.home),
    *[path(mode + "/", accounts.identity, {"mode": mode}) for mode in ("register", "login", "recover")],
    path("logout/", accounts.sign_out),
    path("settings/", accounts.preferences),
    path("export/", views.export),
    path("health/", views.health),
    path("source/", views.source),
    path("privacy/", TemplateView.as_view(template_name="privacy.html")),
    path("sites/add/", sites.add),
    path("sites/<pk:pk>/", sites.detail),
    path("sites/<pk:pk>/export/", views.export),
    path("sites/<pk:pk>/preview/", views.preview),
    path("sites/<pk:pk>/monitoring/", options.dashboard),
    path("sites/<pk:pk>/screens/<slug:kind>/", options.image),
    path("sites/<pk:pk>/week/", reports.weekly),
    path("sites/<pk:pk>/snapshot/", reports.snapshot),
    path("status/<slug:key>/badge.svg", reports.badge),
    path("sites/<pk:pk>/<slug:action>/", sites.action),
    path("status/<slug:key>/", views.public),
    path("operator/", views.operator),
]
