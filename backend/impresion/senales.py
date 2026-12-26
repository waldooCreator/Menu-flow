"""
Cuándo sale cada papel (SPEC-028, A).

| Pasa esto                         | Sale                        |
|-----------------------------------|-----------------------------|
| Nace una `Comanda` (ruteo)        | Comanda, en su estación     |
| Nace una `Novedad`                | Cambio o anulado, ídem      |
| Se anula una cuenta               | Anulado, en cada estación   |
| El cliente pide la cuenta         | Cuenta, en caja             |
| Se cobra una cuenta               | Recibo, en caja             |
| Nace un pedido a domicilio        | Domicilio, en caja          |
| Se cierra un turno                | Cierre de turno, en caja    |

Las señales solo apuntan qué pasó; el trabajo se hace después del commit. Un
cobro que al final no se guardó no deja recibo.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models.signals import post_save
from django.utils import timezone

from . import lanzar
from .cola import en_segundo_plano

log = logging.getLogger(__name__)

# Guardar otra vez una cuenta cobrada hace un mes no es cobrarla: solo cuenta
# como nuevo lo que pasó en este momento.
AHORA_MISMO = timedelta(minutes=2)


def _reciente(momento):
    return momento is not None and momento >= timezone.now() - AHORA_MISMO


def al_guardar_comanda(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        en_segundo_plano(lanzar.auto_comanda, instance.pk)


def _observacion_del_agregado(novedad):
    """
    Se lee aquí y no después del commit: en este instante el plato recién
    agregado es el último del pedido; si agregan varios de una vez, después ya
    no se sabría cuál es cuál.
    """
    from pedidos.models import DetallePedido

    try:
        with transaction.atomic():
            return DetallePedido.objects.filter(pedido=novedad.pedido_id).order_by("-id").values_list(
                "observacion", flat=True).first() or ""
    except Exception:
        log.exception("No se pudo leer la observación del plato agregado")
        return ""


def al_guardar_novedad(sender, instance, created, raw=False, **kwargs):
    if not created or raw:
        return
    observacion = _observacion_del_agregado(instance) if instance.tipo == instance.AGREGAR_ITEM else ""
    en_segundo_plano(lanzar.auto_cambio, instance.pk, observacion)


def al_guardar_llamado(sender, instance, created, raw=False, **kwargs):
    if created and not raw and instance.motivo == instance.CUENTA:
        en_segundo_plano(lanzar.auto_cuenta, instance.pk)


def al_guardar_pedido(sender, instance, created, raw=False, **kwargs):
    if created and not raw and instance.es_domicilio:
        en_segundo_plano(lanzar.auto_domicilio, instance.pk)


def al_guardar_cuenta(sender, instance, raw=False, **kwargs):
    if raw:
        return
    if instance.estado == instance.CERRADA and _reciente(instance.cerrada_en):
        en_segundo_plano(lanzar.auto_recibo, instance.pk)
    elif instance.estado == instance.ANULADA and _reciente(instance.anulada_en):
        en_segundo_plano(lanzar.auto_anulacion, instance.pk)


def al_guardar_turno(sender, instance, raw=False, **kwargs):
    if not raw and instance.estado == instance.CERRADO and _reciente(instance.cerrado_en):
        en_segundo_plano(lanzar.auto_cierre, instance.pk)


def conectar():
    from estaciones.models import Comanda
    from pedidos.models import Llamado, Novedad, Pedido
    from ventas.models import Cuenta, Turno

    for modelo, funcion in (
        (Comanda, al_guardar_comanda), (Novedad, al_guardar_novedad), (Llamado, al_guardar_llamado),
        (Pedido, al_guardar_pedido), (Cuenta, al_guardar_cuenta), (Turno, al_guardar_turno),
    ):
        post_save.connect(funcion, sender=modelo, dispatch_uid=f"impresion_{funcion.__name__}")
