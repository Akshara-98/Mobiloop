from django.urls import path

from . import views

app_name = "transfers"

urlpatterns = [
    path("", views.transfer_list_view, name="list"),
    path("loan/<int:loan_id>/pass-on/", views.initiate_transfer_view, name="initiate"),
    path("<int:pk>/", views.transfer_detail_view, name="detail"),
    path("<int:pk>/qr.png", views.transfer_qr_view, name="qr"),
    path("<int:pk>/confirm/", views.confirm_transfer_view, name="confirm"),
]
