"""
Qué se imprime y dónde (SPEC-028, A): une los papeles con la cola.

Las funciones `auto_*` las llaman las señales, siempre después del commit
(`cola.en_segundo_plano`). `a_mano` es el botón «Imprimir».
"""

from datetime import timedelta

from django.utils import timezone

from . import papeles
from .cola import SinImpresora, encolar, impresora_de_caja, impresora_de_estacion
from .models import DestinoCaja
from .models import TrabajoImpresion as T

# Dos llamados seguidos pidiendo la cuenta no son dos cuentas.
ESPERA_ENTRE_CUENTAS = timedelta(minutes=5)


def _comandas():
    from estaciones.models import Comanda

    return Comanda.objects.select_related(
        "estacion__impresora__puente", "pedido__mesa__zona", "pedido__mesero")


# --- Cocina -------------------------------------------------------------------

def auto_comanda(comanda_id):
    from pedidos.models import Pedido

    comanda = _comandas().filter(pk=comanda_id).first()
    if comanda is None or comanda.pedido.estado in (Pedido.ENTREGADO, Pedido.ANULADO):
        return
    impresora = impresora_de_estacion(comanda.estacion)
    if impresora is None or not comanda.detalles.exists():
        return
    titulo, contenido = papeles.comanda(comanda)
    encolar(impresora, T.COMANDA, titulo, contenido, clave=f"comanda:{comanda.id}",
            objeto_id=comanda.id, comanda=comanda)


def auto_cambio(novedad_id, observacion=""):
    """
    A la estación afectada, o a todas si el cambio es de todo el pedido
    (otra mesa). No se imprime si la comanda salió con el cambio ya adentro:
    un plato nuevo que estrena estación trae comanda propia, y dos papeles del
    mismo plato son dos platos.
    """
    from pedidos.models import Novedad

    novedad = Novedad.objects.filter(pk=novedad_id).first()
    if novedad is None:
        return
    comandas = _comandas().filter(pedido=novedad.pedido_id)
    if novedad.estacion_id:
        comandas = comandas.filter(estacion=novedad.estacion_id)
    for comanda in comandas:
        impresora = impresora_de_estacion(comanda.estacion)
        if impresora is None:
            continue
        if T.objects.filter(clave=f"comanda:{comanda.id}", creado__gte=novedad.creada).exists():
            continue
        titulo, contenido = papeles.cambio(novedad, comanda, observacion)
        papel = T.ANULADO if novedad.tipo == Novedad.QUITAR_ITEM else T.CAMBIO
        encolar(impresora, papel, titulo, contenido, clave=f"cambio:{novedad.id}:{comanda.id}",
                objeto_id=comanda.id, comanda=comanda)


def auto_anulacion(cuenta_id):
    """
    Anularon la cuenta con pedidos en cocina. La tarjeta desaparece sola de la
    pantalla, pero un papel sigue ahí diciendo que cocinen.
    """
    for comanda in _comandas().filter(pedido__cuenta=cuenta_id, pedido__entregado_en__isnull=True):
        suyos = T.objects.filter(comanda=comanda)
        # Lo que no alcanzó a salir, que no salga.
        suyos.filter(estado=T.PENDIENTE).update(
            estado=T.DESCARTADO, terminado_en=timezone.now(), contenido=[], error="Se anuló el pedido.")
        if not suyos.filter(papel=T.COMANDA, estado__in=(T.IMPRESO, T.TOMADO)).exists():
            continue
        impresora = impresora_de_estacion(comanda.estacion)
        if impresora is None:
            continue
        titulo, contenido = papeles.comanda_anulada(comanda)
        encolar(impresora, T.ANULADO, titulo, contenido, clave=f"anulada:{comanda.id}",
                objeto_id=comanda.id, comanda=comanda)


# --- Caja ---------------------------------------------------------------------

def _caja_para(papel):
    """La impresora de caja, si ese papel está encendido para salir solo."""
    return impresora_de_caja() if getattr(DestinoCaja.actual(), papel) else None


def _cuenta(cuenta_id):
    from ventas.models import Cuenta

    return Cuenta.objects.select_related("mesa", "cliente", "medio_pago").filter(pk=cuenta_id).first()


def auto_cuenta(llamado_id):
    """El cliente tocó «Pedir la cuenta»: sale en caja para que se la lleven."""
    from pedidos.models import Llamado
    from ventas.models import Cuenta

    llamado = Llamado.objects.filter(pk=llamado_id).first()
    impresora = _caja_para("cuenta")
    if llamado is None or impresora is None:
        return
    cuenta = Cuenta.objects.filter(mesa=llamado.mesa_id, estado=Cuenta.ABIERTA).first()
    if cuenta is None:
        return
    recientes = T.objects.filter(
        papel=T.CUENTA, objeto_id=cuenta.id, creado__gte=timezone.now() - ESPERA_ENTRE_CUENTAS)
    if recientes.exclude(estado=T.DESCARTADO).exists():
        return
    copia = _ya_salio(T.CUENTA, cuenta.id)
    try:
        titulo, contenido = papeles.cuenta_previa(cuenta, copia)
    except papeles.PapelInvalido:
        return  # pidió la cuenta sin haber pedido nada
    encolar(impresora, T.CUENTA, titulo, contenido, clave=f"cuenta:{cuenta.id}:{llamado.id}",
            objeto_id=cuenta.id, copia=copia)


