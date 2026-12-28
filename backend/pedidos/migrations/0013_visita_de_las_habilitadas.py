from datetime import timedelta

from django.db import migrations
from django.utils import timezone


def abrir(apps, schema_editor):
    """
    Las mesas que estaban habilitadas al instalar SPEC-029 siguen estándolo:
    sin esto el salón las mostraría cerradas a mitad del servicio.
    """
    Mesa = apps.get_model("pedidos", "Mesa")
    Visita = apps.get_model("pedidos", "Visita")
    vence = timezone.now() + timedelta(hours=4)
    for mesa in Mesa.objects.filter(pedido_habilitado=True, visitas__isnull=True):
        Visita.objects.create(mesa=mesa, vence=vence)


class Migration(migrations.Migration):
    dependencies = [("pedidos", "0012_visita_y_carrito_de_la_mesa")]

    operations = [migrations.RunPython(abrir, migrations.RunPython.noop)]
