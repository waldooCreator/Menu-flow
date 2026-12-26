"""
Zonas del salón desde el panel (SPEC-027, sección 1): «Primer piso»,
«Segundo piso», «Terraza»…

Las mesas se mueven de zona y se reordenan desde `MesaAdminViewSet`
(`PATCH` con `zona` y `orden`, o `reordenar` para un arrastre completo).
"""

from django.db import transaction
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from nucleo.permisos import TienePermiso

from .models import Zona


class ZonaSerializer(serializers.ModelSerializer):
    # Cuántas mesas tiene: el panel lo usa para explicar por qué una zona no
    # se puede borrar (solo desactivar) y para ofrecer el borrado si está vacía.
    total_mesas = serializers.IntegerField(source="mesas.count", read_only=True)

    class Meta:
        model = Zona
        fields = ["id", "nombre", "orden", "activa", "total_mesas"]


class ZonaViewSet(viewsets.ModelViewSet):
    """
    CRUD de zonas (permiso `admin.mesas`). Se listan también las inactivas:
    el administrador tiene que poder volver a activarlas.
    """

    queryset = Zona.objects.all().order_by("orden", "nombre")
    serializer_class = ZonaSerializer
    permission_classes = [TienePermiso("admin.mesas")]

    def perform_create(self, serializer):
        # Sin orden explícito, la zona nueva va al final: es lo que el
        # administrador espera al tocar «Agregar zona».
        if "orden" not in serializer.validated_data:
            ultimo = Zona.objects.order_by("-orden").values_list("orden", flat=True).first()
            serializer.save(orden=(ultimo or 0) + 1)
        else:
            serializer.save()

    def destroy(self, request, *args, **kwargs):
        """
        Solo se borra vacía. Con mesas se desactiva, igual que una mesa
        (SPEC-008: el pasado no se toca) — la base lo impide de todos modos
        con PROTECT, pero aquí se explica en vez de devolver un error crudo.
        """
        zona = self.get_object()
        if zona.mesas.exists():
            return Response(
                {"detalle": "Esta zona tiene mesas. Muévelas a otra zona o desactívala."},
                status=status.HTTP_409_CONFLICT,
            )
        zona.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"])
    def reordenar(self, request):
        """
        POST /api/zonas/reordenar/ `{"ids": [3, 1, 2]}` — el orden completo
        tras arrastrar. Se manda la lista entera y no "subir/bajar" para que
        dos cambios seguidos no se pisen a medias.
        """
        ids = request.data.get("ids")
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            return Response({"detalle": "Envía `ids`: la lista de zonas en orden."}, status=400)
        existentes = set(Zona.objects.filter(id__in=ids).values_list("id", flat=True))
        if len(existentes) != len(ids) or len(set(ids)) != len(ids):
            return Response({"detalle": "La lista tiene zonas repetidas o que no existen."}, status=400)
        with transaction.atomic():
            for i, zona_id in enumerate(ids):
                Zona.objects.filter(id=zona_id).update(orden=i)
        return Response(ZonaSerializer(self.get_queryset(), many=True).data)
