from django.apps import AppConfig


class ImpresionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "impresion"
    verbose_name = "Impresoras"

    def ready(self):
        # Los papeles salen por señales y no llamando desde `pedidos` o
        # `ventas`: así vender y cocinar no saben que existen las impresoras,
        # y una impresora dañada no tiene por dónde tumbar un cobro.
        from . import senales

        senales.conectar()
