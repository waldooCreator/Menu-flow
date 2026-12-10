from django.db import migrations, models

# SPEC-026, etapa 4 del plan. Un grupo propio, «Realidad aumentada», con el
# interruptor general y los textos que ve el cliente en el visor 3D y en la
# mesa (decisiones D15 y D29). Esta migración no depende de la de los textos
# de la hoja de detalle: así la hoja se puede publicar sola (pregunta 17).
#
# `get_or_create` y no `update_or_create`, como en 0008: si el restaurante ya
# cambió un texto o encendió el interruptor, correr la migración no lo pisa.

GRUPO = "realidad-aumentada"

# Arranca APAGADO (pregunta 6): encenderlo antes de tener HTTPS y modelos
# publicados mostraría algo roto. Apagarlo nunca despublica nada.
INTERRUPTOR = (
    "realidad-aumentada-activa", "Realidad aumentada en el menú", "no",
    "Sí: los platos con modelo publicado muestran la insignia 3D y el visor. "
    "No: ningún cliente los ve, aunque estén publicados",
)

# clave, etiqueta, valor, ayuda
TEXTOS = [
    ("texto-insignia-3d", "Insignia de los platos en 3D", "3D",
     "Sale sobre la foto de los platos que se pueden ver en 3D"),
    ("texto-ver-en-3d", "Nombre del ícono de 3D", "Ver en 3D",
     "Lo oye el lector de pantalla y aparece al pasar el ratón sobre el ícono"),
    ("texto-ver-en-tu-mesa", "Botón para verlo en la mesa", "Ver en tu mesa",
     "Abre la cámara del celular con el plato a tamaño real"),
    ("texto-ar-preparando", "Mientras el iPhone prepara el plato", "Preparando el plato para tu mesa…",
     "Sale en el botón mientras el teléfono convierte el modelo"),
    ("texto-ar-ayuda-mesa", "Nota junto al botón de la mesa",
     "Se ve a tamaño real: para verlo de cerca, acerca el celular.",
     "Explica que en la mesa el plato no se agranda"),
    # Pregunta 23: si se deja vacío, no se muestra.
    ("texto-ar-aviso-presentacion", "Nota sobre la presentación",
     "La presentación puede variar ligeramente.",
     "Sale bajo el botón de la mesa. Si se deja vacío, no se muestra"),
    ("texto-ar-instrucciones-3d", "Ayuda bajo el visor 3D", "Gíralo con un dedo y acércalo con dos.",
     "Sale bajo el plato en 3D"),
    ("texto-ar-cargando", "Mientras carga el modelo", "Cargando el plato en 3D…",
     "También lo anuncia el lector de pantalla"),
    ("texto-ar-error", "Si el modelo no carga", "No se pudo cargar el plato en 3D.",
     "Va con el botón «Reintentar»"),
    ("texto-ar-no-compatible", "Equipo sin realidad aumentada",
     "Este equipo no puede mostrar el plato en tu mesa.",
     "Sale en un PC o en un teléfono sin realidad aumentada, sobre el código QR"),
    ("texto-ar-fallo-camara", "Si la cámara no se abre",
     "No se pudo abrir la cámara. Revisa el permiso de cámara del navegador y vuelve a intentarlo.",
     "Sale cuando el teléfono tiene realidad aumentada pero la cámara no se abrió"),
    ("texto-ar-volver-a-intentar", "Botón para reintentar la cámara", "Volver a intentar",
     "Recarga la página en el mismo plato"),
    # Pregunta 21: el pedido vive solo en memoria, así que recargar lo pierde.
    ("texto-ar-aviso-recarga", "Aviso antes de recargar",
     "Para volver a intentarlo hay que recargar la página, y se perderá el pedido que no has "
     "enviado. ¿Seguir?",
     "Solo sale si hay algo en el pedido"),
    ("texto-ar-qr", "Texto bajo el código QR", "Escanea este código con tu celular para verlo en tu mesa.",
     "También es el texto alternativo del código"),
    # Pregunta 24: lo que acompaña al QR en un teléfono sin realidad aumentada.
    ("texto-ar-copiar-enlace", "Botón para copiar el enlace del plato", "Copiar enlace",
     "Solo en teléfonos sin realidad aumentada"),
    ("texto-ar-enlace-copiado", "Confirmación al copiar el enlace", "Enlace copiado",
     "Reemplaza un momento al botón"),
    ("texto-ar-abrir-en-navegador", "Nota para abrirlo en otro navegador",
     "Ábrelo en Chrome (Android) o Safari (iPhone) para verlo en tu mesa.",
     "Solo en teléfonos sin realidad aumentada"),
    ("texto-ar-salir", "Botón para salir de la cámara", "Salir",
     "En Android, dentro de la cámara"),
    ("texto-ar-alt", "Texto alternativo del visor", "Modelo 3D de",
     "Va seguido del nombre del plato; lo oye el lector de pantalla"),
]

# El interruptor va de primero en el grupo, y los textos lo siguen.
ORDEN_INICIAL = 220


def crear(apps, schema_editor):
    Parametro = apps.get_model("configuracion", "Parametro")
    clave, etiqueta, valor, ayuda = INTERRUPTOR
    Parametro.objects.get_or_create(
        clave=clave,
        defaults={"etiqueta": etiqueta, "grupo": GRUPO, "tipo": "booleano",
                  "valor": valor, "ayuda": ayuda, "orden": ORDEN_INICIAL},
    )
    for orden, (clave, etiqueta, valor, ayuda) in enumerate(TEXTOS, ORDEN_INICIAL + 1):
        Parametro.objects.get_or_create(
            clave=clave,
            defaults={"etiqueta": etiqueta, "grupo": GRUPO, "tipo": "texto",
                      "valor": valor, "ayuda": ayuda, "orden": orden},
        )


class Migration(migrations.Migration):
    dependencies = [("configuracion", "0008_textos_promo_revision")]

    operations = [
        migrations.AlterField(
            model_name="parametro",
            name="grupo",
            field=models.CharField(
                choices=[
                    ("identidad", "Identidad visual"),
                    ("hero", "Portada (hero)"),
                    ("contacto", "Contacto"),
                    ("horario", "Horario"),
                    ("galeria", "Galería del local"),
                    ("decoracion", "Decoración del menú"),
                    ("operacion", "Operación"),
                    ("cobro", "Cobro"),
                    ("realidad-aumentada", "Realidad aumentada"),
                ],
                default="identidad",
                max_length=30,
            ),
        ),
        migrations.RunPython(crear, migrations.RunPython.noop),
    ]
