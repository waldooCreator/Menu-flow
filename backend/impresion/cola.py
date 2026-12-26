"""
La cola de impresión (SPEC-028, A): poner, entregar al puente y anotar cómo le fue.

Dos reglas gobiernan el módulo:

1. **Imprimir nunca tumba lo que lo pidió.** Lo automático entra por
   `en_segundo_plano`, después del commit y tragándose cualquier error (con su
   registro). Un pedido vale más que su papel.
2. **Ante la duda, no repetir; ante la falla, avisar.** Una comanda repetida
   es un plato botado. Una perdida se ve en la lista de fallidos y vuelve a la
   pantalla de la estación.
"""

import base64
import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .documento import escribir
from .models import DestinoCaja, Impresora
from .models import TrabajoImpresion as T

log = logging.getLogger(__name__)

MAX_INTENTOS = 3
# Cuánto se espera antes del segundo y del tercer intento. En menos de un
# minuto ya se sabe si es un parpadeo de la red o si hay que ir a mirar.
ESPERAS = (timedelta(seconds=5), timedelta(seconds=25))
# Si el puente tomó un papel y no dijo nada en este tiempo, se cayó a mitad.
# Tiene que ser más de lo que se demora una impresora que no contesta.
SIN_RESPUESTA = timedelta(seconds=90)
# Papeles por impresora en cada entrega: pocos, para que si el computador se
# apaga a mitad sean pocos los que quedan en duda.
POR_ENTREGA = 3

# Cuánto espera un papel antes de dejar de salir solo. Si el computador estuvo
# apagado toda la noche, al prenderlo no puede escupir las comandas de ayer.
# - Cocina, 15 minutos: para entonces la comanda ya se vio en pantalla (vuelve
#   sola si no hay puente) y repetirla en papel haría cocinar dos veces.
# - Caja, 1 hora: un recibo atrasado todavía sirve; uno de ayer, no.
# - Prueba, 2 minutos: es de quien está parado al frente mirando.
# Lo que se pasa queda como fallido: se ve en la lista y se puede mandar a mano.
CADUCIDAD_COCINA = timedelta(minutes=15)
CADUCIDAD_CAJA = timedelta(hours=1)
CADUCIDAD_PRUEBA = timedelta(minutes=2)

# Los que nadie volvió a mirar se borran. Los impresos se quedan (sin su
# contenido): son los que saben que el próximo es «COPIA».
OLVIDO = timedelta(days=7)


class SinImpresora(Exception):
    """No hay en qué imprimir; el mensaje es para mostrárselo a la persona."""


def en_segundo_plano(funcion, *args, **kwargs):
    """
    Corre `funcion` cuando la venta ya quedó guardada. Si falla, se anota y
    ya: el pedido, el cobro o el cierre están hechos y así se quedan.
    """

    def correr():
        try:
            funcion(*args, **kwargs)
        except Exception:
            log.exception("No se pudo mandar a imprimir (%s)", funcion)

    transaction.on_commit(correr)


# --- Poner en la cola ---------------------------------------------------------

def encolar(impresora, papel, titulo, contenido, *, clave=None, objeto_id=None, comanda=None,
            copia=False):
    """
    Con `clave`, sale una sola vez en la vida: si ya existe devuelve `None`.
    Lo decide la base (`unique`), así que dos avisos simultáneos tampoco lo
    duplican.
    """
    datos = dict(
        impresora=impresora, papel=papel, titulo=titulo[:120], contenido=contenido,
        objeto_id=objeto_id, comanda=comanda, copia=copia, clave=clave,
    )
    if clave is None:
        return T.objects.create(**datos)
    try:
        with transaction.atomic():
            return T.objects.create(**datos)
    except IntegrityError:
        if T.objects.filter(clave=clave).exists():
            return None
        raise


def impresora_de_estacion(estacion):
    impresora = estacion.impresora
    return impresora if impresora is not None and impresora.activa else None


def impresora_de_caja():
    impresora = DestinoCaja.actual().impresora
    return impresora if impresora is not None and impresora.activa else None


# --- Entregar al puente -------------------------------------------------------

