from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.page("about"), name="about"),
    path("how-it-works/", views.page("how"), name="how"),
    path("features/", views.page("features"), name="features"),
    path("faq/", views.page("faq"), name="faq"),
    path("help/", views.page("help"), name="help"),
    path("privacy/", views.page("privacy"), name="privacy"),
    path("terms/", views.page("terms"), name="terms"),
    path("contact/", views.contact, name="contact"),
    path("health/", views.health, name="health"),
]
