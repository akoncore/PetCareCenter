from apps.core.pagination import ApiPagination
from rest_framework.generics import get_object_or_404
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from rest_framework import viewsets, permissions
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.clinics.access import managed_clinic_ids
from .models import Pet
from .serializers import PetSerializer

class PetViewSet(viewsets.ModelViewSet):
    pagination_class = ApiPagination
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = PetSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Pet.objects.none()
        user = self.request.user
        qs = Pet.objects.select_related("owner", "clinic")
        if user.is_superuser:
            return qs
        return qs.filter(Q(owner=user) | Q(clinic_id__in=managed_clinic_ids(user))).distinct()

    def get_object(self):
        obj = get_object_or_404(Pet, pk=self.kwargs["pk"])
        if not self.get_queryset().filter(pk=obj.pk).exists():
            raise PermissionDenied("You cannot access this pet.")
        self.check_object_permissions(self.request, obj)
        return obj

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def perform_destroy(self, instance):
        if instance.owner_id != self.request.user.pk:
            raise PermissionDenied("Only the pet owner can delete a pet.")
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError("This pet has appointments and cannot be deleted.")
