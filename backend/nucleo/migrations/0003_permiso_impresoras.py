"""
El permiso `admin.impresoras` (SPEC-028) para el rol administrador.

Solo él: configurar impresoras es administración, y a otro rol se le da desde
«Roles y permisos». El código va escrito aquí, sin importar el catálogo, por
la misma razón que en 0002: una migración hace siempre lo mismo.
"""

from django.db import migrations

CODIGO = "admin.impresoras"


def dar_permiso(apps, schema_editor):
    Rol = apps.get_model("nucleo", "Rol")
    for rol in Rol.objects.filter(grupo__name="admin"):
        if CODIGO not in (rol.permisos or []):
            rol.permisos = [*(rol.permisos or []), CODIGO]
            rol.save(update_fields=["permisos"])


def quitar_permiso(apps, schema_editor):
    Rol = apps.get_model("nucleo", "Rol")
    for rol in Rol.objects.all():
        if CODIGO in (rol.permisos or []):
            rol.permisos = [c for c in rol.permisos if c != CODIGO]
            rol.save(update_fields=["permisos"])


class Migration(migrations.Migration):

    dependencies = [("nucleo", "0002_roles_de_fabrica")]

    operations = [migrations.RunPython(dar_permiso, quitar_permiso)]
