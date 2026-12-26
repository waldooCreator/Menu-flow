from django.db import migrations

# SPEC-028, sección C: el interruptor de «Enviar a cocina» desde la mesa.
# Nace apagado: con él apagado todo sigue como hasta hoy (el cliente genera un
# QR y el mesero lo lee), y cada restaurante decide cuándo cambiar.
#
# `get_or_create` y no `update_or_create`, como en 0008 a 0010: volver a correr
# la migración no apaga el modo a quien ya lo encendió.

CLAVE = "pedido-directo-en-mesa"
ETIQUETA = "Pedir directo desde la mesa"
AYUDA = ("Sí: el mesero habilita la mesa y el cliente envía su pedido a cocina desde su celular. "
         "No: el cliente genera un QR y el mesero lo lee")


def crear(apps, schema_editor):
    Parametro = apps.get_model("configuracion", "Parametro")
    Parametro.objects.get_or_create(
        clave=CLAVE,
        defaults={"etiqueta": ETIQUETA, "grupo": "operacion", "tipo": "booleano",
                  "valor": "no", "ayuda": AYUDA, "orden": 250},
    )


class Migration(migrations.Migration):
    dependencies = [("configuracion", "0010_textos_hoja_detalle")]

    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
