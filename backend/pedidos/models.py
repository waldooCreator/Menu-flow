from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from menu.models import Plato


def _codigo_mesa_default():
    # Opaco a propósito (SPEC-001): nunca "1", "2", "3", para que no se
    # pueda adivinar ni enumerar mesas ajenas.
    return get_random_string(8).lower()


class Zona(models.Model):
    """
    Una parte del salón: «Primer piso», «Terraza»… (SPEC-027).

    Existe para que el trabajador vea en una sola pantalla todo el local
    agrupado como lo recorre a pie, no una lista alfabética de mesas. Igual
    que una mesa, una zona con mesas no se borra (PROTECT): se desactiva.
    """

    nombre = models.CharField(max_length=40, unique=True)
    # Lugar en la pantalla del salón. Se reordena desde el panel; no se usa
    # el id porque el orden en que se crearon no es el orden del recorrido.
    orden = models.IntegerField(default=0)
    activa = models.BooleanField(default=True)

    NOMBRE_POR_DEFECTO = "Salón principal"

    class Meta:
        ordering = ["orden", "nombre"]

    def __str__(self):
        return self.nombre


def zona_por_defecto():
    """
    La zona de una mesa creada sin decir cuál: la primera activa o, si no hay
    ninguna, «Salón principal». Así crear una mesa (comando de siembra, panel
    viejo, pruebas) nunca falla por no conocer las zonas.
    """
    zona = Zona.objects.filter(activa=True).order_by("orden", "id").first()
    if zona is None:
        zona, _ = Zona.objects.get_or_create(nombre=Zona.NOMBRE_POR_DEFECTO)
    return zona.pk


class Mesa(models.Model):
    """
    Mesa fisica del salon. El estado de ocupacion (SPEC-012) es un dato
    GUARDADO, no derivado de los pedidos: si se dedujera, "liberar" tendria
    que ir a cerrar pedidos, y ahi es donde el sistema se trabaria. La regla
    de oro de SPEC-012 es que el mesero manda y el sistema nunca espera.
    """

    LIBRE = "libre"
    APARTADA = "apartada"      # sentados, sin pedido todavia
    OCUPADA = "ocupada"        # con pedido enviado a cocina

    ESTADOS = [
        (LIBRE, "Libre"),
        (APARTADA, "Apartada"),
        (OCUPADA, "Ocupada"),
    ]

    nombre = models.CharField(max_length=40, help_text='p.ej. "Mesa 12"')
    codigo = models.SlugField(max_length=20, unique=True, default=_codigo_mesa_default)
    activa = models.BooleanField(default=True)

    estado = models.CharField(max_length=12, choices=ESTADOS, default=LIBRE)
    # Cuando cambio el estado. Sirve para el tiempo transcurrido en el salon
    # y, mas adelante, para la rotacion de mesas (SPEC-008).
    estado_desde = models.DateTimeField(null=True, blank=True)

    # Dónde queda y en qué puesto dentro de esa zona (SPEC-027). PROTECT: una
    # zona con mesas no se puede borrar, solo desactivar.
    zona = models.ForeignKey(
        Zona, on_delete=models.PROTECT, related_name="mesas", default=zona_por_defecto,
    )
    orden = models.IntegerField(default=0)

    # El mesero de ESTA visita (SPEC-028, D). Es lo que hace que el cliente
    # llame siempre a la misma persona y no a quien pase. Se liga con lo
    # primero que ocurra (`pedidos.mesero_mesa.ligar_mesa`) y se suelta al
    # liberar la mesa, al cobrarla o cuando esa persona cierra su turno.
    mesero = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="mesas_a_cargo",
        null=True, blank=True,
    )
    # Si el cliente puede mandar pedidos directo a cocina desde esta mesa
    # (SPEC-028, C). Lo enciende un mesero que está viendo a la gente sentada:
    # esa es la garantía que reemplaza a la confirmación (ADR-002). Por eso no
    # sobrevive a la visita: el QR de la mesa es fijo y una foto serviría para
    # pedir desde afuera.
    pedido_habilitado = models.BooleanField(default=False)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre

    def cambiar_estado(self, nuevo):
        """
        Unico camino para mover el estado. No valida transiciones a
        proposito: el mesero puede pasar de cualquier estado a cualquier
        otro (SPEC-012, "el mesero manda"). Lo que si hace es sellar cuando.

        Dejarla LIBRE termina la visita (SPEC-028): los que lleguen despues
        no heredan ni el mesero ni el permiso de pedir de los anteriores.
        """
        self.estado = nuevo
        self.estado_desde = timezone.now()
        with transaction.atomic():
            self.save(update_fields=["estado", "estado_desde"])
            if nuevo == self.LIBRE:
                self.terminar_visita()
                self.cerrar_llamados()

    def terminar_visita(self):
        """
        Suelta al mesero, cierra el pedido directo y mata los pases de los
        celulares (SPEC-029). No toca el estado.
        """
        self.mesero = None
        self.pedido_habilitado = False
        self.save(update_fields=["mesero", "pedido_habilitado"])
        self.visitas.filter(cerrada_en__isnull=True).update(cerrada_en=timezone.now())
        # Y ninguna de antes se puede reabrir con «Deshacer»: si la habían
        # liberado por error y después se cobró, ya no hay a qué volver.
        self.visitas.filter(al_liberar__isnull=False).update(al_liberar=None)

    def cerrar_llamados(self, por=None, **filtros):
        """
        Da por atendidos los llamados vivos de la mesa. Sin esto, uno que
        nadie marcó seguiría sonando en los teléfonos después de que la gente
        se fue: el aviso se repite hasta que alguien responde.
        """
        return self.llamados.filter(estado__in=Llamado.VIVOS, **filtros).update(
            estado=Llamado.ATENDIDO, atendido_por=por, atendido_en=timezone.now(),
        )


