from django.urls import path

from . import views

app_name = "ai_inspection"

urlpatterns = [
    path("reports/<int:pk>/review/", views.review_ai_report_view, name="review_report"),
    path("needs-attention/", views.needs_attention_view, name="needs_attention"),
    path("stats/", views.admin_ai_stats_view, name="admin_stats"),
    path("stats/export.csv", views.export_ai_feedback_view, name="export_csv"),
    path("stats/json/", views.admin_ai_stats_json_view, name="admin_stats_json"),
    path("stats/retry/", views.retry_failed_reports_view, name="retry_failed"),
]
