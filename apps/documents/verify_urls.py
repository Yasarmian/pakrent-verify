from django.urls import path

from . import views

app_name = "verify"
urlpatterns = [
    path("", views.verify_index, name="index"),
    path("agreement/<str:token>/", views.verify_agreement, name="agreement"),
    path("hash/", views.verify_hash, name="hash"),
]