def auto_recibo(cuenta_id):
    from pedidos.models import Pedido

    cuenta = _cuenta(cuenta_id)
    if cuenta is None:
        return
    if cuenta.es_domicilio:
        # «Cobrar al finalizar» paga un instante después de confirmar. Si el
        # papel del domicilio no ha salido, que salga diciendo que ya está pago.
        for pedido in Pedido.objects.filter(cuenta=cuenta, es_domicilio=True):
            _, contenido = papeles.domicilio(pedido)
            T.objects.filter(clave=f"domicilio:{pedido.id}", estado=T.PENDIENTE).update(contenido=contenido)
    impresora = _caja_para("recibo")
    if impresora is None:
        return
    titulo, contenido = papeles.recibo(cuenta)
    encolar(impresora, T.RECIBO, titulo, contenido, clave=f"recibo:{cuenta.id}", objeto_id=cuenta.id)


def auto_domicilio(pedido_id):
    from pedidos.models import Pedido

    pedido = Pedido.objects.select_related("cuenta__cliente").filter(pk=pedido_id).first()
    impresora = _caja_para("domicilio")
    if pedido is None or pedido.cuenta is None or impresora is None:
        return
    titulo, contenido = papeles.domicilio(pedido)
    encolar(impresora, T.DOMICILIO, titulo, contenido, clave=f"domicilio:{pedido.id}",
            objeto_id=pedido.id)


def auto_cierre(turno_id):
    from ventas.models import Turno

    turno = Turno.objects.select_related("responsable", "cerrado_por").filter(pk=turno_id).first()
    impresora = _caja_para("cierre_turno")
    if turno is None or impresora is None:
        return
    titulo, contenido = papeles.cierre_turno(turno)
    encolar(impresora, T.CIERRE_TURNO, titulo, contenido, clave=f"cierre_turno:{turno.id}",
            objeto_id=turno.id)


# --- A mano -------------------------------------------------------------------

def _ya_salio(papel, objeto_id):
    return T.objects.filter(papel=papel, objeto_id=objeto_id, estado=T.IMPRESO).exists()


def buscar(papel, objeto_id):
    """Lo que se va a imprimir, o `None` si no existe."""
    from pedidos.models import Pedido
    from ventas.models import Turno

    if papel == T.COMANDA:
        return _comandas().filter(pk=objeto_id).first()
    if papel in (T.CUENTA, T.RECIBO):
        return _cuenta(objeto_id)
    if papel == T.DOMICILIO:
        return Pedido.objects.select_related(
            "cuenta__cliente", "cuenta__medio_pago").filter(pk=objeto_id).first()
    return Turno.objects.select_related("responsable", "cerrado_por").filter(pk=objeto_id).first()


REDACTAR = {
    T.COMANDA: papeles.comanda,
    T.CUENTA: papeles.cuenta_previa,
    T.RECIBO: papeles.recibo,
    T.DOMICILIO: papeles.domicilio,
    T.CIERRE_TURNO: papeles.cierre_turno,
}


def _impresora_a_mano(papel, objeto):
    """La impresora del lugar, o una explicación de por qué no hay en qué imprimir."""
    es_comanda = papel == T.COMANDA
    impresora = objeto.estacion.impresora if es_comanda else DestinoCaja.actual().impresora
    lugar = f"«{objeto.estacion.nombre}»" if es_comanda else "La caja"
    if impresora is None:
        raise SinImpresora(f"{lugar} no tiene impresora. Se escoge en Ajustes, en Impresoras.")
    if not impresora.activa:
        raise SinImpresora(
            f"La impresora «{impresora.nombre}» está apagada. Se enciende en Ajustes, en Impresoras.")
    return impresora


def a_mano(papel, objeto, **extra):
    """
    El botón «Imprimir». Si ya había salido, marcado «COPIA». `extra` es lo
    propio de cada papel (la propina de la cuenta).

    Si ese mismo papel está todavía en la fila no se agrega otro: quien toca
    tres veces porque la impresora se demora no quiere tres papeles.
    """
    impresora = _impresora_a_mano(papel, objeto)
    copia = _ya_salio(papel, objeto.pk)
    titulo, contenido = REDACTAR[papel](objeto, copia, **extra)

    en_fila = T.objects.filter(papel=papel, objeto_id=objeto.pk, impresora=impresora)
    if papel == T.COMANDA:
        # No se actualiza: sus cambios van en papeles aparte y los repetiría.
        actual = en_fila.filter(estado__in=T.EN_COLA).order_by("-id").first()
        if actual is not None:
            return actual
    else:
        # Los demás salen con lo de ahora: la cuenta pudo crecer mientras
        # esperaba. Uno que ya va en camino no se toca y se encola el nuevo.
        actual = en_fila.filter(estado=T.PENDIENTE).order_by("-id").first()
        if actual is not None and T.objects.filter(
            pk=actual.pk, estado=T.PENDIENTE,
        ).update(contenido=contenido, copia=copia):
            return actual
        ultimo = en_fila.filter(estado=T.TOMADO).order_by("-id").first()
        if ultimo is not None and ultimo.contenido == contenido:
            return ultimo
    return encolar(impresora, papel, titulo, contenido, objeto_id=objeto.pk, copia=copia,
                   comanda=objeto if papel == T.COMANDA else None)
