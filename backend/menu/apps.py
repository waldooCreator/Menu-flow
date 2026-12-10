from django.apps import AppConfig


class MenuConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "menu"
    verbose_name = "Menú"

    def ready(self):
        # SPEC-026: los tipos de los modelos 3D no dependen de la tabla del sistema operativo
        # (S19), y quitar un modelo o borrar su plato borra sus archivos al confirmar (S18).
        from django.db.models.signals import post_delete

        from .modelos_3d import borrar_archivos_del_modelo, registrar_tipos_mime
        from .models import Modelo3D

        registrar_tipos_mime()
        post_delete.connect(
            borrar_archivos_del_modelo, sender=Modelo3D, dispatch_uid="spec026_borrar_archivos_modelo_3d",
        )
