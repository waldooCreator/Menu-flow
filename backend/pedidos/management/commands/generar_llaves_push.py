"""
Genera el par de llaves VAPID para los avisos Web Push (SPEC-027).

    python manage.py generar_llaves_push

Imprime las líneas listas para pegar en el .env. No escribe el .env solo a
propósito: la llave privada es un secreto y cambiarla invalida todas las
suscripciones existentes (cada teléfono tendría que volver a activar avisos).
"""

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


def _b64url(datos):
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


class Command(BaseCommand):
    help = "Genera las llaves VAPID de Web Push e imprime las líneas para el .env."

    def add_arguments(self, parser):
        parser.add_argument("--correo", default="admin@terra.local",
                            help="Contacto del servidor para los servicios de push.")

    def handle(self, *args, **opciones):
        privada = ec.generate_private_key(ec.SECP256R1())
        # Formatos que esperan las dos puntas: la privada como los 32 bytes
        # crudos (pywebpush la acepta así) y la pública como punto sin
        # comprimir, que es el `applicationServerKey` del navegador.
        crudo_privada = privada.private_numbers().private_value.to_bytes(32, "big")
        crudo_publica = privada.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
        )
        self.stdout.write("# Pegar en el .env (la privada es secreta: no se versiona)")
        self.stdout.write(f"VAPID_PUBLIC_KEY={_b64url(crudo_publica)}")
        self.stdout.write(f"VAPID_PRIVATE_KEY={_b64url(crudo_privada)}")
        self.stdout.write(f"VAPID_SUBJECT=mailto:{opciones['correo']}")
