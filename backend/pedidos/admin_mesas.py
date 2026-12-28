"""
Administración de mesas desde el panel Vue (SPEC-001, pendiente desde el
inicio: "el administrador puede crear, desactivar y regenerar el QR de una
mesa" — hasta hoy solo existía el comando de siembra).

El QR de la mesa NO se guarda: es simplemente la URL `/m/<codigo>` dibujada
como código, y eso lo hace el navegador del panel con la misma librería que
ya dibuja el QR del pedido. Regenerar el código invalida el QR impreso
anterior — esa es justamente su utilidad (se filtró una foto del QR, se
imprime uno nuevo).
"""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from nucleo.permisos import TienePermiso

from .models import Mesa, Pedido, Zona


class MesaAdminSerializer(serializers.ModelSerializer):
    # Cuántos pedidos históricos la referencian: el panel lo usa para
    # explicar por qué una mesa se desactiva y no se borra (SPEC-008: el
    # pasado no se toca).
    pedidos_historicos = serializers.IntegerField(source="pedidos.count", read_only=True)
    # Zona y puesto dentro de ella (SPEC-027). Mover una mesa de zona es un
    # PATCH con `zona` (y `orden` si se quiere un puesto exacto).
    zona = serializers.PrimaryKeyRelatedField(queryset=Zona.objects.all(), required=False)
    zona_nombre = serializers.CharField(source="zona.nombre", read_only=True)
    orden = serializers.IntegerField(required=False)

    class Meta:
        model = Mesa
        fields = [
            "id", "nombre", "codigo", "activa", "estado", "pedidos_historicos",
            "zona", "zona_nombre", "orden",
        ]
        # El código lo genera el modelo; cambiarlo tiene endpoint propio
        # (regenerar) para que nunca sea un texto elegido a mano y adivinable.
        read_only_fields = ["codigo", "estado"]


class MesaAdminViewSet(viewsets.ModelViewSet):
    """
    CRUD de mesas, solo administrador. Sin DELETE: una mesa con pedidos
    está protegida por la base (PROTECT) y una sin pedidos tampoco se borra
    por uniformidad — se desactiva, igual que la mesa virtual de domicilio.
    """

    # En el orden del salón: zona por zona y, dentro, el puesto de cada mesa.
    queryset = Mesa.objects.select_related("zona").order_by("zona__orden", "zona__nombre", "orden", "nombre")
    serializer_class = MesaAdminSerializer
    permission_classes = [TienePermiso("admin.mesas")]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        self._al_final_de_su_zona(serializer)

    def perform_update(self, serializer):
        # Cambiar de zona sin decir el puesto la deja al final de la nueva,
        # en vez de conservar un número que allá ya tiene otra mesa.
        zona_nueva = serializer.validated_data.get("zona")
        if zona_nueva is not None and zona_nueva != serializer.instance.zona:
            self._al_final_de_su_zona(serializer)
        else:
            serializer.save()

    def _al_final_de_su_zona(self, serializer):
        if "orden" in serializer.validated_data:
            serializer.save()
            return
        mesa = serializer.save()
        ultimo = (
            Mesa.objects.filter(zona=mesa.zona).exclude(pk=mesa.pk)
            .aggregate(m=Max("orden"))["m"]
        )
        mesa.orden = 0 if ultimo is None else ultimo + 1
        mesa.save(update_fields=["orden"])

    @action(detail=False, methods=["post"])
    def reordenar(self, request):
        """
        POST /api/mesas-admin/reordenar/ `{"zona": 2, "ids": [7, 3, 5]}` —
        las mesas de esa zona en su orden nuevo, tras arrastrar. Una mesa que
        venga de otra zona queda movida a esta en el mismo paso, que es lo
        que pasa al soltarla en otra columna.
        """
        zona = Zona.objects.filter(pk=request.data.get("zona")).first()
        ids = request.data.get("ids")
        if zona is None:
            return Response({"detalle": "Esa zona no existe."}, status=400)
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) \
                or len(set(ids)) != len(ids):
            return Response({"detalle": "Envía `ids`: las mesas de la zona en orden."}, status=400)
        if Mesa.objects.filter(id__in=ids).count() != len(ids):
            return Response({"detalle": "La lista tiene mesas que no existen."}, status=400)
        with transaction.atomic():
            for i, mesa_id in enumerate(ids):
                Mesa.objects.filter(id=mesa_id).update(zona=zona, orden=i)
        mesas = self.get_queryset().filter(zona=zona)
        return Response(MesaAdminSerializer(mesas, many=True).data)

    @action(detail=True, methods=["post"], url_path="regenerar-codigo")
    def regenerar_codigo(self, request, pk=None):
        """
        El QR impreso anterior deja de valer; se imprime el nuevo. También los
        pases que dio (SPEC-029): si se regenera porque el QR se filtró, quien ya
        había entrado con él no puede seguir adentro.
        """
        with transaction.atomic():
            mesa = Mesa.objects.select_for_update().get(pk=self.get_object().pk)
            mesa.codigo = get_random_string(8).lower()
            mesa.pedido_habilitado = False
            mesa.save(update_fields=["codigo", "pedido_habilitado"])
            mesa.visitas.filter(cerrada_en__isnull=True).update(cerrada_en=timezone.now())
        return Response(MesaAdminSerializer(mesa).data)
