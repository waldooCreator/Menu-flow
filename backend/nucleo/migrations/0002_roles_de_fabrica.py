"""
Los cuatro roles de fábrica con los permisos que equivalen a lo de antes
(SPEC-027): ningún rol pierde ni gana acceso real al migrar.

Las listas se copian aquí a propósito, sin importar `nucleo.catalogo`: una
migración debe hacer siempre lo mismo aunque el catálogo cambie después.

Tres cosas que antes decidía otro mecanismo pasan a ser permisos del rol:
- «meseros-pueden-cobrar» (configuracion.Parametro) → `caja.cobrar` del
  mesero. Se lee aquí y se retira el parámetro en el mismo paso, para que
  nunca existan las dos fuentes de verdad a la vez.
- `is_staff` era la puerta del panel: quien lo tenga (sin ser superusuario)
  entra al grupo «admin» para no perder nada.
"""

from django.db import migrations

SERVICIO = ["servicio.pedidos", "servicio.salon", "servicio.salon.cambiar", "servicio.llamados"]
CAJA = ["caja.turnos", "caja.cobrar", "caja.libro", "caja.clientes"]
TODOS = SERVICIO + CAJA + [
    "cocina.tablero",
    "admin.sitio", "admin.menu", "admin.mesas", "admin.estaciones",
    "admin.personal", "admin.cobro", "admin.turnos",
]

CLAVE = "meseros-pueden-cobrar"
AYUDA = "Sí: cobran caja, administrador y meseros. No: solo caja y administrador"


def _meseros_cobran(Parametro):
    """
    Misma lectura que hacía `ventas.operaciones.puede_cobrar`: sin el
    parámetro, o con cualquier cosa que no sea un «no», el mesero cobraba.
    """
    param = Parametro.objects.filter(clave=CLAVE).first()
    if param is None:
        return True
    return str(param.valor).strip().lower() not in ("no", "false", "0", "")


def crear_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("auth", "User")
    Rol = apps.get_model("nucleo", "Rol")
    Parametro = apps.get_model("configuracion", "Parametro")

    # Con el parámetro en «no» el mesero tampoco veía turnos, libro ni
    # clientes (esas vistas pedían poder cobrar): solo le queda servicio.*.
    mesero = SERVICIO + CAJA if _meseros_cobran(Parametro) else list(SERVICIO)

    fabrica = {
        "admin": (TODOS, "Todo el sistema: configuración, personal, caja y servicio."),
        "cajero": (SERVICIO + CAJA, "Caja completa y todo lo del mesero."),
        "mesero": (mesero, "Toma pedidos y atiende el salón."),
        "cocina": (["cocina.tablero"], "Solo el tablero de su estación."),
    }
    for nombre, (permisos, descripcion) in fabrica.items():
        grupo, _ = Group.objects.get_or_create(name=nombre)
        Rol.objects.update_or_create(
            grupo=grupo,
            defaults={"permisos": permisos, "descripcion": descripcion, "es_sistema": True},
        )

    admin = Group.objects.get(name="admin")
    for usuario in User.objects.filter(is_staff=True, is_superuser=False):
        usuario.groups.add(admin)

    Parametro.objects.filter(clave=CLAVE).delete()


def deshacer(apps, schema_editor):
    """Vuelve a poner el parámetro con lo que diga hoy el rol mesero."""
    Rol = apps.get_model("nucleo", "Rol")
    Parametro = apps.get_model("configuracion", "Parametro")
    rol = Rol.objects.filter(grupo__name="mesero").first()
    cobra = rol is None or "caja.cobrar" in (rol.permisos or [])
    Parametro.objects.update_or_create(
        clave=CLAVE,
        defaults={
            "etiqueta": "Los meseros también pueden cobrar",
            "grupo": "cobro", "tipo": "booleano",
            "valor": "si" if cobra else "no", "ayuda": AYUDA, "orden": 20,
        },
    )
    Rol.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("nucleo", "0001_roles"),
        ("configuracion", "0010_textos_hoja_detalle"),
    ]

    operations = [migrations.RunPython(crear_roles, deshacer)]