def caducar():
    """
    Pasa a fallidos lo que ya no debe salir solo y devuelve a la cola lo que
    el puente dejó a mitad. No hay tareas de fondo: se corre cada vez que
    alguien mira la cola.
    """
    ahora = timezone.now()

    # El puente se cayó con papeles en la mano.
    a_mitad = T.objects.filter(estado=T.TOMADO, tomado_en__lt=ahora - SIN_RESPUESTA)
    a_mitad.filter(papel=T.PRUEBA).update(estado=T.DESCARTADO, terminado_en=ahora, contenido=[])
    a_mitad.filter(intentos__gte=MAX_INTENTOS).update(
        estado=T.FALLIDO, terminado_en=ahora,
        error="El computador que imprime dejó de responder a mitad del papel.")
    a_mitad.update(estado=T.PENDIENTE, no_antes_de=None)

    viejos = (
        Q(papel__in=T.DE_COCINA, en_cola_desde__lt=ahora - CADUCIDAD_COCINA)
        | Q(papel=T.PRUEBA, en_cola_desde__lt=ahora - CADUCIDAD_PRUEBA)
        | (~Q(papel__in=(*T.DE_COCINA, T.PRUEBA)) & Q(en_cola_desde__lt=ahora - CADUCIDAD_CAJA))
    )
    vencidos = T.objects.filter(viejos, estado=T.PENDIENTE)
    # Una prueba vieja no es un papel perdido: nadie la está esperando.
    vencidos.filter(papel=T.PRUEBA).update(estado=T.DESCARTADO, terminado_en=ahora, contenido=[])
    vencidos.update(
        estado=T.FALLIDO, terminado_en=ahora,
        error="El computador que imprime estuvo sin conexión y el papel se quedó esperando.")


def limpiar():
    """Borra los fallidos y descartados que ya nadie va a mirar."""
    T.objects.filter(
        estado__in=(T.FALLIDO, T.DESCARTADO), creado__lt=timezone.now() - OLVIDO).delete()


def _ya_no_hace_falta(trabajo):
    """
    Una comanda que mientras tanto alguien atendió por la pantalla. Lo que se
    pidió a mano sale siempre: la persona sabrá por qué.
    """
    from estaciones.models import Comanda
    from pedidos.models import Pedido

    if trabajo.comanda is None or trabajo.clave is None or trabajo.tanda:
        return False
    comanda, pedido = trabajo.comanda, trabajo.comanda.pedido
    if pedido.estado == Pedido.ENTREGADO:
        return True
    if trabajo.papel != T.COMANDA:
        return False
    if pedido.estado == Pedido.ANULADO or comanda.estado == Comanda.LISTA:
        return True
    # Sin pantalla, la comanda solo pudo empezarse en el tablero porque el
    # papel no salía. Imprimirla ahora haría que la preparen dos veces.
    return not comanda.estacion.usa_pantalla and comanda.estado != Comanda.PENDIENTE


def tomar(puente):
    """
    Los papeles que este computador debe imprimir ahora, marcados como tomados.

    `skip_locked`: si dos programas preguntan a la vez, el segundo salta lo
    que el primero está tomando en vez de esperarlo y repetirlo.

    Por impresora van en orden y de a una entrega: mientras tenga papeles sin
    respuesta, o el primero de la fila esté esperando otro intento, no se le
    dan más. Si no, el «ANULADO» podría salir antes que su comanda.
    """
    caducar()
    ahora = timezone.now()
    entregados = []
    for impresora in puente.impresoras.filter(activa=True).order_by("id"):
        with transaction.atomic():
            if T.objects.filter(impresora=impresora, estado=T.TOMADO).exists():
                continue
            fila = (
                T.objects.select_for_update(skip_locked=True, of=("self",))
                .filter(impresora=impresora, estado=T.PENDIENTE)
                .select_related("comanda__pedido", "comanda__estacion")
                .order_by("id")
            )
            for trabajo in fila[:POR_ENTREGA]:
                if trabajo.no_antes_de and trabajo.no_antes_de > ahora:
                    break
                if _ya_no_hace_falta(trabajo):
                    _cerrar(trabajo, T.DESCARTADO, "Ya se atendió por la pantalla.")
                    continue
                trabajo.estado = T.TOMADO
                trabajo.tomado_en = ahora
                trabajo.intentos += 1
                trabajo.save(update_fields=["estado", "tomado_en", "intentos"])
                entregados.append(_para_el_puente(trabajo, impresora))
    return entregados


def _para_el_puente(trabajo, impresora):
    return {
        "id": trabajo.id,
        # Con el id, dice si es el mismo papel o si alguien pidió repetirlo.
        "tanda": trabajo.tanda,
        "titulo": trabajo.titulo,
        "impresora": {
            campo: getattr(impresora, campo) for campo in (
                "id", "nombre", "conexion", "direccion", "puerto", "cola", "ancho", "lenguaje",
                "columnas", "copias",
            )
        },
        "datos": base64.b64encode(escribir(trabajo.contenido, impresora)).decode("ascii"),
    }


def _cerrar(trabajo, estado, error=""):
    trabajo.estado = estado
    trabajo.error = error[:300]
    trabajo.terminado_en = timezone.now()
    # El papel de un domicilio lleva nombre, teléfono y dirección: cuando ya
    # no va a salir de aquí, esos datos no tienen por qué quedar en una cola
    # (Ley 1581, SPEC-019). Reimprimir lo vuelve a armar desde el pedido.
    if estado != T.FALLIDO:
        trabajo.contenido = []
    trabajo.save(update_fields=["estado", "error", "terminado_en", "contenido"])