class Pedido(models.Model):
    PENDIENTE = "pendiente"
    EN_PREPARACION = "en_preparacion"
    LISTO = "listo"
    ENTREGADO = "entregado"
    ANULADO = "anulado"

    ESTADOS = [
        (PENDIENTE, "Pendiente"),
        (EN_PREPARACION, "En preparación"),
        (LISTO, "Listo"),
        (ENTREGADO, "Entregado"),
        (ANULADO, "Anulado"),
    ]

    # Opcional desde 2026-08-26 (SPEC-002): un domicilio NO tiene mesa. Antes
    # se anclaba en una mesa virtual "Domicilio", que con el salon (SPEC-012)
    # apareceria como una mesa mas que alguien tendria que liberar. Sin mesa,
    # el domicilio no toca el salon POR CONSTRUCCION, no por un filtro que
    # alguien pueda olvidar.
    mesa = models.ForeignKey(
        Mesa, on_delete=models.PROTECT, related_name="pedidos", null=True, blank=True,
    )
    es_domicilio = models.BooleanField(
        default=False,
        help_text="Pedido a distancia: sin mesa. La direccion vive en el chat de WhatsApp (SPEC-002)",
    )
    # A que cuenta pertenece (SPEC-013). Una visita tiene MUCHOS pedidos y
    # UNA cuenta: es lo que permite responder "cuanto va la Mesa 5".
    # Opcional solo por los pedidos anteriores a esta spec.
    cuenta = models.ForeignKey(
        "ventas.Cuenta", on_delete=models.PROTECT, related_name="pedidos",
        null=True, blank=True,
    )
    mesero = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pedidos_confirmados",
        help_text="Quien confirmó el pedido (ADR-002): toda venta queda amarrada a un usuario real",
    )
    nombre_cliente = models.CharField(max_length=80, blank=True)

    # Deriva de un hash del texto firmado del QR — anti-duplicado sin
    # necesidad de un campo aleatorio aparte en el payload (SPEC-002).
    codigo_qr = models.CharField(max_length=16, unique=True)

    # Largo porque en un pedido de la mesa van los de todas las personas
    # (SPEC-029); el de cada una sigue teniendo tope de 200.
    comentario = models.CharField(max_length=2000, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default=PENDIENTE)
    motivo_anulacion = models.CharField(max_length=200, blank=True)

    creado = models.DateTimeField(auto_now_add=True)

    # Quien entrego y cuando (SPEC-012). Se registra porque entregar dejo de
    # ser exclusivo de quien tomo el pedido: en un domicilio, quien recibe al
    # domiciliario rara vez es el mismo.
    entregado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="pedidos_entregados", null=True, blank=True,
    )
    entregado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]

    @property
    def destino(self):
        """
        A dónde va este pedido, SIEMPRE como texto (SPEC-011).

        Antes la estación lo deducía caminando hasta `pedido.mesa.nombre` al
        momento de pintar, y eso fallaba de dos formas: un domicilio no tiene
        mesa (el campo desaparecía del JSON y la tarjeta salía en blanco), y
        una mesa liberada seguía mostrando su nombre aunque ya hubiera otra
        gente sentada ahí.
        """
        if self.es_domicilio:
            return "Domicilio"
        return self.mesa.nombre if self.mesa else "Sin mesa"

    def __str__(self):
        return f"Pedido #{self.id} — {self.destino}"


