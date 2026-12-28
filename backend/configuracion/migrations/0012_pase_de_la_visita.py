from django.db import migrations

# SPEC-029: cuánto dura el pase de una mesa si nadie cobra. `get_or_create`,
# como en 0011: volver a correrla no cambia lo que el restaurante haya escogido.

CLAVE = "pase-duracion-horas"
AYUDA = "Pasado este tiempo, o al cobrar, el cliente tiene que escanear de nuevo el QR de la mesa"


def crear(apps, schema_editor):
    Parametro = apps.get_model("configuracion", "Parametro")
    Parametro.objects.get_or_create(
        clave=CLAVE,
        defaults={"etiqueta": "Duración de la visita (horas)", "grupo": "operacion", "tipo": "texto",
                  "valor": "4", "ayuda": AYUDA, "orden": 251},
    )


class Migration(migrations.Migration):
    dependencies = [("configuracion", "0011_pedido_directo")]

    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
