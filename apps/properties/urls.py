from django.urls import path

from . import views

app_name = "properties"
urlpatterns = [
    path("", views.property_list, name="list"),
    path("new/", views.property_create, name="create"),
    path("<uuid:pk>/", views.property_detail, name="detail"),
    path("<uuid:pk>/edit/", views.property_edit, name="edit"),
]
