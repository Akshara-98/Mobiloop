"""DRF serializers, permissions, throttles, and viewsets for MobiLoop REST API."""
from django.contrib.auth import login
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import permissions, serializers, status, throttling, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.ai_inspection.models import AIDamageReport
from apps.dashboard.views import get_admin_stats_payload
from apps.devices.models import Device, DeviceCategory, DevicePhoto
from apps.devices.services import save_device_photos
from apps.loans.models import ExtensionRequest, Loan, LoanRequest, WaitingList
from apps.notifications.models import Notification
from apps.transfers.models import TransferRequest
from apps.transfers.services import TransferError, confirm_direct_handover


# --- Permissions ---
class IsTechOrAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.user.role in ("TECHNICIAN", "ADMIN") or request.user.is_superuser)
        )


class IsAdminRole(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.user.role == "ADMIN" or request.user.is_superuser)
        )


# --- Serializers ---
class DevicePhotoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DevicePhoto
        fields = ["id", "device", "image", "stage", "uploaded_by", "created_at"]
        read_only_fields = ["uploaded_by", "created_at"]


class DeviceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    photos = DevicePhotoSerializer(many=True, read_only=True)

    class Meta:
        model = Device
        fields = [
            "id",
            "category",
            "category_name",
            "name",
            "description",
            "condition",
            "size",
            "weight_capacity_kg",
            "height_min_cm",
            "height_max_cm",
            "city",
            "photo",
            "qr_code",
            "status",
            "times_transferred",
            "needs_attention",
            "photos",
            "created_at",
        ]
        read_only_fields = ["status", "qr_code", "times_transferred", "needs_attention", "created_at"]


class AIDamageReportSerializer(serializers.ModelSerializer):
    device_id = serializers.IntegerField(source="device_photo.device_id", read_only=True)
    device_name = serializers.CharField(source="device_photo.device.name", read_only=True)
    stage = serializers.CharField(source="device_photo.stage", read_only=True)

    class Meta:
        model = AIDamageReport
        fields = [
            "id",
            "device_photo",
            "device_id",
            "device_name",
            "stage",
            "model_version",
            "predicted_label",
            "confidence",
            "is_uncertain",
            "probabilities",
            "status",
            "technician_decision",
            "technician_notes",
            "reviewed_by",
            "reviewed_at",
            "created_at",
        ]


class LoanSerializer(serializers.ModelSerializer):
    device_name = serializers.CharField(source="device.name", read_only=True)
    borrower_email = serializers.EmailField(source="borrower.email", read_only=True)

    class Meta:
        model = Loan
        fields = [
            "id",
            "device",
            "device_name",
            "borrower",
            "borrower_email",
            "start_date",
            "due_date",
            "status",
            "extension_count",
            "returned_at",
            "created_at",
        ]


class LoanRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoanRequest
        fields = ["id", "borrower", "category", "preferred_device", "notes", "status", "created_at"]
        read_only_fields = ["borrower", "status", "created_at"]


class WaitingListSerializer(serializers.ModelSerializer):
    class Meta:
        model = WaitingList
        fields = ["id", "borrower", "category", "specs", "position", "status", "assigned_device", "expires_at", "created_at"]
        read_only_fields = ["borrower", "position", "status", "assigned_device", "expires_at", "created_at"]


class TransferRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = TransferRequest
        fields = [
            "id",
            "loan",
            "from_user",
            "to_user",
            "method",
            "status",
            "expires_at",
            "condition_notes",
            "confirmed_at",
            "created_at",
        ]
        read_only_fields = ["status", "expires_at", "confirmed_at", "created_at"]


class ExtensionRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtensionRequest
        fields = ["id", "loan", "reason", "extra_days", "status", "review_note", "reviewed_by", "created_at"]
        read_only_fields = ["status", "review_note", "reviewed_by", "created_at"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "message", "type", "is_read", "created_at"]