class DetallePedido(models.Model):
    """
    Precio y nombre CONGELADOS al momento de la venta (regla 1 de
    SPEC-008): si el menú cambia después, este renglón no se altera.
    """

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="detalles")
    plato = models.ForeignKey(Plato, on_delete=models.PROTECT, related_name="+")
    nombre_congelado = models.CharField(max_length=140)
    precio_congelado = models.PositiveIntegerField()
    cantidad = models.PositiveIntegerField()
    observacion = models.CharField(max_length=200, blank=True)

    # Lo que incluía la promoción al venderla: [[cantidad, nombre], ...]
    # (SPEC-023). Congelado por la misma razón que el nombre y el precio: si
    # mañana cambian el postre del combo, el pedido de hoy sigue diciendo lo
    # que se vendió hoy. Vacío en un plato normal.
    desglose_congelado = models.JSONField(default=list, blank=True)

    # A qué comanda (estación) quedó asignado este renglón — lo asigna el
    # ruteador al confirmar (SPEC-005), no se elige a mano.
    comanda = models.ForeignKey(
        "estaciones.Comanda", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="detalles",
    )

    def __str__(self):
        return f"{self.cantidad}× {self.nombre_congelado}"


class Novedad(models.Model):
    """
    Un cambio sobre un pedido YA enviado a cocina (SPEC-011).

    **De solo inserción. Nunca se actualiza ni se borra** (ADR-007). Editar
    con un UPDATE sobre `DetallePedido` destruiría el historial: se perdería
    para siempre que el cliente había pedido 2, y los reportes pasarían a
    decir "a qué quedó editado" en vez de "qué se vendió". Y fallaría en
    silencio — nada se rompe, solo los reportes mienten.

    `DetallePedido` sí refleja el estado actual (lo que finalmente se sirvió,
    que es la venta). La historia de cómo se llegó ahí vive aquí.

    Es además la primera pieza de la Regla 2 de SPEC-008 (auditoría de solo
    inserción), que hasta hoy no tenía ni tabla.
    """

    CAMBIO_DESTINO = "cambio_destino"
    AGREGAR_ITEM = "agregar_item"
    QUITAR_ITEM = "quitar_item"
    CAMBIAR_CANTIDAD = "cambiar_cantidad"
    CAMBIAR_OBSERVACION = "cambiar_observacion"

    TIPOS = [
        (CAMBIO_DESTINO, "Cambio de destino"),
        (AGREGAR_ITEM, "Plato agregado"),
        (QUITAR_ITEM, "Plato quitado"),
        (CAMBIAR_CANTIDAD, "Cantidad cambiada"),
        (CAMBIAR_OBSERVACION, "Observación cambiada"),
    ]

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="novedades")
    tipo = models.CharField(max_length=24, choices=TIPOS)

    # Texto listo para mostrarle a la estación: "Mesa 1 → Mesa 2".
    # Se guarda ya redactado porque describe un hecho pasado: si mañana la
    # mesa cambia de nombre, lo que ocurrió esa noche no cambia.
    descripcion = models.CharField(max_length=200)
    antes = models.CharField(max_length=140, blank=True)
    despues = models.CharField(max_length=140, blank=True)

    # A qué estación le importa. Vacío = a todas (p.ej. un cambio de destino).
    estacion = models.ForeignKey(
        "estaciones.Estacion", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="novedades",
    )

    # Constancia de que el plato ya estaba hecho o en curso cuando se cambió:
    # quitar un plato cocinado no lo descocina (SPEC-011, regla 3). Valorar
    # esa merma es trabajo de SPEC-008; aquí solo se garantiza el dato.
    comanda_estaba = models.CharField(max_length=20, blank=True)

    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="novedades",
    )
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creada"]
        verbose_name_plural = "novedades"

    def __str__(self):
        return f"#{self.pedido_id} · {self.get_tipo_display()}: {self.descripcion}"


