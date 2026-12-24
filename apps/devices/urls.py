from django.urls import path

from . import views

app_name = "devices"

urlpatterns = [
    path("", views.device_list_view, name="list"),
    path("donate/", views.donate_device_view, name="donate"),
    path("my-donations/", views.my_donations_view, name="my_donations"),
    path("inspections/", views.inspection_queue_view, name="inspection_queue"),
    path("<int:pk>/", views.device_detail_view, name="detail"),
    path("<int:pk>/photos/upload/", views.upload_device_photos_view, name="upload_photos"),
    path("<int:pk>/qr.png", views.device_qr_view, name="qr"),
    path("<int:pk>/inspect/", views.inspect_device_view, name="inspect"),
    path("<int:pk>/feedback/", views.submit_feedback_view, name="feedback"),
]
