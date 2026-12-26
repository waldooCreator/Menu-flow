"""
Roles y permisos desde el panel (SPEC-027, sección 2).

GET  /api/roles/catalogo/ — los permisos que existen, con nombre y explicación.
CRUD /api/roles/          — los roles: los cuatro de fábrica y los que cree
                            el restaurante («Solo salón», «Barista»…).

Todo exige `admin.personal`. Dos reglas que protegen al restaurante de sí
mismo:
- Un rol de fábrica no se borra ni se renombra (el sistema los reconoce por
  su nombre), aunque sí se le pueden cambiar los permisos.
- Nunca queda el sistema sin nadie activo con `admin.personal`: si no,
  nadie podría volver a dar permisos sin entrar a la terminal del servidor.
"""

from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Count
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .catalogo import (
    CODIGOS, DESCRIPCIONES_DE_FABRICA, ETIQUETAS_DE_FABRICA, PERMISOS_DE_FABRICA, como_lista,
    ordenar,
)
from .models import Rol
from .permisos import TienePermiso, hay_alguien_con

PERMISO_PERSONAL = "admin.personal"
MENSAJE_ULTIMO_ADMIN = (
    "Nadie más podría administrar al personal: deja al menos una persona activa "
    "con el permiso «Personal, roles y permisos»."
)


class SinAdministrador(Exception):
    """El cambio dejaría al sistema sin nadie activo con `admin.personal`."""


def proteger_admin_personal():
    """
    Se llama DENTRO de la transacción, después de aplicar el cambio: si ya no
    queda nadie con `admin.personal`, la excepción deshace todo. Comprobar el
    resultado real es más seguro que intentar predecirlo caso por caso.
    """
    if not hay_alguien_con(PERMISO_PERSONAL):
        raise SinAdministrador(MENSAJE_ULTIMO_ADMIN)


def asegurar_rol_de_fabrica(nombre):
    """
    El grupo de fábrica con su `Rol`, creándolos si faltan (comandos de demo,
    bases vaciadas). Si ya existen no los toca: los permisos que el
    restaurante haya editado mandan.
    """
    grupo, _ = Group.objects.get_or_create(name=nombre)
    Rol.objects.get_or_create(grupo=grupo, defaults={
        "permisos": list(PERMISOS_DE_FABRICA[nombre]),
        "descripcion": DESCRIPCIONES_DE_FABRICA[nombre],
        "es_sistema": True,
    })
    return grupo


def etiqueta_de(grupo):
    """Nombre para mostrar: «Mesero» para el de fábrica, el propio si no."""
    return ETIQUETAS_DE_FABRICA.get(grupo.name, grupo.name)


def grupo_por_id_o_nombre(valor):
    """
    Resuelve el rol que manda el panel: id del `Rol` (número) o nombre del
    grupo. Los de fábrica se crean si faltan, para que «mesero» funcione
    siempre aunque la base se haya creado sin sus datos.
    """
    valor = str(valor or "").strip()
    if not valor:
        return None
    if valor.isdigit():
        rol = Rol.objects.select_related("grupo").filter(pk=int(valor)).first()
        return rol.grupo if rol else None
    grupo = Group.objects.filter(name__iexact=valor).first()
    if grupo is None and valor.lower() in PERMISOS_DE_FABRICA:
        grupo = asegurar_rol_de_fabrica(valor.lower())
    return grupo


class RolSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(max_length=150)
    etiqueta = serializers.SerializerMethodField()
    usuarios = serializers.SerializerMethodField()
    permisos = serializers.ListField(child=serializers.CharField(), required=False)

    class Meta:
        model = Rol
        fields = ["id", "nombre", "etiqueta", "descripcion", "permisos", "es_sistema", "usuarios"]
        read_only_fields = ["es_sistema"]

    def get_etiqueta(self, rol):
        return etiqueta_de(rol.grupo)

    def get_usuarios(self, rol):
        # Anotado en el queryset para no hacer una consulta por rol; el
        # respaldo cubre la respuesta de crear/editar.
        cantidad = getattr(rol, "cantidad_usuarios", None)
        return cantidad if cantidad is not None else rol.grupo.user_set.count()

    def validate_nombre(self, valor):
        valor = valor.strip()
        if not valor:
            raise serializers.ValidationError("Escribe un nombre para el rol.")
        otros = Group.objects.filter(name__iexact=valor)
        if self.instance is not None:
            if self.instance.es_sistema and valor != self.instance.grupo.name:
                raise serializers.ValidationError(
                    "Los roles de fábrica no se renombran: el sistema los reconoce por su nombre.")
            otros = otros.exclude(pk=self.instance.grupo_id)
        if otros.exists():
            raise serializers.ValidationError(f"Ya existe un rol llamado «{valor}».")
        return valor

    def validate_permisos(self, valor):
        desconocidos = [c for c in valor if c not in CODIGOS]
        if desconocidos:
            raise serializers.ValidationError(
                f"No existen estos permisos: {', '.join(desconocidos)}.")
        return ordenar(valor)

    def create(self, datos):
        grupo = Group.objects.create(name=datos.pop("nombre"))
        return Rol.objects.create(grupo=grupo, es_sistema=False, **datos)

    def update(self, rol, datos):
        nombre = datos.pop("nombre", None)
        if nombre and nombre != rol.grupo.name:
            rol.grupo.name = nombre
            rol.grupo.save(update_fields=["name"])
        return super().update(rol, datos)


class RolViewSet(viewsets.ModelViewSet):
    serializer_class = RolSerializer
    permission_classes = [TienePermiso(PERMISO_PERSONAL)]
    # Son pocos y la pantalla los muestra todos juntos: sin paginar.
    pagination_class = None

    def get_queryset(self):
        return (
            Rol.objects.select_related("grupo")
            .annotate(cantidad_usuarios=Count("grupo__user", distinct=True))
            .order_by("-es_sistema", "grupo__name")
        )

    @action(detail=False, methods=["get"])
    def catalogo(self, request):
        return Response(como_lista())

    def perform_update(self, serializer):
        with transaction.atomic():
            serializer.save()
            proteger_admin_personal()

    def update(self, request, *args, **kwargs):
        try:
            return super().update(request, *args, **kwargs)
        except SinAdministrador as error:
            return Response({"detalle": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    def destroy(self, request, *args, **kwargs):
        rol = self.get_object()
        if rol.es_sistema:
            return Response(
                {"detalle": f"«{etiqueta_de(rol.grupo)}» es un rol de fábrica: no se borra, "
                            "pero puedes cambiarle los permisos."},
                status=status.HTTP_400_BAD_REQUEST)
        cantidad = rol.grupo.user_set.count()
        if cantidad:
            return Response(
                {"detalle": f"«{rol.grupo.name}» tiene {cantidad} usuario(s). Cámbiales el rol "
                            "antes de borrarlo."},
                status=status.HTTP_400_BAD_REQUEST)
        # Sin usuarios no puede dejar a nadie sin admin.personal, pero se
        # comprueba igual: la regla vive en un solo sitio.
        try:
            with transaction.atomic():
                rol.grupo.delete()  # el Rol cae en cascada
                proteger_admin_personal()
        except SinAdministrador as error:
            return Response({"detalle": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)
