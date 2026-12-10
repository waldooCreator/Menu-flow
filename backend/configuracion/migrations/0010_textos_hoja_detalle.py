from django.db import migrations

# SPEC-026, etapa 5 del plan: los textos de la hoja de detalle, que ahora tienen todos los
# platos y no solo las promociones. Van en «Identidad visual», como los demás textos de la
# página pública (pregunta 7), y en una migración propia (D29): la hoja no depende de la
# realidad aumentada y se puede publicar sola (pregunta 17).
#
# `get_or_create` y no `update_or_create`, como en 0008 y 0009: si el restaurante ya
# cambió un texto, correr la migración no lo pisa.

# clave, etiqueta, valor, ayuda
TEXTOS = [
    ("texto-cerrar", "Botón para cerrar una hoja", "Cerrar",
     "Nombre que oye el lector de pantalla en la ✕ de la hoja de un plato"),
    ("texto-agregar-al-pedido", "Botón para agregar al pedido", "Agregar al pedido",
     "En la hoja de un plato, y nombre del botón «+» para el lector de pantalla"),
    ("texto-en-el-pedido", "Cuántos van en el pedido", "en el pedido",
     "Sigue al número: «· 2 en el pedido»"),
    ("texto-reintentar", "Botón para volver a intentar una carga", "Reintentar",
     "Sale cuando algo no carga"),
    ("texto-plato-no-disponible", "Aviso de plato que ya no está", "Ese plato ya no está en el menú.",
     "Sale al abrir el enlace de un plato que se quitó del menú"),
]

# Después de los textos de la realidad aumentada (220 a 239, migración 0009).
ORDEN_INICIAL = 240


def crear(apps, schema_editor):
    Parametro = apps.get_model("configuracion", "Parametro")
    for orden, (clave, etiqueta, valor, ayuda) in enumerate(TEXTOS, ORDEN_INICIAL):
        Parametro.objects.get_or_create(
            clave=clave,
            defaults={"etiqueta": etiqueta, "grupo": "identidad", "tipo": "texto",
                      "valor": valor, "ayuda": ayuda, "orden": orden},
        )


class Migration(migrations.Migration):
    dependencies = [("configuracion", "0009_realidad_aumentada")]

    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
