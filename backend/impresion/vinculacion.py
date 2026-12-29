"""
Conectar el computador del local (SPEC-028, A).

El administrador pide un número en Ajustes y lo escribe en el programa. A
cambio el programa recibe un token largo, que es con el que habla de ahí en
adelante: el número no vuelve a servir.
"""

import secrets

from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission

from .models import VIDA_CODIGO, CodigoVinculacion, Impresora, Puente


class CodigoInvalido(Exception):
    """El número no sirve; el mensaje es para quien lo está escribiendo."""


def crear_codigo():
    """
    Un número nuevo. El anterior deja de servir: con uno solo vivo a la vez,
    los intentos de adivinar no se multiplican por los números pedidos.
    """
    codigo = f"{secrets.randbelow(10**6):06d}"
    with transaction.atomic():
        CodigoVinculacion.objects.all().delete()
        fila = CodigoVinculacion.objects.create(
            codigo_hash=CodigoVinculacion.huella(codigo), vence_en=timezone.now() + VIDA_CODIGO)
    return codigo, fila.vence_en


def _gastar(codigo):
    """
    ¿Sirve este número? Si sirve queda usado; si no, cuenta como intento. El
    bloqueo de la fila hace que dos computadores con el mismo número no entren
    los dos, y que mil intentos simultáneos se cuenten de a uno.
    """
    with transaction.atomic():
        fila = CodigoVinculacion.objects.select_for_update().order_by("-creado").first()
        if fila is None or not fila.vigente:
            return False
        if constant_time_compare(fila.codigo_hash, CodigoVinculacion.huella(codigo)):
            fila.usado_en = timezone.now()
            fila.save(update_fields=["usado_en"])
            return True
        fila.intentos += 1
        fila.save(update_fields=["intentos"])
        return False


def vincular(codigo, nombre, sistema="", anterior=""):
    """
    Devuelve el token. Es la única vez que existe completo de este lado.

    Reinstalar el programa en el mismo computador (mismo nombre, y el de antes
    apagado) renueva el que ya estaba en vez de crear otro: así conserva sus
    impresoras y nadie tiene que volver a escogerlas. Con `anterior` (la huella
    de la última clave que tuvo ese computador) se sabe que es el mismo sin
    adivinar por el nombre, y aunque el programa de antes siga abierto.
    """
    codigo = "".join(c for c in str(codigo or "") if c.isdigit())
    if len(codigo) != 6 or not _gastar(codigo):
        raise CodigoInvalido(
            "Ese número no sirve o ya venció. Pida otro en Ajustes, en Impresoras.")
    nombre = " ".join(str(nombre or "").split())[:80] or "Computador"
    sistema = " ".join(str(sistema or "").split())[:80]

    with transaction.atomic():
        puente = next(iter(
            Puente.objects.select_for_update().filter(token_hash=anterior)
            if isinstance(anterior, str) and len(anterior) == 64 and anterior.isalnum() else ()), None) or next(
            (p for p in Puente.objects.select_for_update().filter(nombre=nombre) if not p.conectado),
            None) or Puente(nombre=nombre)
        puente.sistema = sistema
        puente.visto_en = puente.vinculado_en = timezone.now()
        token = puente.renovar_token()
        puente.save()
        # Las que quedaron sin computador porque se quitó el anterior. Solo si
        # este es el único: con dos no se puede adivinar de cuál son.
        if Puente.objects.count() == 1:
            Impresora.objects.filter(puente__isnull=True).update(puente=puente)
    return token


class AutenticacionPuente(BaseAuthentication):
    """`Authorization: Puente <token>`. No es un usuario: solo sirve en /api/puente/."""

    CLAVE = "Puente"

    def authenticate(self, request):
        partes = get_authorization_header(request).split()
        if len(partes) != 2 or partes[0].lower() != self.CLAVE.lower().encode():
            return None
        try:
            puente = Puente.por_token(partes[1].decode("ascii"))
        except UnicodeDecodeError:
            puente = None
        if puente is None:
            raise AuthenticationFailed("Este computador ya no está conectado a MenúFlow.")
        return AnonymousUser(), puente

    def authenticate_header(self, request):
        return self.CLAVE


class EsPuente(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, Puente)
