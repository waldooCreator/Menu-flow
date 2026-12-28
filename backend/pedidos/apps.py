from django.apps import AppConfig


class PedidosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pedidos"
    verbose_name = "Pedidos"

    def ready(self):
        from django.db.models.signals import pre_delete

        from menu.models import Plato

        from .visita import subir_version_por_plato

        pre_delete.connect(subir_version_por_plato, sender=Plato, dispatch_uid="spec029_plato_borrado")