class Notificacion(models.Model):
    """
    Avisa al mesero que una comanda suya está lista (SPEC-006). Persistida
    a propósito — no vive solo en memoria: si el mesero recarga o pierde
    conexión, el contador sigue ahí.

    Decisión (2026-08-24): una notificación POR CADA comanda lista, no una
    sola al final del pedido completo — ver Preguntas Abiertas.

    Desde SPEC-028 también avisa que una mesa habilitada «ya pidió a cocina»:
    ese aviso es del pedido entero, así que no tiene comanda.
    """

    COMANDA_LISTA = "comanda_lista"
    PEDIDO_DIRECTO = "pedido_directo"
    TIPOS = [
        (COMANDA_LISTA, "Comanda lista"),
        (PEDIDO_DIRECTO, "La mesa pidió directo a cocina"),
    ]

    tipo = models.CharField(max_length=20, choices=TIPOS, default=COMANDA_LISTA)

    mesero = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notificaciones",
    )
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="notificaciones")
    comanda = models.ForeignKey(
        "estaciones.Comanda", on_delete=models.CASCADE, related_name="notificaciones",
        null=True, blank=True,
    )
    mensaje = models.CharField(max_length=140)
    leida = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada"]

    def __str__(self):
        return self.mensaje


class Llamado(models.Model):
    """
    El cliente llamó al mesero desde su mesa (SPEC-027, sección 4).

    Persistido, no un aviso al vuelo, por la misma razón que `Notificacion`:
    si el mesero recarga o pierde señal, el llamado sigue ahí hasta que
    alguien lo atienda.
    """

    ATENCION = "atencion"
    CUENTA = "cuenta"
    MOTIVOS = [(ATENCION, "Llamar al mesero"), (CUENTA, "Pedir la cuenta")]

    PENDIENTE = "pendiente"
    # Alguien dijo «voy en camino» (SPEC-028): el cliente ya lo sabe y deja de
    # sonar, pero sigue vivo hasta «ya los atendí».
    EN_CAMINO = "en_camino"
    ATENDIDO = "atendido"
    CANCELADO = "cancelado"
    ESTADOS = [
        (PENDIENTE, "Pendiente"), (EN_CAMINO, "En camino"),
        (ATENDIDO, "Atendido"), (CANCELADO, "Cancelado"),
    ]
    VIVOS = (PENDIENTE, EN_CAMINO)

    mesa = models.ForeignKey(Mesa, on_delete=models.CASCADE, related_name="llamados")
    # El pedido abierto que decidió el destinatario, si lo había. Queda como
    # constancia de por qué le llegó a ese mesero y no a otro.
    pedido = models.ForeignKey(
        Pedido, on_delete=models.SET_NULL, related_name="llamados", null=True, blank=True,
    )
    motivo = models.CharField(max_length=10, choices=MOTIVOS, default=ATENCION)
    # A quién le suena ahora (SPEC-028: a UNO, no a todos). Vacío = no hay a
    # quién pasárselo y lo tiene caja.
    destinatario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="llamados_recibidos",
        null=True, blank=True,
    )
    estado = models.CharField(max_length=10, choices=ESTADOS, default=PENDIENTE)
    creado = models.DateTimeField(auto_now_add=True)

    # Los tres relojes del escalado (SPEC-028). Se guardan porque no hay tareas
    # de fondo: quien consulta compara contra ellos y, con la fila bloqueada,
    # decide si toca repetir el aviso o pasarlo a otro.
    asignado_en = models.DateTimeField(null=True, blank=True)
    avisado_en = models.DateTimeField(null=True, blank=True)
    # Desde cuándo está avisada caja. Vacío = no se ha avisado; sirve además
    # para no avisarle dos veces por la misma demora.
    a_caja_en = models.DateTimeField(null=True, blank=True)

    en_camino_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="llamados_en_camino",
        null=True, blank=True,
    )
    en_camino_en = models.DateTimeField(null=True, blank=True)
    atendido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="llamados_atendidos",
        null=True, blank=True,
    )
    atendido_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado"]
        indexes = [models.Index(fields=["mesa", "estado"])]

    def __str__(self):
        return f"{self.mesa} · {self.get_motivo_display()} · {self.estado}"


class AsignacionLlamado(models.Model):
    """
    A quién le ha sonado cada llamado (SPEC-028). Una fila por persona.

    Hace dos trabajos: no volver a pasarle el mismo llamado a quien ya lo dejó
    pasar, y saber quién lleva más tiempo sin recibir uno, que es el desempate
    del reparto. El `destinatario` del llamado no sirve para eso porque solo
    recuerda al último.
    """

    llamado = models.ForeignKey(Llamado, on_delete=models.CASCADE, related_name="asignaciones")
    mesero = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asignaciones_llamado",
    )
    creada = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "asignación de llamado"
        verbose_name_plural = "asignaciones de llamado"
        constraints = [
            models.UniqueConstraint(fields=["llamado", "mesero"], name="una_asignacion_por_mesero"),
        ]

    def __str__(self):
        return f"{self.llamado} → {self.mesero}"


