"""
El mesero de la mesa (SPEC-028, sección D).

La regla que comparten el llamado y el pedido directo: quién responde por una
mesa y, si no hay nadie, a quién le toca. Vive aparte de las vistas para que
las dos puertas contesten SIEMPRE lo mismo: si el cliente llama le suena a
Ana, y si pide a cocina el pedido queda a nombre de Ana.
"""

from django.contrib.auth.models import User
from django.db.models import Count, Max, Q
from django.utils import timezone

from nucleo.permisos import tiene_permiso, usuarios_con

from .models import AsignacionLlamado, Pedido

PERMISO_LLAMADOS = "servicio.llamados"

# Los roles que son «caja»: reciben lo que ningún mesero pudo atender. Por eso
# mismo no entran al reparto normal, aunque tengan turno y todos los permisos:
# el contador de quien no toma pedidos siempre estaría en cero y le caerían
# todos los llamados del salón.
ROLES_CAJA = ("cajero", "admin")


def nombre_de(usuario):
    if usuario is None:
        return None
    return usuario.get_full_name().strip() or usuario.username


def mesero_json(usuario):
    """La forma `{id, nombre} | null` del contrato."""
    return {"id": usuario.id, "nombre": nombre_de(usuario)} if usuario else None


# --------------------------------------------------------------------------
# Quién es quién
# --------------------------------------------------------------------------

def _de_caja():
    # El superusuario cuenta como administrador aunque no esté en el grupo,
    # igual que en el panel de personal (`nucleo.usuarios`).
    return Q(groups__name__in=ROLES_CAJA) | Q(is_superuser=True)


def usuarios_de_caja():
    return User.objects.filter(_de_caja(), is_active=True).distinct()


def es_de_caja(usuario):
    return usuarios_de_caja().filter(pk=usuario.pk).exists()


def en_turno(usuario):
    """Activo y con turno abierto: está trabajando ahora mismo."""
    from ventas.operaciones import turno_abierto_de

    return bool(usuario and usuario.is_active and turno_abierto_de(usuario))


def puede_responder(usuario):
    """
    Además del turno exige el permiso: sin él, el llamado le llegaría a
    alguien cuya app no lo muestra, y la mesa se quedaría esperando.
    """
    return en_turno(usuario) and tiene_permiso(usuario, PERMISO_LLAMADOS)


# --------------------------------------------------------------------------
# A quién le toca (D2)
# --------------------------------------------------------------------------

def candidatos():
    """
    Los meseros a los que se les puede pasar una mesa, el que le toca primero.

    Orden: menos pedidos hoy; si empatan, quien lleve más tiempo sin recibir
    un llamado (y antes que todos, quien nunca ha recibido). Sin ese segundo
    criterio, a primera hora —todos en cero— le sonarían todos al mismo.

    «Hoy» es el día del restaurante (`TIME_ZONE`), no el de UTC: en Bogotá el
    día UTC cambia a las 7 de la noche y reiniciaría el contador en plena
    cena. Los domicilios no suman: no son una mesa que atender.
    """
    from ventas.models import Turno

    personas = list(
        usuarios_con(PERMISO_LLAMADOS)
        .filter(turnos__estado=Turno.ABIERTO)
        .exclude(pk__in=usuarios_de_caja().values("pk"))
        .distinct()
    )
    ids = [p.id for p in personas]
    medianoche = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    pedidos = dict(
        Pedido.objects.filter(mesero__in=ids, es_domicilio=False, creado__gte=medianoche)
        .exclude(estado=Pedido.ANULADO)
        .order_by().values("mesero").annotate(n=Count("id")).values_list("mesero", "n")
    )
    ultimo = dict(
        AsignacionLlamado.objects.filter(mesero__in=ids)
        .order_by().values("mesero").annotate(u=Max("creada")).values_list("mesero", "u")
    )
    return sorted(personas, key=lambda p: (
        pedidos.get(p.id, 0),
        # `False` va antes: quien nunca recibió, primero.
        p.id in ultimo,
        ultimo[p.id].timestamp() if p.id in ultimo else 0,
        p.id,
    ))


# --------------------------------------------------------------------------
# El de esta mesa (D1)
# --------------------------------------------------------------------------

def pedido_abierto(mesa):
    """
    El pedido vigente de la mesa: no anulado y de una cuenta que no se ha
    cobrado (SPEC-013: la visita es la cuenta abierta). Un pedido viejo sin
    cuenta (anterior a SPEC-013) cuenta como abierto mientras no se entregue.
    El más reciente, si hay varios: es el mesero que la atendió último.
    """
    from ventas.models import Cuenta

    return (
        Pedido.objects.filter(mesa=mesa)
        .exclude(estado=Pedido.ANULADO)
        .filter(
            Q(cuenta__estado=Cuenta.ABIERTA)
            | Q(cuenta__isnull=True, estado__in=[
                Pedido.PENDIENTE, Pedido.EN_PREPARACION, Pedido.LISTO,
            ])
        )
        .select_related("mesero")
        .order_by("-creado")
        .first()
    )


def responsable_de(mesa, pedido=None):
    """
    El mesero propio de la mesa que puede responder AHORA, o `None`.

    Si la mesa no tiene mesero anotado se mira quién tomó su pedido abierto.
    Pasa cuando un pedido se movió a esta mesa, cuando se liberó por error y
    se revirtió, o con las visitas que ya estaban en curso al instalar
    SPEC-028: en los tres casos el cliente ya tiene quién lo atiende.
    """
    mesero = mesa.mesero
    if mesero is None:
        pedido = pedido or pedido_abierto(mesa)
        mesero = pedido.mesero if pedido else None
    return mesero if puede_responder(mesero) else None


def ligar_mesa(mesa, usuario, forzar=False):
    """
    Deja la mesa a cargo de `usuario`. **Llamar con la fila de la mesa
    bloqueada**: dos meseros que respondan a la vez no pueden quedársela los
    dos.

    Gana lo primero que pase: si ya tiene un mesero con turno, no se la quita
    nadie por tomarle un pedido de paso. `forzar` es para quien lo pide
    expresamente (habilitar la mesa, o «tomar mesa»).
    """
    if mesa.mesero_id == usuario.id:
        return True
    if not forzar and en_turno(mesa.mesero):
        return False
    mesa.mesero = usuario
    mesa.save(update_fields=["mesero"])
    return True
