"""
Impresoras del restaurante (SPEC-028, sección A).

MenúFlow corre en internet y las impresoras están en el local: el servidor no
puede verlas. Por eso no imprime nada, solo deja el trabajo en una cola
(`TrabajoImpresion`). El que imprime es un programa pequeño en un computador
del restaurante, el **puente**, que pregunta por la cola cada pocos segundos.
"""

import hashlib
import secrets
from datetime import timedelta

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.crypto import salted_hmac

# Sin noticias en este tiempo, el computador se da por apagado. El puente
# saluda cada 15 s: con 40 aguanta perder un saludo sin dar una falsa alarma.
PUENTE_SE_DA_POR_CAIDO = timedelta(seconds=40)

VIDA_CODIGO = timedelta(minutes=10)
# Un código de seis números se adivina en un millón de intentos. Con diez
# intentos en total (de quien sea, no por dirección IP) la probabilidad es de
# una en cien mil, y a quien escribe mal el número le sobran.
MAX_INTENTOS_CODIGO = 10


def _huella(token):
    """
    El token del puente es aleatorio y largo (256 bits), así que basta un
    SHA-256: no hay nada que adivinar por diccionario, y permite buscarlo por
    índice en cada consulta del puente, que llega cada dos segundos.
    """
    return hashlib.sha256(token.encode()).hexdigest()


class Puente(models.Model):
    """Un computador del restaurante con el programa que imprime."""

    nombre = models.CharField(max_length=80)
    sistema = models.CharField(max_length=80, blank=True)
    # Solo la huella: quien lea la base (o una copia de respaldo) no puede
    # hacerse pasar por el computador del local.
    token_hash = models.CharField(max_length=64, unique=True)
    visto_en = models.DateTimeField(null=True, blank=True)
    # La última vez que escribieron un número en él. Con esto Ajustes se da
    # cuenta de que «ya quedó» aunque el computador ya estuviera en la lista.
    vinculado_en = models.DateTimeField(null=True, blank=True)
    # Lo que encontró en su último saludo, para escoger de una lista en vez
    # de escribir nombres: [{cola|direccion, nombre, conexion}].
    impresoras_vistas = models.JSONField(default=list, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre", "id"]

    def __str__(self):
        return self.nombre

    @property
    def conectado(self):
        return self.visto_en is not None and self.visto_en >= timezone.now() - PUENTE_SE_DA_POR_CAIDO

    def renovar_token(self):
        """Pone un token nuevo (el anterior deja de servir) y lo devuelve."""
        token = secrets.token_urlsafe(32)
        self.token_hash = _huella(token)
        return token

    @classmethod
    def por_token(cls, token):
        return cls.objects.filter(token_hash=_huella(token)).first()


class CodigoVinculacion(models.Model):
    """
    El número de seis cifras que se escribe una vez en el computador del
    local. Corto porque lo copia una persona; por eso vive diez minutos, sirve
    una sola vez y se bloquea a los pocos intentos fallidos.
    """

    codigo_hash = models.CharField(max_length=64)
    creado = models.DateTimeField(auto_now_add=True)
    vence_en = models.DateTimeField()
    intentos = models.PositiveIntegerField(default=0)
    usado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]
        verbose_name = "código de vinculación"
        verbose_name_plural = "códigos de vinculación"

    @staticmethod
    def huella(codigo):
        # Con la clave del servidor: sin ella, un millón de combinaciones se
        # revisan en un segundo y guardar la huella no protegería nada.
        return salted_hmac("impresion.codigo", codigo, algorithm="sha256").hexdigest()

    @property
    def vigente(self):
        return (
            self.usado_en is None and self.vence_en > timezone.now()
            and self.intentos < MAX_INTENTOS_CODIGO
        )


class Impresora(models.Model):
    """
    Cualquier impresora, por uno de dos caminos:

    - **red**: tiene su propia dirección y se le escribe directo (puerto 9100).
    - **sistema**: está instalada en el computador del puente. Cubre USB,
      Bluetooth y las de hoja: lo que el computador sepa imprimir.
    """

    RED = "red"
    SISTEMA = "sistema"
    CONEXIONES = [(RED, "Por red"), (SISTEMA, "Instalada en el computador")]

    ANCHOS = [(80, "Rollo de 80 mm"), (58, "Rollo de 58 mm"), (0, "Hoja carta")]
    COLUMNAS = {80: 48, 58: 32, 0: 80}

    ESCPOS = "escpos"
    TEXTO = "texto"
    LENGUAJES = [(ESCPOS, "De tiquetes (ESC/POS)"), (TEXTO, "Solo texto")]

    nombre = models.CharField(max_length=60, unique=True)
    conexion = models.CharField(max_length=10, choices=CONEXIONES, default=RED)
    direccion = models.CharField(max_length=120, blank=True)
    puerto = models.PositiveIntegerField(
        default=9100, validators=[MinValueValidator(1), MaxValueValidator(65535)])
    cola = models.CharField(
        max_length=200, blank=True, help_text="Su nombre en el computador del puente")
    ancho = models.PositiveSmallIntegerField(choices=ANCHOS, default=80)
    lenguaje = models.CharField(max_length=10, choices=LENGUAJES, default=ESCPOS)
    copias = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(5)])
    activa = models.BooleanField(default=True)

    # Vacío = nadie la imprime todavía. Quitar un computador no borra sus
    # impresoras: al conectar el reemplazo se le asignan (ver `vinculacion`).
    puente = models.ForeignKey(
        Puente, on_delete=models.SET_NULL, related_name="impresoras", null=True, blank=True)

    # Cómo le fue la última vez. `probada_en` vacío = nunca ha impreso nada.
    probada_en = models.DateTimeField(null=True, blank=True)
    ultimo_error = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    @property
    def columnas(self):
        return self.COLUMNAS.get(self.ancho, 48)

    @property
    def conectada(self):
        """Hay un computador encendido que le puede imprimir ahora."""
        return self.activa and self.puente is not None and self.puente.conectado

    @property
    def estado(self):
        """
        El computador va primero: si está apagado, lo último que se supo de
        la impresora ya no dice nada.
        """
        if self.puente is None or not self.puente.conectado:
            return "sin_conexion"
        if self.ultimo_error:
            return "sin_conexion" if self.ultimo_error.lower().startswith("no responde") else "error"
        return "lista" if self.probada_en else "sin_probar"


