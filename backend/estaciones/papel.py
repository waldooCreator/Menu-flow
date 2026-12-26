"""
Estaciones que trabajan con papel y sin pantalla (SPEC-028, A).

La regla que manda aquí es una: **una comanda que nadie puede ver es un plato
que no se cocina**. Por eso solo se esconde del tablero cuando hay certeza de
que está en papel, o cuando acaba de mandarse y todo va bien. Ante cualquier
duda (falló, no hay computador, se demora) vuelve a la pantalla: verla repetida
es una molestia, no verla es un cliente esperando.
"""

from datetime import datetime, timedelta
from datetime import timezone as husos

from django.db.models import BooleanField, Exists, ExpressionWrapper, OuterRef, Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

# Lo que se le da a un papel recién mandado para salir antes de mostrar la
# comanda en pantalla. Lo normal son dos o tres segundos.
ESPERA_DEL_PAPEL = timedelta(seconds=60)

NUNCA = datetime(2000, 1, 1, tzinfo=husos.utc)


def _saliendo():
    """El papel va en camino y nada ha fallado: computador encendido y primer intento."""
    from impresion.models import PUENTE_SE_DA_POR_CAIDO, TrabajoImpresion

    ahora = timezone.now()
    return Q(
        estado__in=TrabajoImpresion.EN_COLA, intentos__lte=1, error="",
        en_cola_desde__gte=ahora - ESPERA_DEL_PAPEL,
        impresora__activa=True,
        impresora__puente__visto_en__gte=ahora - PUENTE_SE_DA_POR_CAIDO,
    )


def con_papel(comandas):
    """
    Anota en cada comanda:

    - `solo_en_papel`: su estación no usa pantalla y el papel YA salió.
    - `oculta`: lo anterior, o el papel va saliendo sin problemas.

    Un cambio que no salió en papel también la devuelve a la pantalla, hasta
    que la cocina toque «Visto»: si no, prepararían el pedido de antes.
    """
    from impresion.models import TrabajoImpresion as T

    suyos = T.objects.filter(comanda=OuterRef("pk"))
    cambio_perdido = (
        suyos.filter(
            papel__in=(T.CAMBIO, T.ANULADO),
            creado__gt=Coalesce(OuterRef("novedades_vistas_hasta"), Value(NUNCA)),
        )
        .exclude(estado=T.IMPRESO).exclude(_saliendo())
    )
    return comandas.annotate(
        con_impresa=Exists(suyos.filter(papel=T.COMANDA, estado=T.IMPRESO)),
        con_papel_en_camino=Exists(suyos.filter(_saliendo(), papel=T.COMANDA)),
        con_cambio_perdido=Exists(cambio_perdido),
    ).annotate(
        solo_en_papel=_si(
            Q(estacion__usa_pantalla=False, con_impresa=True, con_cambio_perdido=False)),
        oculta=_si(
            Q(estacion__usa_pantalla=False, con_cambio_perdido=False)
            & (Q(con_impresa=True) | Q(con_papel_en_camino=True))
        ),
    )


def _si(condicion):
    return ExpressionWrapper(condicion, output_field=BooleanField())


def en_pantalla(comandas):
    """Las que el tablero tiene que mostrar."""
    return con_papel(comandas).filter(oculta=False)
