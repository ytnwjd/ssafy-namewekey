from django.urls import path

from . import views

urlpatterns = [
    path("bluesky/rising/", views.bluesky_rising),
    path("bluesky/mentions/", views.bluesky_mentions),
]