def anotar_resultado(puente, trabajo_id, ok, error=""):
    """
    Lo que respondió el puente. Devuelve `None` si ese trabajo no es de sus
    impresoras. Repetirlo no hace daño: el puente insiste si se cae la red.
    """
    with transaction.atomic():
        trabajo = (
            T.objects.select_for_update(of=("self",))
            .filter(pk=trabajo_id, impresora__puente=puente).select_related("impresora").first()
        )
        if trabajo is None:
            return None
        if ok:
            # También si llegó tarde y ya se había dado por perdido: el papel
            # existe, y eso manda sobre lo que se supuso.
            if trabajo.estado in (T.IMPRESO, T.DESCARTADO) or not trabajo.intentos:
                return trabajo
            _cerrar(trabajo, T.IMPRESO)
            Impresora.objects.filter(pk=trabajo.impresora_id).update(
                probada_en=timezone.now(), ultimo_error="")
            # Ya salió: los intentos fallidos del mismo papel dejan de estorbar.
            if trabajo.objeto_id and trabajo.papel not in (T.CAMBIO, T.ANULADO):
                T.objects.filter(
                    papel=trabajo.papel, objeto_id=trabajo.objeto_id, estado=T.FALLIDO,
                ).update(estado=T.DESCARTADO, contenido=[])
        else:
            if trabajo.estado != T.TOMADO:
                return trabajo
            error = (str(error or "").strip() or "La impresora no respondió.")[:300]
            Impresora.objects.filter(pk=trabajo.impresora_id).update(ultimo_error=error)
            # Una prueba no se reintenta: la persona está ahí y vuelve a tocar.
            if trabajo.papel == T.PRUEBA:
                _cerrar(trabajo, T.DESCARTADO, error)
            elif trabajo.intentos >= MAX_INTENTOS:
                _cerrar(trabajo, T.FALLIDO, error)
            else:
                trabajo.estado = T.PENDIENTE
                trabajo.error = error
                trabajo.no_antes_de = timezone.now() + ESPERAS[trabajo.intentos - 1]
                trabajo.save(update_fields=["estado", "error", "no_antes_de"])

    if ok and trabajo.papel == T.COMANDA:
        # Aparte: el papel ya salió, y que esto falle no puede hacer que se
        # vuelva a imprimir.
        try:
            _comanda_en_papel(trabajo.comanda_id)
        except Exception:
            log.exception("No se pudo actualizar la comanda %s tras imprimirla", trabajo.comanda_id)
    return trabajo


def _comanda_en_papel(comanda_id):
    """
    En una estación sin pantalla, que salga el papel ES empezar a preparar:
    nadie va a tocar «Empezar». Con pantalla no se toca nada, manda el tablero.
    """
    from estaciones.estado import recalcular_estado_pedido
    from estaciones.models import Comanda
    from pedidos.models import Pedido

    comanda = Comanda.objects.select_related("estacion").filter(pk=comanda_id).first()
    if comanda is None or comanda.estacion.usa_pantalla:
        return
    with transaction.atomic():
        # Pedido y después comanda, el mismo orden del tablero (ADR-008).
        pedido = Pedido.objects.select_for_update().get(pk=comanda.pedido_id)
        comanda = Comanda.objects.select_for_update().get(pk=comanda.pk)
        if comanda.estado == Comanda.PENDIENTE:
            comanda.marcar_en_preparacion()
        recalcular_estado_pedido(pedido)


# --- A mano -------------------------------------------------------------------

def reintentar(trabajo_id, impresora=None):
    """Vuelve a la cola con la cuenta en cero. `None` si ya no está fallido."""
    with transaction.atomic():
        trabajo = (
            T.objects.select_for_update(of=("self",)).select_related("impresora")
            .filter(pk=trabajo_id, estado=T.FALLIDO).first()
        )
        if trabajo is None:
            return None
        if impresora is not None:
            trabajo.impresora = impresora
        if trabajo.impresora is None:
            raise SinImpresora("Esa impresora ya no existe. Escoja otra.")
        if not trabajo.impresora.activa:
            raise SinImpresora(
                f"«{trabajo.impresora.nombre}» está apagada en Ajustes. Enciéndala o escoja otra.")
        trabajo.estado = T.PENDIENTE
        trabajo.intentos = 0
        trabajo.tanda += 1
        trabajo.error = ""
        trabajo.en_cola_desde = timezone.now()
        trabajo.no_antes_de = trabajo.tomado_en = trabajo.terminado_en = None
        trabajo.save()
    return trabajo


def descartar(trabajo_id):
    """No se va a imprimir. Uno que ya está en el puente no se puede devolver."""
    with transaction.atomic():
        trabajo = T.objects.select_for_update().filter(
            pk=trabajo_id, estado__in=(T.PENDIENTE, T.FALLIDO)).first()
        if trabajo is not None:
            _cerrar(trabajo, T.DESCARTADO, trabajo.error)
    return trabajo
