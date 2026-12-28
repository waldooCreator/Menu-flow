from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from pedidos.visita import EscanearMesaView

admin.site.site_header = "Terra — Administración"
admin.site.site_title = "Terra"
admin.site.index_title = "Configuración del sitio"

urlpatterns = [
    # Django es solo API y permisos (ADR-006). El admin de Django se deja
    # disponible como herramienta de depuración de bajo nivel — nada del
    # sistema se gestiona desde aquí; toda la gestión real es el panel Vue
    # consumiendo /api/.
    path("admin/", admin.site.urls),
    path("api/", include("nucleo.api_router")),
    # El QR impreso de cada mesa (SPEC-029). Es la única dirección fuera de
    # /api/ que atiende Django: el pase se entrega aquí, al escanear, y la
    # página que se abre después ya no sirve para sentarse en la mesa.
    path("m/<str:codigo>", EscanearMesaView.as_view(), name="escanear-mesa"),
    path("m/<str:codigo>/", EscanearMesaView.as_view()),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
