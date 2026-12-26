# Segunda mitad de las zonas (SPEC-027): con todas las mesas ya en una zona,
# la zona pasa a ser obligatoria.

import django.db.models.deletion
import pedidos.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0009_zonas_llamados_push'),
    ]

    operations = [
        migrations.AlterField(
            model_name='mesa',
            name='zona',
            field=models.ForeignKey(default=pedidos.models.zona_por_defecto, on_delete=django.db.models.deletion.PROTECT, related_name='mesas', to='pedidos.zona'),
        ),
    ]
