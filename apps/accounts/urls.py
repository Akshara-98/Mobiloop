from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register_view, name="register"),
    path("admin/register/", views.admin_register_view, name="admin_register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.borrower_profile_view, name="borrower_profile"),
    path("admin/create-technician/", views.admin_create_technician_view, name="admin_create_technician"),
]
