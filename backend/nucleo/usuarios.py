"""
Gestión de usuarios desde el panel Vue (SPEC-007: "Gestion de usuarios").
Hasta hoy solo existía `crear_usuarios_demo` — un restaurante real no puede
contratar un mesero nuevo por la terminal del servidor.

Deliberadamente básico: usuario, clave, rol y activo. Sin correo, sin
recuperación de clave — la clave la restablece el administrador en persona,
que es como funciona un restaurante.

Desde SPEC-027 el rol puede ser cualquiera de `/api/roles/` (por id o por
nombre), no solo los de fábrica, y la puerta es el permiso `admin.personal`.
"""

from django.contrib.auth.models import User
from django.db import transaction
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .catalogo import ORDEN_ROLES
from .permisos import TienePermiso
from .roles import (
    PERMISO_PERSONAL, SinAdministrador, etiqueta_de, grupo_por_id_o_nombre,
    proteger_admin_personal,
)


def _grupo_principal(user):
    """Un usuario tiene un rol; si quedó con varios, el de más rango."""
    grupos = sorted(user.groups.all(), key=lambda g: (ORDEN_ROLES.get(g.name, 99), g.name))
    return grupos[0] if grupos else None


def _rol_de(user):
    if user.is_superuser:
        return "admin"
    grupo = _grupo_principal(user)
    return grupo.name if grupo else "sin-rol"


class UsuarioSerializer(serializers.ModelSerializer):
    # Id del rol o nombre del grupo («mesero», «Solo salón»…).
    rol = serializers.CharField(write_only=True)
    rol_actual = serializers.SerializerMethodField()
    rol_id = serializers.SerializerMethodField()
    rol_nombre = serializers.SerializerMethodField()
    # Cómo se llama la persona («Ana Pérez»): es lo que ven el salón, los
    # papeles y los turnos. Opcional; sin él se muestra el usuario.
    nombre = serializers.CharField(required=False, allow_blank=True, max_length=150)
    # Solo al crear. Nunca viaja de vuelta.
    password = serializers.CharField(write_only=True, min_length=6, max_length=128)

    class Meta:
        model = User
        fields = ["id", "username", "nombre", "password", "rol", "rol_actual", "rol_id", "rol_nombre", "is_active"]

    def to_representation(self, obj):
        return {**super().to_representation(obj), "nombre": obj.get_full_name().strip()}

    def get_rol_actual(self, obj):
        return _rol_de(obj)

    def get_rol_id(self, obj):
        grupo = _grupo_principal(obj)
        rol = getattr(grupo, "rol", None) if grupo else None
        return rol.id if rol else None

    def get_rol_nombre(self, obj):
        grupo = _grupo_principal(obj)
        return etiqueta_de(grupo) if grupo else "Sin rol"

    def validate_username(self, valor):
        return valor.strip().lower()

    def validate_rol(self, valor):
        grupo = grupo_por_id_o_nombre(valor)
        if grupo is None:
            raise serializers.ValidationError(f"No existe el rol «{valor}».")
        return grupo

    def create(self, datos):
        grupo = datos.pop("rol")
        password = datos.pop("password")
        usuario = User.objects.create_user(
            username=datos["username"], password=password,
            is_active=datos.get("is_active", True),
            first_name=datos.get("nombre", ""),
        )
        usuario.groups.add(grupo)
        return usuario

    def update(self, usuario, datos):
        # Al editar cambian nombre, rol y activo; la clave tiene acción propia.
        datos.pop("password", None)
        if "nombre" in datos:
            # Va entero en un campo: partirlo en nombre y apellido es adivinar.
            usuario.first_name, usuario.last_name = datos.pop("nombre"), ""
        grupo = datos.pop("rol", None)
        if grupo is not None:
            usuario.groups.set([grupo])
        return super().update(usuario, datos)


class UsuarioViewSet(viewsets.ModelViewSet):
    """
    Solo quien tenga `admin.personal`. Sin DELETE: un usuario con ventas a su
    nombre no puede desaparecer (toda venta tiene responsable, regla del
    proyecto) — se desactiva y no puede entrar más, pero su historial queda.
    """

    serializer_class = UsuarioSerializer
    permission_classes = [TienePermiso(PERMISO_PERSONAL)]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        # Los superusuarios no se administran desde aquí: el panel gestiona
        # al personal, no a quien gestiona el panel.
        return (
            User.objects.filter(is_superuser=False)
            .prefetch_related("groups__rol").order_by("username")
        )

    def perform_update(self, serializer):
        # Cambiar el rol o desactivar puede dejar al restaurante sin nadie
        # que administre al personal: se aplica, se comprueba y, si es así,
        # se deshace entero.
        with transaction.atomic():
            serializer.save()
            proteger_admin_personal()

    def update(self, request, *args, **kwargs):
        try:
            return super().update(request, *args, **kwargs)
        except SinAdministrador as error:
            return Response({"detalle": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"], url_path="clave")
    def clave(self, request, pk=None):
        """Restablecer la clave — la fija el administrador en persona."""
        nueva = request.data.get("password", "")
        if len(nueva) < 6:
            return Response({"detalle": "La clave debe tener al menos 6 caracteres."}, status=400)
        usuario = self.get_object()
        usuario.set_password(nueva)
        usuario.save(update_fields=["password"])
        return Response({"detalle": f"Clave de {usuario.username} actualizada."})
