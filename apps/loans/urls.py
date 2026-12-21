from django.urls import path

from . import views

app_name = "loans"

urlpatterns = [
    path("my-loans/", views.my_loans_view, name="my_loans"),
    path("request/<int:device_id>/", views.request_loan_view, name="request_loan"),
    path("<int:loan_id>/return/", views.return_loan_view, name="return_loan"),
    path("<int:loan_id>/extend/", views.request_extension_view, name="request_extension"),
    path("waiting-list/", views.waiting_list_view, name="waiting_list"),
    path("waiting-list/<int:entry_id>/confirm/", views.confirm_waitlist_view, name="confirm_waitlist"),
]
