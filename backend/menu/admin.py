from django.contrib import admin

from .models import Categoria, ComponentePromocion, Etiqueta, Modelo3D, ObservacionRapida, Plato


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "orden", "cantidad_platos")
    list_editable = ("orden",)
    ordering = ("orden", "nombre")

    @admin.display(description="Platos")
    def cantidad_platos(self, obj):
        return obj.platos.count()


@admin.register(Etiqueta)
class EtiquetaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "slug")
    prepopulated_fields = {"slug": ("nombre",)}


class ComponentePromocionInline(admin.TabularInline):
    model = ComponentePromocion
    extra = 0


class PlatoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "categoria", "precio", "disponible", "orden")
    list_filter = ("tipo", "categoria", "disponible", "etiquetas")
    list_editable = ("precio", "disponible", "orden")
    search_fields = ("nombre", "descripcion")
    filter_horizontal = ("etiquetas",)
    inlines = [ComponentePromocionInline]
    fields = (
        "tipo", "categoria", "nombre", "descripcion", "precio", "foto",
        "disponible", "alergenos", "estadisticas", "etiquetas", "orden",
        "activa", "vigente_desde", "vigente_hasta", "dias_semana", "hora_inicio", "hora_fin",
    )


admin.site.register(Plato, PlatoAdmin)


@admin.register(ObservacionRapida)
class ObservacionRapidaAdmin(admin.ModelAdmin):
    list_display = ("texto", "orden")
    list_editable = ("orden",)


@admin.register(Modelo3D)
class Modelo3DAdmin(admin.ModelAdmin):
    """
    SPEC-026: solo para depurar. Los modelos se suben, publican y quitan desde el panel, que
    pasa por la revisión del archivo y por el procesador; aquí no se cambia nada.
    """

    list_display = ("plato", "estado", "tarea", "publicado", "triangulos", "peso", "cambiado_en")
    list_filter = ("estado", "publicado")
    list_select_related = ("plato",)
    search_fields = ("plato__nombre", "nombre_original")
    # El pendiente vive fuera de MEDIA_ROOT y no tiene dirección: se muestra solo su nombre.
    exclude = ("pendiente",)
    readonly_fields = ("archivo_pendiente",)

    @admin.display(description="Pendiente")
    def archivo_pendiente(self, obj):
        return obj.pendiente.name or "—"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
