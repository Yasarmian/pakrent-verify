from django.urls import path

from . import views

app_name = "documents"
urlpatterns = [
    path("stored/<uuid:pk>/", views.stored_link, name="stored_link"),
    path("generated/<uuid:pk>/", views.generated_link, name="generated_link"),
    path("download/<str:token>/", views.download, name="download"),
]
