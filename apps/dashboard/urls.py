from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.landing_view, name="landing"),
    path("home/", views.role_home_view, name="home"),
    path("admin-dashboard/", views.admin_dashboard_view, name="admin_dashboard"),
    path("admin-dashboard/stats.json", views.admin_stats_json_view, name="admin_stats_json"),
    path("approvals/", views.approvals_queue_view, name="approvals"),
    path("approvals/borrower/<int:profile_id>/", views.review_borrower_view, name="review_borrower"),
    path("approvals/loan-request/<int:req_id>/", views.review_loan_request_view, name="review_loan_request"),
    path("approvals/extension/<int:ext_id>/", views.review_extension_view, name="review_extension"),
    path("approvals/category/<int:cat_id>/", views.update_category_config_view, name="update_category"),
]
