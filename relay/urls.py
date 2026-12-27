from django.urls import path, re_path

from agent import api

urlpatterns = [
    path("", api.page),
    re_path(r"^assets/(?P<asset>[a-zA-Z0-9._-]+)$", api.page),
    path("healthz", api.health),
    path("api/chat/<int:pk>", api.api, {"action": "chat"}),
    path("api/<slug:action>", api.api),
]
