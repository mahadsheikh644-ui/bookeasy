from django.urls import path
from django.views.generic import RedirectView

from booking import views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="book"), name="home"),
    path("book/", views.book, name="book"),
    path("a/<str:token>/", views.manage, name="manage"),
    path("a/<str:token>/cancel/", views.cancel, name="cancel"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("dashboard/appointments/<int:pk>/status/", views.set_status, name="set_status"),
    path("health/", views.health, name="health"),
]