class SuscripcionPush(models.Model):
    """
    Un teléfono (o navegador) de un trabajador que aceptó avisos Web Push
    (SPEC-027, sección 5). Una persona puede tener varias: el teléfono y la
    tableta. El `endpoint` es único porque lo emite el navegador y lo
    identifica; si se vuelve a suscribir, se actualiza en vez de duplicar.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="suscripciones_push",
    )
    endpoint = models.URLField(max_length=500, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "suscripciones push"

    def __str__(self):
        return f"{self.usuario} · {self.endpoint[:40]}…"


class Visita(models.Model):
    """
    Una visita a una mesa (SPEC-029): desde que alguien escanea su QR hasta que
    cobran, liberan la mesa o se acaba el tiempo. De ella cuelgan los pases de
    los celulares y el carrito que comparten.

    No es la cuenta: la visita empieza antes de pedir nada, y puede terminar
    sin haber pedido.
    """

    mesa = models.ForeignKey(Mesa, on_delete=models.CASCADE, related_name="visitas")
    creada = models.DateTimeField(auto_now_add=True)
    vence = models.DateTimeField()
    cerrada_en = models.DateTimeField(null=True, blank=True)

    # Sube con cada cambio del carrito. Con ella el celular sabe si lo que
    # muestra es lo último, y nadie envía algo distinto de lo que vio.
    version = models.PositiveIntegerField(default=0)
    ultimo_pedido = models.ForeignKey(
        Pedido, on_delete=models.SET_NULL, related_name="+", null=True, blank=True,
    )
    enviado_por = models.ForeignKey(
        "PaseMesa", on_delete=models.SET_NULL, related_name="+", null=True, blank=True,
    )
    enviado_en = models.DateTimeField(null=True, blank=True)

    # Cómo estaba la mesa cuando la liberaron A MANO: `{mesero, habilitada}`.
    # Es lo que «Revertir» devuelve. Vacío si la visita terminó por otra razón:
    # una que se cobró no se puede reabrir.
    al_liberar = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["mesa"], condition=models.Q(cerrada_en__isnull=True),
                name="una_visita_abierta_por_mesa",
            ),
        ]

    def __str__(self):
        return f"Visita {self.id} — {self.mesa}"

    @property
    def vigente(self):
        return self.cerrada_en is None and self.vence > timezone.now()


class PaseMesa(models.Model):
    """
    El permiso de UN celular para esta visita (SPEC-029). El cliente nunca lo
    ve. Se guarda la huella y no el token: quien lea la base no puede pedir.
    """

    visita = models.ForeignKey(Visita, on_delete=models.CASCADE, related_name="pases")
    huella = models.CharField(max_length=64, unique=True)
    # «Comensal 2». Lo recibe al agregar su primer plato y no al escanear: así
    # quien solo miró la carta no deja un hueco en la cuenta.
    numero = models.PositiveIntegerField(null=True, blank=True)
    comentario = models.CharField(max_length=200, blank=True)
    # Lo que iba de este celular en el último pedido de la mesa: `[{plato,
    # cantidad}]`. Si a él se le había quedado un cambio sin subir, con esto
    # sabe qué parte ya está en cocina y no la vuelve a pedir.
    enviado = models.JSONField(default=list, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado"]
        constraints = [
            models.UniqueConstraint(fields=["visita", "numero"], name="un_numero_por_comensal"),
        ]

    def __str__(self):
        return f"Comensal {self.numero or '—'}"


class RenglonCarrito(models.Model):
    """
    Lo que una persona quiere pedir y todavía no se ha enviado (SPEC-029). No
    lleva precio: el que vale es el del momento de enviar.
    """

    pase = models.ForeignKey(PaseMesa, on_delete=models.CASCADE, related_name="renglones")
    plato = models.ForeignKey(Plato, on_delete=models.CASCADE, related_name="+")
    cantidad = models.PositiveIntegerField()
    observaciones = models.JSONField(default=list, blank=True)   # las etiquetas rápidas
    nota = models.CharField(max_length=200, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    # Lo quitó OTRA persona. No se borra: su dueño tiene que enterarse y
    # poder devolverlo.
    quitado_por = models.ForeignKey(
        PaseMesa, on_delete=models.SET_NULL, related_name="+", null=True, blank=True,
    )
    quitado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["creado", "id"]
        constraints = [
            models.UniqueConstraint(fields=["pase", "plato"], name="un_renglon_por_plato_y_persona"),
        ]

    def __str__(self):
        return f"{self.cantidad}× {self.plato}"

    @property
    def observacion(self):
        return ", ".join([*self.observaciones, *([self.nota] if self.nota else [])])
