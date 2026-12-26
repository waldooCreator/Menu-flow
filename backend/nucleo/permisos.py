"""
Permisos por código (SPEC-027).

Antes había una clase por rol (`EsMesero`, `EsCocina`, `PuedeCobrar`,
`IsAdminUser`…) y la puerta del panel era `is_staff`. Ahora cada vista pide
uno o varios códigos del catálogo (`nucleo.catalogo`) y lo que tiene cada
quien lo dice el `Rol` de su grupo, editable desde el panel. El superusuario
pasa por todo.

Se comprueba AQUÍ, en el servidor: esconder un botón no es un permiso.
"""

from django.contrib.auth.models import Group, User
from django.db.models.signals import m2m_changed, post_delete, post_save
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .catalogo import CODIGOS, PERMISOS_DE_FABRICA, ordenar
from .models import Rol

# --- Caché por petición ----------------------------------------------------
# Una petición pregunta varias veces por permisos del mismo usuario (la vista,
# el perfil, `puede_cobrar` dentro de una operación…). El resultado se guarda
# en el propio objeto `User`, que en producción se crea de nuevo en cada
# petición. Pero en pruebas (`force_authenticate`) el mismo objeto pasa por
# muchas peticiones: por eso la caché lleva una «generación» que sube cada vez
# que cambia un rol o los grupos de alguien, y una generación vieja no vale.
_generacion = [0]


def _invalidar(*args, **kwargs):
    _generacion[0] += 1


post_save.connect(_invalidar, sender=Rol, dispatch_uid="permisos_rol_guardado")
post_delete.connect(_invalidar, sender=Rol, dispatch_uid="permisos_rol_borrado")
post_save.connect(_invalidar, sender=Group, dispatch_uid="permisos_grupo_guardado")
post_delete.connect(_invalidar, sender=Group, dispatch_uid="permisos_grupo_borrado")
m2m_changed.connect(_invalidar, sender=User.groups.through, dispatch_uid="permisos_grupos_usuario")


def _permisos_de_grupo(grupo):
    """
    Los del `Rol` del grupo. Un grupo de fábrica sin fila `Rol` (base recién
    creada sin migrar sus datos, o vaciada por una prueba) usa los de fábrica:
    si no, un restaurante así quedaría con todo el personal bloqueado.
    """
    try:
        return grupo.rol.permisos or []
    except Rol.DoesNotExist:
        return PERMISOS_DE_FABRICA.get(grupo.name, ())


def permisos_de(user):
    """Lista ordenada de los códigos que tiene el usuario."""
    if not (user and user.is_authenticated and user.is_active):
        return []
    if user.is_superuser:
        return list(CODIGOS)
    cache = getattr(user, "_permisos_spec027", None)
    if cache and cache[0] == _generacion[0]:
        return cache[1]
    codigos = set()
    for grupo in user.groups.select_related("rol"):
        codigos.update(_permisos_de_grupo(grupo))
    resultado = ordenar(codigos)
    user._permisos_spec027 = (_generacion[0], resultado)
    return resultado


def tiene_permiso(user, *codigos):
    """¿Tiene el usuario AL MENOS UNO de los códigos?"""
    if not (user and user.is_authenticated):
        return False
    if user.is_superuser:
        return True
    propios = permisos_de(user)
    return any(c in propios for c in codigos)


def TienePermiso(*codigos):
    """
    `permission_classes = [TienePermiso("servicio.salon")]`. Con varios
    códigos basta uno: una pantalla de caja la usa quien cobra o quien lleva
    el libro, sin tener que crear un código por cada combinación.
    """

    class _TienePermiso(BasePermission):
        def has_permission(self, request, view):
            return tiene_permiso(request.user, *codigos)

    _TienePermiso.__name__ = "TienePermiso_" + "_".join(c.replace(".", "_") for c in codigos)
    return _TienePermiso


def LecturaYEscritura(lectura, escritura):
    """
    Para los recursos que se leen con un permiso y se modifican con otro
    (la carta: la lee cualquiera, la edita quien tenga `admin.menu`).
    `lectura=None` significa lectura pública, sin sesión.
    """

    class _LecturaYEscritura(BasePermission):
        def has_permission(self, request, view):
            if request.method in SAFE_METHODS:
                return lectura is None or tiene_permiso(request.user, *lectura)
            return tiene_permiso(request.user, *escritura)

    _LecturaYEscritura.__name__ = "LecturaYEscritura_" + "_".join(
        c.replace(".", "_") for c in (*(lectura or ("publica",)), *escritura))
    return _LecturaYEscritura


# --- Consultas sobre quién tiene un permiso ---------------------------------

def grupos_con(*codigos):
    """Ids de los grupos cuyo rol incluye alguno de los códigos."""
    return [
        g.id for g in Group.objects.select_related("rol")
        if any(c in _permisos_de_grupo(g) for c in codigos)
    ]


def usuarios_con(*codigos):
    """
    Usuarios activos que tienen alguno de los códigos por su rol. No incluye
    a los superusuarios que no están en ningún grupo con ese permiso: esta
    consulta es para listas de personal («a quién se le abre un turno»).
    """
    return User.objects.filter(is_active=True, groups__id__in=grupos_con(*codigos)).distinct()


def hay_alguien_con(codigo):
    """
    ¿Queda al menos una persona activa con este permiso (superusuario
    incluido)? Es lo que evita que el panel deje al restaurante sin nadie que
    pueda administrar al personal.
    """
    return (
        User.objects.filter(is_active=True, is_superuser=True).exists()
        or usuarios_con(codigo).exists()
    )
