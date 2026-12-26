from django.conf import settings
from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from nucleo.permisos import TienePermiso, tiene_permiso

from .helpers import obtener_configuracion
from .models import Parametro
from .serializers import ConfiguracionPublicaSerializer, ParametroSerializer


class ParametroViewSet(viewsets.ModelViewSet):
    """
    CRUD completo de configuración — lo consume el panel Vue de
    administración. Requiere autenticación siempre: es donde se cambian
    colores, textos e imágenes de todo el sitio.
    """

    queryset = Parametro.objects.all()
    serializer_class = ParametroSerializer
    # Solo administración: ni el mesero ni cocina gestionan configuración
    # (decisión del autor, 2026-08-25). Desde SPEC-027 se reparte por grupo:
    # propina e impuesto son `admin.cobro`; lo demás (datos del negocio,
    # apariencia, textos, operación) es `admin.sitio`.
    permission_classes = [TienePermiso("admin.sitio", "admin.cobro")]
    filterset_fields = ["grupo", "tipo"]

    def get_queryset(self):
        # Filtrar el queryset (y no solo la escritura) hace que un parámetro
        # ajeno responda 404 también al editarlo: no hay forma de tocarlo.
        qs = super().get_queryset()
        usuario = self.request.user
        if not tiene_permiso(usuario, "admin.sitio"):
            qs = qs.filter(grupo=Parametro.GRUPO_COBRO)
        if not tiene_permiso(usuario, "admin.cobro"):
            qs = qs.exclude(grupo=Parametro.GRUPO_COBRO)
        return qs

    def _exigir_permiso_del_grupo(self, serializer):
        # Lo mismo al crear o al mover un parámetro de grupo: el grupo de
        # destino también tiene que ser de los que esta persona administra.
        grupo = serializer.validated_data.get("grupo") or getattr(serializer.instance, "grupo", None)
        codigo = "admin.cobro" if grupo == Parametro.GRUPO_COBRO else "admin.sitio"
        if not tiene_permiso(self.request.user, codigo):
            raise PermissionDenied("Su rol no administra este grupo de parámetros.")

    def perform_create(self, serializer):
        self._exigir_permiso_del_grupo(serializer)
        serializer.save()

    def perform_update(self, serializer):
        self._exigir_permiso_del_grupo(serializer)
        serializer.save()


class ConfiguracionPublicaView(APIView):
    """
    GET /api/configuracion/publica/ — {clave: valor}, sin autenticación.
    Es lo que consume la página del cliente en Vue para pintar la paleta,
    los textos y las imágenes del restaurante antes del primer render.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        datos = dict(obtener_configuracion())

        # Las rutas de imagen se guardan relativas (SPEC-009: eso es lo que
        # hace portable la instalación). Pero el frontend corre en OTRO
        # origen —Vue en :5173, Django en :8000— así que una ruta relativa
        # la resolvería contra Vue y la imagen no cargaría. Se absolutizan
        # aquí, en la frontera de la API, no en la base.
        for clave, valor in datos.items():
            if isinstance(valor, str) and valor.startswith(settings.MEDIA_URL):
                datos[clave] = request.build_absolute_uri(valor)

        return Response(ConfiguracionPublicaSerializer(datos).data)
