---
tipo: bitacora
fecha: 2026-10-28
tags: [realidad-aumentada, modelo-3d, investigacion, decisiones, spec-026, adr-010, adr-011]
---

# 2026-10-28 — Realidad aumentada: estudio, spec y plan

## Qué se hizo

Se estudió cómo mostrar un plato en 3D, y sobre la mesa a tamaño real, desde el menú del
cliente. Con eso se escribieron la spec, dos ADR, la nota de investigación y el plan de
implementación, y tres revisiones críticas los corrigieron antes de dejarlos en la bóveda.
**No se tocó código**: lo pidió así el autor (decisión 16).

| Parte | Qué quedó |
|---|---|
| **Estudio** | Seis informes revisados contra el código y contra fuentes de este mismo día: el menú del cliente (la hoja, las rutas, el peso del JavaScript), el servidor (`Plato`, las subidas, los permisos, los ajustes, los tipos MIME, el trabajo en segundo plano), el panel (`AdminMenu` y Configuración), las convenciones de la bóveda, la técnica de AR (model-viewer 4.4.0, Scene Viewer, WebXR, Quick Look, gltf-transform 4.5.1) y la captura de modelos, con los insumos de la Fase 2 |
| **[[SPEC-026 - Realidad Aumentada del Plato]]** | **En revisión.** La hoja de detalle para todos los platos, el visor 3D, la AR en Android y en iPhone, el QR para equipos sin AR, la insignia «3D», la subida y la optimización del modelo con medidas y reescalado, el USDZ propio, «Publicar en AR» y el interruptor general. 82 criterios con código (S, P, K, H, A, R, E) y 25 preguntas abiertas: 24 con su propuesta y una que pide datos |
| **[[SPEC-026 - Plan de implementacion]]** | Nota aparte, por su tamaño (pregunta 18). Una etapa previa opcional (Django 5.2) y 11 etapas, de la 0 a la 10, en unos 22 días. Empieza con HTTPS por `tailscale serve` y una prueba técnica con tres platos reales |
| **[[ADR-010 - Realidad aumentada en el navegador con model-viewer]]** | **Propuesta.** `<model-viewer>` 4.4.0 con `three` 0.183.2, cargado solo al pedirlo, y Android por WebXR, sin Scene Viewer por ahora |
| **[[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]** | **Propuesta.** Un script propio con la API de gltf-transform 4.5.1, un procesador en segundo plano por instancia, la tabla `Modelo3D`, sin guardar el original, la escala horneada en un archivo nuevo, y un archivo nuevo que nunca destruye al vigente |
| **[[Realidad Aumentada de Platos]]** | Qué existe en 2026, las librerías, las apps de escaneo, la guía de captura, el procesamiento, los insumos de la Fase 2, lo que no está verificado y las fuentes |
| **Revisión crítica** | Tres críticos (técnica, encaje con el código y completitud) dejaron 76 hallazgos. Cada uno se comprobó en el código, en el bundle de model-viewer 4.4.0 o en la fuente oficial antes de aplicarlo o rechazarlo (detalle abajo) |

## Lo que decidió el autor

1. **Fase 1 detallada** (subir el GLB de una app externa, guía de captura, escala real,
   optimización automática en el servidor y AR para el cliente) y **Fase 2 solo esbozada**
   (captura guiada en Administración y reconstrucción fotos → 3D, con KIRI o un servidor
   propio).
2. Los modelos salen de **platos reales escaneados**.
3. Se prueba con un **Android con Chrome, un iPhone normal, un iPhone Pro con LiDAR y el PC**.
4. **Producto real, sin prisa**: robustez antes que lo vistoso.
5. **La foto o el nombre abren una hoja de detalle** con el marco de la de promociones, en
   **todos** los platos. El «+» sigue agregando directo.
6. **Un ícono de AR arriba** cambia la foto por el visor 3D, y un botón grande **«Ver en tu
   mesa»** abre la cámara.
7. En AR, **siempre a tamaño real**: sin pellizcar para escalar.
8. En un **PC o un teléfono sin AR**: visor 3D y **un QR** a ese plato.
9. **Las medidas a la vista** (ancho × fondo × alto en cm) y **el archivo reescalado** con la
   medida real.
10. En iPhone, **el USDZ lo genera el visor**, con **uno propio opcional** como plan B.
11. **El servidor optimiza solo, con gltf-transform**. Se acepta Node en producción.
12. HTTPS de desarrollo con **`tailscale serve`**.
13. **Un interruptor general** en Configuración y **«Publicar en AR» por plato**.
14. **La insignia «3D»** en las tarjetas.
15. **Sin métricas de uso** por ahora: pendiente.
16. Esta etapa entrega **el plan, la spec y los ADR**, sin código.

## Decisiones técnicas (propuestas, por aprobar)

- **Visor:** model-viewer, con `ar-modes="webxr quick-look"`. Scene Viewer queda fuera porque
  está roto y no deja saber si el teléfono tiene ARCore (ADR-010).
- **Procesamiento:** un script propio con `readBinary`, nunca rutas, y una salida
  «conservadora» (sin Draco, meshopt, KTX2, WebP ni `unlit`; materiales PBR, normales,
  texturas ≤ 2048 y unos 50 k triángulos). Lo corre un procesador por instancia,
  `procesar_modelos_3d --esperar`, con el estado en la base (ADR-011).
- **Datos:** la tabla `menu.Modelo3D`, uno a uno con el plato. El original subido espera
  fuera de `/media` y se borra al procesarlo, con éxito o con error.
- **Escala:** un archivo nuevo, horneado y parejo. El USDZ propio se quita cuando el GLB cambia.
- **Reemplazos:** el archivo vigente no se toca hasta que el nuevo queda listo, y uno
  reemplazado se sigue sirviendo diez minutos para los menús abiertos.
- **Hoja:** `<dialog>` nativo, `?plato=<id>` en la URL, y una sola hoja para plato y promo, que
  retira `PromocionDetalle.vue`.
- **Configuración:** un grupo «Realidad aumentada», con el interruptor apagado al instalar, y
  los sí/no como interruptores que guardan al tocarlos. Una migración de textos por etapa.
- **URLs `https://` detrás de un proxy:** la variable `DJANGO_PROXY_HTTPS` activa
  `SECURE_PROXY_SSL_HEADER`.

## La revisión crítica

Los borradores pasaron por tres críticos antes de entrar a la bóveda. De los 76 hallazgos, 71
se aplicaron (19 de ellos con otra corrección que la propuesta) y 5 se aplicaron solo en parte,
con la otra parte rechazada porque la verificación la contradijo. Lo más importante que cambió:

- **El iPhone habría mostrado platos vacíos.** El perfil de salida conservaba
  `KHR_materials_unlit`, y el exportador a USDZ omite esas mallas; tampoco había normales para
  las mallas que no las traen. Ahora el pipeline pasa `unlit` y specular-glossiness a PBR y
  genera las normales que falten.
- **Un menú abierto se habría quedado con direcciones muertas.** El refresco de 60 s no copiaba
  el modelo, y el archivo viejo se borraba al reescalar. Ahora el refresco lo copia, y un
  archivo reemplazado se sirve diez minutos más.
- **Subir un archivo nuevo borraba el vigente antes de procesar el nuevo**, sin forma de volver
  atrás (el original no se guarda). Ahora el vigente sigue hasta que el nuevo quede listo.
- **La spec se contradecía** sobre qué ve el cliente durante un reescalado. La regla es una:
  interruptor, «Publicar en AR» y un archivo vigente.
- **El candado común del VPS no se podía crear** con `ProtectSystem=strict`, y el «sin red» y
  el tope de memoria no se aplicaban. Ahora van en la unidad de systemd y en tmpfiles.d.
- **Varias pruebas no probaban lo que decían**: el procesador falso recibía una opción de Node,
  el almacén privado ignoraba `override_settings`, `node --test pruebas/` falla en Node 24, la
  prueba de los tipos MIME pasaba sola en Fedora y la de los decodificadores no podía fallar.
- **Se agregaron** el aviso de cámara en Android (model-viewer bloquea WebXR toda la visita
  tras un fallo), la detección de AR sin carrera, la hoja con el teléfono en horizontal, la caja
  medida en el panel, el latido del procesador y 20 criterios más.

Lo que se rechazó, con la razón:

- Que en iOS 13 a 15.0 el tamaño fijo funcionara con el USDZ generado: WebKit 226265 muestra que
  ahí el parámetro se ignoraba.
- Un error 411 para subidas sin `Content-Length`: Django lee entonces un cuerpo vacío
  (`LimitedStream` de 0 bytes) y la subida ya termina en 400.
- Que `mimetypes.init(files=[])` borre lo registrado: reutiliza la tabla. Sí era cierto que la
  prueba no aislaba la tabla del sistema, y se cambió.
- Que la región «Live announcements» no se pueda cambiar: el shadow root es abierto.
- Calcular aparte si el equipo tiene AR: copiaría reglas internas de model-viewer, como su
  bloqueo tras un fallo. Se observa su propia decisión.

## Lecciones

> [!bug] SPEC-023 afirmaba un detalle de plato que no existía
> «Al tocarla se abre el mismo detalle que ya tienen los platos» (`SPEC-023:168-170`). Pero un
> plato normal no tiene detalle: en su tarjeta solo funciona el «+»
> (`ClienteMenu.vue:412-420`). La frase se corrigió hoy; SPEC-026 crea la hoja.

> [!bug] Detrás de un proxy HTTPS, las fotos y los modelos saldrían con `http://`
> Django arma las URL de `/media` con `build_absolute_uri`, y no tiene
> `SECURE_PROXY_SSL_HEADER`. Lo simulamos con `Host` de Tailscale y `X-Forwarded-Proto: https`,
> y salió `http://`. La imagen se salva a medias; el GLB lo bloquearía el navegador por
> contenido mixto. Se corrige en la etapa 0 del plan.

> [!bug] Un modelo «unlit» se ve bien en el PC y sale vacío en el iPhone
> three carga `KHR_materials_unlit` como `MeshBasicMaterial`, y el exportador a USDZ de r183
> omite toda malla que no sea `MeshStandardMaterial`. Es justo el caso de la fotogrametría. La
> vista previa del administrador no lo delataría.

- **Safari en iOS no tiene WebXR**, el mismo hallazgo de ADR-005 con `BarcodeDetector`. El
  camino del iPhone es AR Quick Look con un USDZ.
- **Scene Viewer está roto desde el 2026-10-26** (issue #5210 de model-viewer, abierto). WebXR
  cubre los mismos Android con Chrome.
- **`three` no está en el frontend**, y model-viewer 4.4.0 pide `^0.183.0`: un `npm install
  three` sin versión traería la 0.186.1, que no entra en ese rango.
- **model-viewer decide la AR de forma asíncrona y sin evento**, y un fallo de WebXR la bloquea
  para toda la visita. En el iPhone, un fallo al preparar el USDZ no dispara `ar-status`.
- **El `optimize` del CLI de gltf-transform no sirve para los teléfonos** (comprime con meshopt
  por defecto), y leer por rutas resuelve las `uri` del archivo en el disco del servidor.
- **Ni nginx ni la tabla interna de Python 3.12 conocen `.glb` ni `.usdz`**. En este PC
  funcionan solo porque `/etc/mime.types` de Fedora los trae.
- **Tailscale fija `X-Forwarded-Proto: https`** en `tailscale serve` (lo dice su código). Basta
  con que Django lo lea. MagicDNS ya está activo en este PC; faltan los certificados.
- **El precio de la API de KIRI ya está confirmado** en su página oficial: USD 1 por escaneo, con
  una recarga mínima de 500 y «en pruebas». Antes solo lo decía una fuente de terceros.
- **De paso:**
  - Django 5.0.14 no tiene soporte desde abril de 2025.
  - `page_size` se ignora, y cada página trae como máximo 100 resultados.
  - En este PC, `node` es la v24.13.1 de `~/.local/bin`, pero con un `PATH` reducido sería
    `/usr/bin/node` v22.23.1.
  - La bóveda no se tocaba desde el 2026-09-16: `Inicio.md` todavía mostraba SPEC-025 como
    borrador, el costo de envío como pendiente y le faltaban dos bitácoras de ese día. Se
    corrigió hoy.

## Estado al cierre

- **SPEC-026** queda en revisión, con su plan en nota aparte. **ADR-010** y **ADR-011**, como
  propuestas. La nota de investigación es nueva.
- **No hay nada construido.** Siguiente paso: la aprobación formal de la spec. Al aprobarla
  empieza la etapa 0 (HTTPS con `tailscale serve` y la prueba técnica con modelos de muestra).

## Respuestas del autor (misma fecha, más tarde)

- **Las 25 preguntas de SPEC-026:** acepta todas las propuestas, salvo la 16.
- **Django 5.2 (pregunta 16):** sí, pero **después** de la AR, como cambio aparte y antes del
  paso a producción. Las restricciones nuevas nacen con `check=`.
- **Etapa 0:** sin sesión de cocina. Se construye y se verifica con modelos de muestra; el
  autor escanea sus platos en la fase de pruebas (etapa 9), y con eso se recalibran los
  límites.
- **Etapa 10 (producción):** fuera de esta tanda; se hace con el paso a producción.
- **Tamaño de la tanda:** unos 19 días de trabajo de una persona (antes 22).
- **Pendiente del autor:** activar «HTTPS Certificates» en la consola de Tailscale; después,
  el modelo del Android y la versión de iOS de los iPhone.
- **Índices:** se pusieron al día [[Inicio]] y [[Preguntas Abiertas]], se agregó «Promoción» al
  [[Glosario]] (faltaba) y se corrigió la frase de [[SPEC-023 - Promociones]]. Los términos de
  la AR en el Glosario, la nota en SPEC-003, `Stack Tecnologico` y ADR-006 esperan a la
  aprobación o a la construcción: el plan lo deja escrito. `CLAUDE.md` (en la raíz) también
  quedó atrasado, y lo actualiza el autor; `CONTEXTO.md` dice que no se edite.

## Enlaces

- [[SPEC-026 - Realidad Aumentada del Plato]]
- [[SPEC-026 - Plan de implementacion]]
- [[ADR-010 - Realidad aumentada en el navegador con model-viewer]]
- [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]
- [[Realidad Aumentada de Platos]]
- [[Inicio]]
