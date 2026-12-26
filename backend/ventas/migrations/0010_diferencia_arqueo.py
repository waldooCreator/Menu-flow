from datetime import timedelta

from django.db import migrations, models


def rescatar_diferencias(apps, schema_editor):
    """
    Los turnos que ya cerraron el cajón: la diferencia quedó como movimiento
    de arqueo, a nombre de quien cerró, un instante antes del cierre. Si no
    hay movimiento, es que cuadró.
    """
    Turno = apps.get_model("ventas", "Turno")
    MovimientoCaja = apps.get_model("ventas", "MovimientoCaja")
    turnos = Turno.objects.filter(
        estado="cerrado", base_dejada__isnull=False, cerrado_en__isnull=False,
        diferencia_arqueo__isnull=True)
    for turno in turnos:
        arqueo = MovimientoCaja.objects.filter(
            concepto="diferencia_arqueo", autor_id=turno.cerrado_por_id,
            descripcion__startswith="Diferencia de arqueo",
            creado__range=(turno.cerrado_en - timedelta(seconds=30), turno.cerrado_en),
        ).order_by("-creado").first()
        if arqueo is None:
            turno.diferencia_arqueo = 0
        else:
            turno.diferencia_arqueo = arqueo.monto if arqueo.tipo == "ingreso" else -arqueo.monto
        turno.save(update_fields=["diferencia_arqueo"])


class Migration(migrations.Migration):

    dependencies = [
        ("ventas", "0009_envio_y_vueltos"),
    ]

    operations = [
        migrations.AddField(
            model_name="turno",
            name="diferencia_arqueo",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.RunPython(rescatar_diferencias, migrations.RunPython.noop),
    ]
