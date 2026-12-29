import re

from rest_framework import serializers

from .models import DestinoCaja, Impresora, Puente, TrabajoImpresion

# Una IP o el nombre de un equipo de la red. Nada de «http://», rutas ni
# espacios: esto lo usa el puente para abrir una conexión.
DIRECCION = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")


class ImpresoraSerializer(serializers.ModelSerializer):
    estado = serializers.CharField(read_only=True)
    puente = serializers.PrimaryKeyRelatedField(
        queryset=Puente.objects.all(), required=False, allow_null=True)

    class Meta:
        model = Impresora
        fields = [
            "id", "nombre", "conexion", "direccion", "puerto", "cola", "ancho", "lenguaje",
            "copias", "activa", "puente", "estado", "ultimo_error",
        ]
        read_only_fields = ["ultimo_error"]

    # Lo que cambia a dónde se imprime: lo que se sabía de la impresora vieja
    # ya no dice nada de la nueva.
    DE_CONEXION = ("conexion", "direccion", "puerto", "cola", "ancho", "lenguaje", "puente")

    def validate_nombre(self, valor):
        otras = Impresora.objects.filter(nombre__iexact=valor.strip())
        if self.instance is not None:
            otras = otras.exclude(pk=self.instance.pk)
        if otras.exists():
            raise serializers.ValidationError(f"Ya hay una impresora llamada «{valor.strip()}».")
        return valor.strip()

    def validate(self, datos):
        def queda(campo):
            return datos.get(campo, getattr(self.instance, campo, None))

        if (queda("conexion") or Impresora.RED) == Impresora.RED:
            direccion = (queda("direccion") or "").strip()
            if not direccion:
                raise serializers.ValidationError(
                    {"direccion": "Escriba la dirección de la impresora, por ejemplo 192.168.1.50."})
            if not DIRECCION.match(direccion):
                raise serializers.ValidationError(
                    {"direccion": "Esa dirección no parece correcta. Es como 192.168.1.50."})
            datos["direccion"] = direccion
        elif not (queda("cola") or "").strip():
            raise serializers.ValidationError(
                {"cola": "Escoja la impresora de la lista que encontró el computador."})

        # Una de hoja no entiende el lenguaje de las de tiquetes: imprimiría
        # páginas de símbolos. Se corrige sola en vez de devolver un error.
        if queda("ancho") == 0:
            datos["lenguaje"] = Impresora.TEXTO
        return datos

    def create(self, datos):
        # Con un solo computador no hay nada que preguntar.
        if datos.get("puente") is None:
            puentes = list(Puente.objects.all()[:2])
            if len(puentes) == 1:
                datos["puente"] = puentes[0]
        return super().create(datos)

    def update(self, impresora, datos):
        if any(c in datos and datos[c] != getattr(impresora, c) for c in self.DE_CONEXION):
            impresora.probada_en = None
            impresora.ultimo_error = ""
        return super().update(impresora, datos)


class PuenteSerializer(serializers.ModelSerializer):
    conectado = serializers.BooleanField(read_only=True)

    class Meta:
        model = Puente
        fields = ["id", "nombre", "sistema", "visto_en", "vinculado_en", "conectado", "impresoras_vistas"]


class TrabajoSerializer(serializers.ModelSerializer):
    papel_nombre = serializers.CharField(source="get_papel_display", read_only=True)
    impresora_nombre = serializers.CharField(source="impresora.nombre", read_only=True, default=None)

    class Meta:
        model = TrabajoImpresion
        fields = [
            "id", "papel", "papel_nombre", "titulo", "objeto_id", "impresora", "impresora_nombre",
            "estado", "intentos", "error", "copia", "creado", "terminado_en",
        ]


class LugarEstacionSerializer(serializers.Serializer):
    """Lo que se cambia de una estación desde Impresoras. Sin crear ni borrar."""

    impresora = serializers.PrimaryKeyRelatedField(
        queryset=Impresora.objects.all(), required=False, allow_null=True)
    usa_pantalla = serializers.BooleanField(required=False)

    def validate(self, datos):
        impresora = datos.get("impresora", self.instance.impresora)
        if impresora is None:
            if datos.get("usa_pantalla") is False:
                raise serializers.ValidationError({
                    "usa_pantalla": "Sin impresora, esta estación necesita la pantalla para ver los pedidos."})
            # Le quitaron la impresora a una que iba solo con papel: vuelve a
            # la pantalla sola. Sin ninguna de las dos no vería los pedidos.
            datos["usa_pantalla"] = True
        return datos

    def update(self, estacion, datos):
        for campo, valor in datos.items():
            setattr(estacion, campo, valor)
        estacion.save(update_fields=list(datos))
        return estacion


class PapelesCajaSerializer(serializers.Serializer):
    cuenta = serializers.BooleanField(required=False)
    recibo = serializers.BooleanField(required=False)
    domicilio = serializers.BooleanField(required=False)
    cierre_turno = serializers.BooleanField(required=False)


class LugarCajaSerializer(serializers.Serializer):
    impresora = serializers.PrimaryKeyRelatedField(
        queryset=Impresora.objects.all(), required=False, allow_null=True)
    papeles = PapelesCajaSerializer(required=False)

    def update(self, caja, datos):
        if "impresora" in datos:
            caja.impresora = datos["impresora"]
        for papel, encendido in datos.get("papeles", {}).items():
            setattr(caja, papel, encendido)
        caja.save()
        return caja


def lugar_estacion(estacion):
    return {
        "id": estacion.id, "nombre": estacion.nombre, "impresora": estacion.impresora_id,
        "usa_pantalla": estacion.usa_pantalla,
    }


def lugar_caja(caja):
    return {
        "impresora": caja.impresora_id,
        "papeles": {papel: getattr(caja, papel) for papel in DestinoCaja.PAPELES},
    }
