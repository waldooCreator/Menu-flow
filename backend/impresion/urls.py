from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("impresoras", views.ImpresoraViewSet, basename="impresora")
router.register("impresion/puentes", views.PuenteViewSet, basename="impresion-puente")
router.register("impresion/trabajos", views.TrabajoViewSet, basename="impresion-trabajo")

urlpatterns = [
    path("impresion/lugares/", views.LugaresView.as_view(), name="impresion-lugares"),
    path("impresion/lugares/estacion/<int:pk>/", views.LugarEstacionView.as_view(),
         name="impresion-lugar-estacion"),
    path("impresion/lugares/caja/", views.LugarCajaView.as_view(), name="impresion-lugar-caja"),
    path("impresion/programa/", views.ProgramaView.as_view(), name="impresion-programa"),
    path("impresion/imprimir/", views.ImprimirView.as_view(), name="impresion-imprimir"),
    # El programa del local (con su propio token, no con una sesión)
    path("puente/vincular/", views.VincularView.as_view(), name="puente-vincular"),
    path("puente/latido/", views.LatidoView.as_view(), name="puente-latido"),
    path("puente/tomar/", views.TomarView.as_view(), name="puente-tomar"),
    path("puente/trabajos/<int:pk>/resultado/", views.ResultadoView.as_view(), name="puente-resultado"),
    path("", include(router.urls)),
]
