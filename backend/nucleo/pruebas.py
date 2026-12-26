"""
Ayudas para las pruebas de todas las apps (SPEC-027).

Antes una prueba hacía administrador a alguien con `is_staff=True`; desde
SPEC-027 la puerta es el permiso del rol, así que el administrador de prueba
se mete al grupo «admin» como cualquier otro rol.
"""

from .roles import asegurar_rol_de_fabrica


def con_rol(usuario, nombre):
    """Pone al usuario en el rol (de fábrica o ya existente) y lo devuelve."""
    from django.contrib.auth.models import Group

    grupo = Group.objects.filter(name=nombre).first() or asegurar_rol_de_fabrica(nombre)
    usuario.groups.add(grupo)
    return usuario