# --- ViewSets ---
class DeviceViewSet(viewsets.ModelViewSet):
    queryset = Device.objects.select_related("category", "donor").prefetch_related("photos")
    serializer_class = DeviceSerializer
    filterset_fields = ["category", "size", "status", "city", "condition"]
    search_fields = ["name", "description", "city"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def perform_create(self, serializer):
        serializer.save(donor=self.request.user)

    @action(detail=True, methods=["get", "post"], url_path="photos")
    def photos(self, request, pk=None):
        device = self.get_object()
        if request.method == "GET":
            return Response(DevicePhotoSerializer(device.photos.all(), many=True).data)
        files = request.FILES.getlist("photos") or request.FILES.getlist("image")
        stage = request.data.get("stage", DevicePhoto.Stage.INSPECTION)
        if not files:
            return Response({"detail": "Upload at least one image."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            created = save_device_photos(device, files, uploaded_by=request.user, stage=stage)
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(DevicePhotoSerializer(created, many=True).data, status=status.HTTP_201_CREATED)


class AIDamageReportViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AIDamageReport.objects.select_related("device_photo__device", "reviewed_by")
    serializer_class = AIDamageReportSerializer
    permission_classes = [IsTechOrAdmin]
    filterset_fields = ["status", "predicted_label", "technician_decision", "is_uncertain"]

    @action(detail=True, methods=["post"], url_path="review")
    def review(self, request, pk=None):
        report = self.get_object()
        decision = (request.data.get("technician_decision") or "").upper()
        notes = (request.data.get("technician_notes") or "").strip()
        if decision not in (AIDamageReport.TechnicianDecision.CONFIRMED, AIDamageReport.TechnicianDecision.OVERRIDDEN):
            return Response({"detail": "technician_decision must be CONFIRMED or OVERRIDDEN."}, status=400)
        report.technician_decision = decision
        report.technician_notes = notes
        report.reviewed_by = request.user
        report.reviewed_at = timezone.now()
        report.save(update_fields=["technician_decision", "technician_notes", "reviewed_by", "reviewed_at"])
        return Response(AIDamageReportSerializer(report).data)


class LoanViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = LoanSerializer
    filterset_fields = ["status", "device"]

    def get_queryset(self):
        user = self.request.user
        if user.role in ("ADMIN", "TECHNICIAN") or user.is_superuser:
            return Loan.objects.select_related("device", "borrower")
        return Loan.objects.filter(borrower=user).select_related("device", "borrower")


class LoanRequestViewSet(viewsets.ModelViewSet):
    serializer_class = LoanRequestSerializer
    filterset_fields = ["status", "category"]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN" or user.is_superuser:
            return LoanRequest.objects.all()
        return LoanRequest.objects.filter(borrower=user)

    def perform_create(self, serializer):
        serializer.save(borrower=self.request.user)


class WaitingListViewSet(viewsets.ModelViewSet):
    serializer_class = WaitingListSerializer
    filterset_fields = ["status", "category"]

    def get_queryset(self):
        user = self.request.user
        if user.role in ("ADMIN", "TECHNICIAN") or user.is_superuser:
            return WaitingList.objects.all()
        return WaitingList.objects.filter(borrower=user)

    def perform_create(self, serializer):
        serializer.save(borrower=self.request.user)


class TransferRequestViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = TransferRequestSerializer
    filterset_fields = ["status", "method"]

    def get_queryset(self):
        from django.db.models import Q

        user = self.request.user
        if user.role == "ADMIN" or user.is_superuser:
            return TransferRequest.objects.all()
        return TransferRequest.objects.filter(Q(from_user=user) | Q(to_user=user))

    @action(detail=True, methods=["post"], url_path="confirm")
    def confirm(self, request, pk=None):
        transfer = self.get_object()
        code = request.data.get("code", "")
        notes = request.data.get("condition_notes", "")
        try:
            new_loan = confirm_direct_handover(transfer, request.user, code=code, condition_notes=notes)
        except TransferError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(LoanSerializer(new_loan).data)


class ExtensionRequestViewSet(viewsets.ModelViewSet):
    serializer_class = ExtensionRequestSerializer
    filterset_fields = ["status"]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN" or user.is_superuser:
            return ExtensionRequest.objects.all()
        return ExtensionRequest.objects.filter(loan__borrower=user)


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    filterset_fields = ["is_read", "type"]

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)


@api_view(["GET"])
@permission_classes([IsAdminRole])
def dashboard_stats_api(request):
    return Response(get_admin_stats_payload())