class DestinoCaja(models.Model):
    """
    La impresora de caja y qué papeles salen solos en ella. Una sola fila: la
    caja es un lugar del restaurante, no una lista.

    Los interruptores deciden solo lo AUTOMÁTICO; con el botón «Imprimir»
    siempre se puede. Vienen encendidos porque sin impresora escogida no hacen
    nada, y al escogerla lo esperado es que empiece a imprimir.
    """

    impresora = models.ForeignKey(
        Impresora, on_delete=models.SET_NULL, related_name="+", null=True, blank=True)
    cuenta = models.BooleanField(default=True)
    recibo = models.BooleanField(default=True)
    domicilio = models.BooleanField(default=True)
    cierre_turno = models.BooleanField(default=True)

    PAPELES = ("cuenta", "recibo", "domicilio", "cierre_turno")

    class Meta:
        verbose_name = "impresora de caja"
        verbose_name_plural = "impresora de caja"

    @classmethod
    def actual(cls):
        fila = cls.objects.select_related("impresora__puente").filter(pk=1).first()
        return fila or cls.objects.get_or_create(pk=1)[0]


class TrabajoImpresion(models.Model):
    """
    Un papel por imprimir. Guarda el contenido YA armado pero sin formato de
    impresora (ver `documento`): el formato se decide al entregarlo, así un
    trabajo que falló en la de 80 mm se puede mandar a la de 58.
    """

    COMANDA = "comanda"
    CAMBIO = "cambio"
    ANULADO = "anulado"
    CUENTA = "cuenta"
    RECIBO = "recibo"
    DOMICILIO = "domicilio"
    CIERRE_TURNO = "cierre_turno"
    PRUEBA = "prueba"
    PAPELES = [
        (COMANDA, "Comanda"), (CAMBIO, "Cambio en un pedido"), (ANULADO, "Plato anulado"),
        (CUENTA, "Cuenta"), (RECIBO, "Recibo"), (DOMICILIO, "Domicilio"),
        (CIERRE_TURNO, "Cierre de turno"), (PRUEBA, "Prueba"),
    ]
    DE_COCINA = (COMANDA, CAMBIO, ANULADO)

    PENDIENTE = "pendiente"
    TOMADO = "tomado"          # lo tiene el puente, sin respuesta todavía
    IMPRESO = "impreso"
    FALLIDO = "fallido"
    DESCARTADO = "descartado"
    ESTADOS = [
        (PENDIENTE, "Pendiente"), (TOMADO, "Imprimiendo"), (IMPRESO, "Impreso"),
        (FALLIDO, "Fallido"), (DESCARTADO, "Descartado"),
    ]
    EN_COLA = (PENDIENTE, TOMADO)

    # SET_NULL: borrar una impresora no debe perder el papel que falló en
    # ella; se reintenta en otra.
    impresora = models.ForeignKey(
        Impresora, on_delete=models.SET_NULL, related_name="trabajos", null=True, blank=True)
    papel = models.CharField(max_length=14, choices=PAPELES)
    # Qué se imprime: id de la comanda, cuenta, pedido (domicilio) o turno.
    objeto_id = models.PositiveBigIntegerField(null=True, blank=True)
    # Solo los papeles de cocina. Es lo que deja saber si una comanda ya está
    # en papel o si tiene que volver a la pantalla.
    comanda = models.ForeignKey(
        "estaciones.Comanda", on_delete=models.CASCADE, related_name="trabajos_impresion",
        null=True, blank=True)

    # Nombre único de lo que sale SOLO («comanda:15»). Es la base, y no una
    # comprobación en el código, la que impide que una comanda salga dos
    # veces. Vacío en lo que se pide a mano, que sí se puede repetir.
    clave = models.CharField(max_length=60, unique=True, null=True, blank=True)
    titulo = models.CharField(max_length=120, blank=True)
    contenido = models.JSONField(default=list, blank=True)
    copia = models.BooleanField(default=False)

    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    intentos = models.PositiveSmallIntegerField(default=0)
    # Sube con cada «Reintentar» a mano. El puente recuerda lo que ya imprimió
    # para no repetirlo si se cayó antes de avisar; con la tanda distingue eso
    # de una persona pidiendo que salga otra vez.
    tanda = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)

    creado = models.DateTimeField(auto_now_add=True)
    # Desde cuándo espera; `reintentar` lo pone en ahora. De aquí se cuenta
    # si ya está muy viejo para salir solo.
    en_cola_desde = models.DateTimeField(default=timezone.now)
    no_antes_de = models.DateTimeField(null=True, blank=True)
    tomado_en = models.DateTimeField(null=True, blank=True)
    terminado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "trabajo de impresión"
        verbose_name_plural = "trabajos de impresión"
        indexes = [
            models.Index(fields=["impresora", "estado"]),
            models.Index(fields=["papel", "objeto_id"]),
        ]

    def __str__(self):
        return f"{self.get_papel_display()} #{self.objeto_id or self.id} ({self.get_estado_display()})"
