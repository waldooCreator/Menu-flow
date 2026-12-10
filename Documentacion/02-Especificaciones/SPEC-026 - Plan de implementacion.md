---
tipo: plan
spec: SPEC-026
estado: aprobada
actualizado: 2026-10-28
tags: [realidad-aumentada, modelo-3d, plan-de-implementacion, spec-026]
---

# SPEC-026 — Plan de implementación

> [!info] Qué es esta nota
> El plan de [[SPEC-026 - Realidad Aumentada del Plato]]. Va en nota aparte por su tamaño
> (pregunta 18 de la spec): la spec solo trae el resumen. Si el autor prefiere tenerlo dentro,
> se pega como sección «Plan de implementación» entre «Dependencias» y «Preguntas abiertas»,
> como en SPEC-023 y SPEC-024 (de SPEC-016 a SPEC-022 iba antes de «Dependencias»), y cada
> encabezado baja un nivel.
>
> Las rutas son relativas a la raíz del repositorio. Una cita `ruta:línea` es el punto de
> enganche en el código del 2026-10-28. Los números de pregunta son los de la spec. **No se
> construye nada hasta que la spec esté Aprobada.**

## Resumen

Se construye la **Fase 1 de la AR** (decisión 1): el administrador sube el GLB que sacó de
una app de escaneo, el servidor lo revisa y lo optimiza solo, el administrador corrige la
medida si hace falta y lo publica, y el cliente lo ve en 3D y sobre su mesa a tamaño real.

- **Cliente.** Una hoja de detalle común para platos y promociones, sobre `<dialog>`, con
  dirección propia (`?plato=<id>`). Desde ella, el visor `<model-viewer>` 4.4.0, que se
  descarga solo al pedirlo. AR en Android por WebXR y en iPhone por AR Quick Look
  ([[ADR-010 - Realidad aumentada en el navegador con model-viewer]]). En un PC, o en un
  teléfono sin AR, un QR.
- **Servidor.** Una tabla nueva, `menu.Modelo3D`, y un procesador en segundo plano por
  instancia (`manage.py procesar_modelos_3d --esperar`). El procesador corre un script
  propio de Node con gltf-transform 4.5.1
  ([[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]). La escala
  real queda horneada en el archivo. Un archivo nuevo nunca destruye al vigente antes de
  estar listo, y uno reemplazado se sigue sirviendo diez minutos.
- **Panel.** Una tarjeta en la ficha del plato con subida, estado, vista previa con la caja
  medida, medidas, corrección, USDZ propio, «Publicar en AR» y la guía de captura. Además,
  un interruptor general en Configuración.
- **Entorno.** HTTPS de desarrollo con `tailscale serve` y una **prueba técnica con modelos
  de muestra** antes de la etapa 1. Los límites se recalibran con los escaneos reales del
  autor en la etapa 9 *(cambiado el 2026-10-28)*.

**Tamaño:** unos 19 días de trabajo de una persona en las etapas 0 a 9. El 2026-10-28 el
autor sacó de esta tanda la etapa 10 (producción, con el paso a producción) y Django 5.2
(después de esta spec, pregunta 16). La hoja de detalle (etapa 5) no depende de la AR y
puede salir antes (pregunta 17). Dependencias externas: los platos que escanea el autor
(etapa 9) y un Android que esté en la lista de ARCore (pregunta 25).

## Las 16 decisiones del autor y dónde se cumplen

| # | Decisión (resumida) | Dónde se cumple | Criterios |
|---|---|---|---|
| 1 | Fase 1 detallada (subir GLB, guía, escala real, optimización en el servidor, AR) y Fase 2 esbozada | Etapas 0 a 10; [[#Fase 2 — esbozo]] | S7, S9, P8, A3, A4, A5 |
| 2 | Modelos de platos reales escaneados | Etapa 0 (prueba con platos reales); guía de la etapa 7; spec §10 | P8, A5 |
| 3 | Android Chrome, iPhone, iPhone Pro LiDAR y PC | Etapa 9 y [[#Plan de pruebas en dispositivos]] | A2–A7, P11 |
| 4 | Producto real: robustez antes que vistosidad | Etapas 1, 2, 3 y 10; ADR-011; [[#Riesgos]] | S2–S6, S12–S15, S21, S23–S25, R3, R4 |
| 5 | Foto o nombre abre la hoja con el marco de las promos; «+» directo; todos los platos | Etapa 5; spec §1 | H1–H3, H10, H12, H14 |
| 6 | Ícono de AR arriba; foto → visor 3D (girar, pellizcar); botón grande «Ver en tu mesa» | Etapas 5 y 6; spec §2 | A1–A4, A13 |
| 7 | Siempre a tamaño real; sin escalar en AR | Etapa 6 (`ar-scale="fixed"`, iOS ≥ 15.5) y etapa 2 (escala en el archivo); spec §3 | A5, A6, A16 |
| 8 | PC o sin AR: visor 3D y QR a ese plato | Etapa 8; spec §4 | A7, A8, A17 |
| 9 | Mostrar ancho × fondo × alto en cm; reescalar el archivo con la medida real | Etapas 2, 3 y 7; spec §7 | S8, S9, P3, P4, P13, A5 |
| 10 | USDZ generado por el visor y USDZ propio opcional | Etapas 3, 6 y 7; spec §8 | S10, S11, A9, P12 |
| 11 | Optimización automática en el servidor con gltf-transform (Node en producción) | Etapas 2 y 10; ADR-011 | S7, S25, R3 |
| 12 | HTTPS de desarrollo con `tailscale serve` | Etapa 0 | E1 |
| 13 | Interruptor general y «Publicar en AR» por plato | Etapas 3, 4 y 7; spec §9 y §11 | S12, S16, S22, K1, P5, P6, A14 |
| 14 | Insignia «3D» en las tarjetas con AR publicado | Etapa 8; spec §5 | A12 |
| 15 | Sin métricas por ahora | [[#Pendientes (fuera de la Fase 1)\|Pendientes]]; spec, fuera de alcance | — |
| 16 | Entrega: plan, spec y ADR; sin código | Esta nota, la spec y los ADR; bitácora del 2026-10-28 | — |

## Decisiones de diseño de este plan (no las tomó el autor)

Son propuestas. Las que cambian comportamiento visible están también en las preguntas
abiertas de la spec.

| # | Decisión | Por qué | Dónde |
|---|---|---|---|
| D1 | **Tabla aparte `Modelo3D`**, 1:1 con `Plato`, en vez de columnas en `Plato` | El procesador no toca la fila de `Plato` que bloquean ventas y cocina (`select_for_update`, `backend/menu/views.py:158`). La cola es una tabla chica y se borra con el plato. `Plato` ya carga columnas sin uso ([[ADR-009 - La promocion es un tipo de plato]]) | ADR-011, etapa 1 |
| D2 | **Procesador en segundo plano, uno por instancia**, con el estado en la base. Sin Celery y sin lanzar procesos desde Django | Un trabajo de 10–90 s dentro de la petición ocupa un worker en pleno servicio, y se corta si el celular bloquea la pantalla. Un proceso aparte sobrevive a los reinicios, y en producción su servicio lo limita en memoria y en red | ADR-011, etapa 2 |
| D3 | **Script propio** con la API de gltf-transform 4.5.1, no su CLI | El `optimize` del CLI comprime con meshopt y activa instancing por defecto, y eso no sirve para los visores de los teléfonos. `readBinary` rechaza los archivos externos | ADR-011, etapa 2 |
| D4 | **GLB de salida conservador**: sin Draco, meshopt, cuantización, KTX2, WebP ni `KHR_materials_unlit`; materiales PBR; `NORMAL` en toda primitiva; JPEG o PNG ≤ 2048 px; ≤ 50 k triángulos; sin colores de vértice | Es lo que sirve a la vez en WebXR y en AR Quick Look con el USDZ generado, sin CDN. El exportador a USDZ omite las mallas que no son `MeshStandardMaterial` (lo que da `unlit`) y escribe normales en cero si faltan: en el iPhone el plato saldría vacío o con la luz rota | ADR-011 |
| D5 | **El original no se guarda.** Espera en `backend/privado/` (fuera de `/media`) y se borra al procesarlo, con éxito o con error | Respaldo liviano, nada crudo queda público, y el reescalado no lo necesita | ADR-011, pregunta 4 |
| D6 | **Reescalar genera un archivo nuevo** desde el optimizado: escala pareja, horneada en los vértices, sin volver a comprimir texturas | No pierde calidad, cualquier visor la respeta, y el nombre nuevo invalida la caché solo | Etapa 2 |
| D7 | **El USDZ propio se quita** cuando un GLB nuevo o reescalado queda listo | Si no, el iPhone podría mostrar otro tamaño (decisión 7) | Spec §8, pregunta 20 |
| D8 | **Reescalar no despublica; un archivo nuevo sí, al quedar listo** | Cumple la decisión 13 (revisar antes de mostrar) sin dejar el plato sin AR por una corrección de medida | Spec §9, pregunta 19 |
| D9 | **`ar-modes="webxr quick-look"`**, sin Scene Viewer | Scene Viewer está roto ahora (#5210), no deja saber si hay ARCore (y la decisión 8 pide QR sin AR) y descarga el modelo dos veces | ADR-010, pregunta 12 |
| D10 | **iOS anterior a 15.5 cuenta como «sin AR», salvo con USDZ propio** | Con el USDZ generado (una URL `blob:`), Quick Look ignora el tamaño fijo hasta la 15.0 (WebKit 226265) y no abre el modelo de la 15.1 a la 15.4 (WebKit 236069). Con un USDZ servido por `https://`, el parámetro sí funcionaba | Etapa 6 |
| D11 | **`?plato=<id>` en la URL** (más `&vista=3d` desde el QR), sin rutas nuevas y sin `#` | Da el botón atrás y el enlace del QR. El `#` choca con el respaldo de Scene Viewer | Etapa 5 |
| D12 | **`HojaDetalle.vue` sobre `<dialog>` nativo** y `PlatoDetalle.vue` para plato y promo. Se retira `PromocionDetalle.vue` | `showModal()` da foco contenido, Escape, fondo inerte y capa superior sin código frágil. Una sola hoja, porque la promo es un plato (ADR-009). Escucha también `close`, porque el navegador puede cerrar el diálogo por su cuenta | Etapa 5 |
| D13 | **La foto es un botón fuera del orden de tabulación; el nombre, el botón accesible**, dentro de su `<h3>`; el «+» queda como hermano y lleva el nombre del plato | Un solo control por plato para el lector y el teclado, sin perder el encabezado ni botones dentro de otros | Etapa 5 |
| D14 | **El formulario del panel se cierra solo si el puntero empezó y terminó en el fondo** | Girar el visor y soltar fuera del panel lo cerraba (`frontend/src/views/admin/AdminMenu.vue:573`) | Etapa 7 |
| D15 | **Grupo «Realidad aumentada»** en Configuración, con el interruptor **apagado** al instalar | Todo lo de la AR en un sitio. Encenderlo sin HTTPS mostraría algo roto | Etapa 4, preguntas 6 y 7 |
| D16 | **Los sí/no se muestran con `Interruptor.vue`** y se guardan al tocarlos | La decisión 13 dice «interruptor», y estaba pendiente (`Documentacion/00-Inicio/Inicio.md:28`) | Etapa 4, pregunta 8 |
| D17 | **La guía de captura vive en el código**, con el contenido que fija la spec (§10) y los límites leídos del servidor | Es una ayuda de uso, no un dato del negocio, y se actualiza una vez para todos | Etapa 7, pregunta 9 |
| D18 | **Los límites técnicos van en el `.env`**, no en el panel | Deben coincidir con nginx: el administrador no debe poder pasarse del servidor | Etapa 1 |
| D19 | **`DJANGO_PROXY_HTTPS` activa `SECURE_PROXY_SSL_HEADER`**, en vez de pasar a URLs relativas | Arregla de una vez la foto, las imágenes de configuración y el modelo. `tailscale serve` fija `X-Forwarded-Proto: https` (verificado en su código, `ipn/ipnlocal/serve.go`), igual que hará nginx | Etapa 0 |
| D20 | **Pruebas:** Python con un procesador falso, `node --test` con patrón para el script, y un recorrido Playwright fuera del producto, con su propio `requirements.txt` | Las pruebas de Django no necesitan Node, y no se abre una suite de frontend sin aprobarla | Etapas 1 a 9, pregunta 15 |
| D21 | **Etapas reordenadas:** la configuración va antes que el cliente y el panel, y el visor antes que el panel | La API, el panel y el cliente leen el interruptor, y la vista previa del panel usa el mismo visor | [[#Dependencias entre etapas y estimación\|Dependencias]] |
| D22 | **Códigos en los criterios** (S1, P1…) | Para seguir cada decisión hasta su criterio. Precedente: los códigos B1… de SPEC-022 | Spec |
| D23 | **Un archivo nuevo no destruye al vigente.** La subida solo encola; el vigente se cambia cuando el nuevo queda listo, y si falla, queda como estaba | El original no se guarda (D5): borrar el vigente al subir dejaría el plato sin modelo si el nuevo falla | Etapas 2 y 3 |
| D24 | **Tiempo de gracia:** un archivo reemplazado o reescalado pasa a «retirados» y se sigue sirviendo 10 minutos; lo borra el procesador. El menú abierto vuelve a leer `modelo_3d` en cada refresco | Un cliente con el menú abierto conserva la URL vieja hasta su siguiente refresco (60 s): sin gracia, le saldría un 404 | Etapas 2 y 6 |
| D25 | **Latido del procesador:** un archivo que el bucle toca en cada vuelta. El panel avisa si el procesamiento está detenido | Sin eso, con el servicio caído, el administrador vería «En cola» para siempre | Etapas 2, 3 y 7 |
| D26 | **Sin copiar decodificadores.** Sus direcciones apuntan a la propia instancia y no existen | El GLB servido nunca usa Draco ni KTX2 (S7), y model-viewer solo los pide cuando el modelo los usa. Si uno comprimido se colara, falla en local en vez de llamar a un CDN | Etapa 6 |
| D27 | **Si el equipo tiene AR lo dice model-viewer**, observando su ranura del botón y `canActivateAR`; no se calcula aparte | model-viewer decide el modo de forma asíncrona y sin evento. Calcularlo aparte copiaría sus reglas internas (por ejemplo, el bloqueo de WebXR tras un fallo) y podría contradecirlas | Etapa 6 |
| D28 | **Un fallo de la cámara tiene su propio aviso**, y su «Volver a intentar» recarga la página en el mismo plato | model-viewer bloquea WebXR para toda la visita después de un fallo (una variable de módulo); el aviso de «equipo sin AR» sería falso | Etapa 6 |
| D29 | **Una migración de configuración por etapa**: la de la hoja (cinco textos) y la de la AR (grupo, interruptor y sus textos) | Así la hoja se puede publicar sin desplegar nada de la AR (pregunta 17) | Etapas 4 y 5 |

## Arquitectura

### El flujo de punta a punta

```
ADMINISTRACIÓN (panel, en el teléfono o el PC)
  │ elige el .glb que exportó la app de escaneo
  │ el navegador revisa extensión y peso, y sube mostrando el % (se puede cancelar)
  ▼
POST /api/platos/<id>/modelo-3d/                    multipart · solo administrador
  │ Django: Content-Length ≤ máximo (si no, 413, sin leer el cuerpo); ya leído, tamaño ≤ máximo
  │   → firma y bloques del GLB, JSON (struct + json)
  │   → sin `uri` externas · extensiones admitidas · topes de nodos, mallas, imágenes y píxeles
  │ guarda privado/modelos-pendientes/<uuid>.glb (FUERA de MEDIA_ROOT)
  │ Modelo3D: estado=pendiente · tarea=optimizar · trabajo=<uuid>
  │ el archivo vigente, si lo hay, NO se toca: el cliente lo sigue viendo         → 202
  ▼
procesar_modelos_3d --esperar          (un proceso por restaurante; systemd en producción)
  │ toca su latido · toma la fila más vieja: select_for_update(skip_locked=True) → procesando
  │ node procesar-modelo.mjs optimizar   (tiempo máximo; en producción, memoria y red acotadas)
  │   gltf-validator (con excepciones de severidad) → readBinary → quitar compresión
  │   → metalRough · dedup · flatten · join · weld → simplify hasta ≤ 50 k triángulos
  │   → normales donde falten, y de largo 1 → sin COLOR_0 (o error si no hay textura) → prune
  │   → texturas JPEG (PNG si hay alfa) ≤ 2048 → unlit pasa a PBR → solo KHR_texture_transform
  │   → center(pivot: below) → GLB → medidas (getBounds) → validador sin excepciones
  │   → informe JSON por stdout
  │ Python vuelve a revisar la salida y la guarda en media/platos/modelos/<uuid>.glb
  │ estado=listo · medidas · triángulos · peso · avisos · borra el pendiente
  │ el archivo anterior y el USDZ propio pasan a «retirados» (se sirven 10 min más)
  │ un archivo nuevo deja publicado=False; un reescalado no cambia la publicación
  ▼
PANEL: vista previa 3D con la caja medida (y AR desde un celular) · «Mide 26,4 × 25,9 × 7,2 cm»
  │ ¿no coincide? POST …/modelo-3d/medida/ {eje, cm} → tarea=escalar → archivo NUEVO
  │ opcional: POST …/modelo-3d/usdz/   (plan B del iPhone: se revisa el zip, no se procesa)
  │ PATCH …/modelo-3d/ {"publicado": true}
  ▼
CLIENTE
  GET /api/platos/ → modelo_3d = URL https solo con interruptor Sí + publicado + archivo vigente
                     (el menú abierto la vuelve a leer en cada refresco de 60 s)
  tarjeta: insignia «3D» · foto o nombre → hoja (?plato=<id>) · «+» agrega sin abrir
  hoja: ícono AR → import() de model-viewer (chunk aparte) → visor 3D (un dedo gira, dos acercan)
     ├─ Android + ARCore + Chrome → «Ver en tu mesa» → WebXR en el navegador, tamaño fijo
     ├─ iPhone iOS ≥ 15.5 (Safari/Chrome) → «Ver en tu mesa» → AR Quick Look
     │                                       (USDZ generado en el teléfono, o el propio)
     ├─ la cámara falló → aviso de cámara + «Volver a intentar» (recarga) + QR
     └─ PC · sin AR → aviso + QR → /m/<codigo>?plato=<id>&vista=3d
```

### Piezas nuevas

| Capa | Archivo | Qué es |
|---|---|---|
| Servidor | `backend/menu/models.py` → `Modelo3D` y `AlmacenPendientes` | El modelo de un plato, el estado de su trabajo y el almacén privado de lo que espera |
| Servidor | `backend/menu/modelos_3d.py` | Validación de GLB y USDZ, rutas, tipos MIME, llamada al procesador, aplicar un resultado, trabajos abandonados, retirados, barrido de huérfanos y latido |
| Servidor | `backend/menu/management/commands/procesar_modelos_3d.py` | El procesador: `--esperar`, `--pendientes`, `--plato <id>` y `--limpiar` |
| Servidor | `backend/menu/views.py` → `Modelo3DPlatoView`, `Modelo3DMedidaView`, `Modelo3DUsdzView` | Los endpoints del panel |
| Servidor | `backend/herramientas/modelos3d/procesar-modelo.mjs` + `package.json` + `package-lock.json` | El optimizador en Node, con versiones exactas |
| Servidor | `backend/configuracion/migrations/00NN_textos_hoja_detalle.py` y `00NN_realidad_aumentada.py` | Los textos de la hoja (etapa 5) y el grupo, el interruptor y los textos de la AR (etapa 4). La que se construya primero es la 0009 |
| Cliente | `frontend/src/components/HojaDetalle.vue` | El marco común: `<dialog>`, foco, Escape, atrás, transición, bloqueo del scroll |
| Cliente | `frontend/src/components/PlatoDetalle.vue` | El contenido de la hoja de un plato o una promo, con el ícono de AR, los avisos y el QR |
| Cliente | `frontend/src/components/VisorModelo3D.vue` | `<model-viewer>` envuelto: AR, estados, accesibilidad. Lo usan el cliente y el panel |
| Cliente | `frontend/src/lib/visor3d.js` | Carga diferida del visor, direcciones de los decodificadores, modos de AR, textos de accesibilidad, iOS sin tamaño fijo y el fallo de AR de la visita |
| Cliente | `frontend/src/lib/bloqueoScroll.js`, `frontend/src/lib/enlacePlato.js` | Bloqueo del scroll con contador, y la URL de un plato |
| Panel | `frontend/src/components/AdminModelo3D.vue`, `GuiaCaptura3D.vue`, `Interruptor.vue` | La tarjeta del modelo, la guía y el interruptor |
| Panel | `frontend/src/api/modelo3d.js` | Las llamadas del panel |
| Pruebas | `backend/menu/tests_modelo_3d.py`, `backend/menu/pruebas_3d/`, `backend/herramientas/modelos3d/pruebas/`, `backend/configuracion/tests.py`, `pruebas/spec-026/` (con su `requirements.txt`) | Ver cada etapa |

### Modelo de datos: `menu.Modelo3D`

Va después de `ComponentePromocion` (`backend/menu/models.py:141-167`). No toca `Plato`.

**El archivo vigente** (`archivo`) es el que ve el cliente cuando está publicado. Un trabajo en
curso no lo toca hasta terminar bien: `estado` describe el último trabajo, no el archivo.

| Campo | Tipo | Para qué |
|---|---|---|
| `plato` | `OneToOneField(Plato, on_delete=CASCADE, primary_key=True, related_name="modelo_3d")` | Un modelo por plato. Se borra con él |
| `archivo` | `FileField(upload_to=ruta_glb, blank=True)` → `platos/modelos/<uuid>.glb` | El GLB vigente, ya optimizado |
| `usdz` | `FileField(upload_to=ruta_usdz, blank=True)` → `platos/modelos/<uuid>.usdz` | El USDZ propio (plan B) |
| `pendiente` | `FileField(storage=almacen_privado, upload_to=ruta_pendiente, blank=True)` | El archivo subido, hasta procesarlo. Vive en `MODELO_3D_PENDIENTES_ROOT` |
| `retirados` | `JSONField(default=list, blank=True)` | Archivos reemplazados que se siguen sirviendo durante la gracia: `[{"ruta": "platos/modelos/<uuid>.glb", "hasta": "<fecha>"}]`. Solo rutas que generó el sistema |
| `nombre_original` | `CharField(max_length=120, blank=True)` | Solo para mostrar («pollo-kiri.glb»). Nunca se usa como ruta |
| `estado` | `CharField(max_length=12, choices=pendiente/procesando/listo/error)` | El estado del **último trabajo** |
| `tarea` | `CharField(max_length=10, choices=optimizar/escalar, blank=True)` | Qué tiene que hacer el procesador |
| `trabajo` | `UUIDField(default=uuid4)` | Se renueva con cada trabajo, para descartar resultados viejos (S14) |
| `intentos` | `PositiveSmallIntegerField(default=0)` | Un reintento si el trabajo se abandona (S15) |
| `procesando_desde` | `DateTimeField(null=True, blank=True)` | Para detectar trabajos abandonados y para el latido |
| `error` | `TextField(blank=True)` | El motivo, en palabras, para el administrador |
| `avisos` | `JSONField(default=list, blank=True)` | «Se redujo de 1,2 M a 50 k triángulos», «La medida parece…» |
| `publicado` | `BooleanField(default=False)` | «Publicar en AR» |
| `ancho_cm`, `fondo_cm`, `alto_cm` | `DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)` | Lo que mide el archivo vigente: ejes X, Z e Y del glTF |
| `medida_eje`, `medida_cm` | `CharField(max_length=5, choices=ancho/fondo/alto, blank=True)`, `DecimalField(6, 1, null=True)` | La última medida real que escribió el administrador |
| `triangulos` | `PositiveIntegerField(null=True, blank=True)` | |
| `peso` | `PositiveIntegerField(null=True, blank=True)` | Bytes del GLB vigente |
| `textura_px` | `PositiveSmallIntegerField(null=True, blank=True)` | El lado mayor de la textura más grande |
| `cambiado_por` | `ForeignKey(settings.AUTH_USER_MODEL, on_delete=PROTECT, null=True, blank=True, related_name="modelos_3d")` | Auditoría, como `disponible_cambiado_por` (`backend/menu/models.py:80-84`) |
| `cambiado_en` | `DateTimeField(null=True, blank=True)` | |
| `creado_en` | `DateTimeField(auto_now_add=True)` | El orden de la cola |

Las restricciones van en la base. Como Django 5.2 va después de esta spec (pregunta 16,
decidida el 2026-10-28), se escriben con `check=`, como hoy, y el paso a 5.2 las renombra a
`condition=` junto con las cinco que ya existen (`backend/menu/models.py:113-130` y `:163`):

- `modelo_3d_listo_tiene_archivo`: `~Q(estado="listo") | ~Q(archivo="")`
- `modelo_3d_publicado_tiene_archivo`: `~Q(publicado=True) | ~Q(archivo="")`
- `modelo_3d_medida_completa`: `Q(medida_eje="", medida_cm__isnull=True) | (~Q(medida_eje="") & Q(medida_cm__gt=0))`
- `modelo_3d_trabajo_con_tarea`: `~Q(estado__in=["pendiente", "procesando"]) | ~Q(tarea="")`
- `modelo_3d_optimizar_con_pendiente`: `~Q(tarea="optimizar", estado__in=["pendiente", "procesando"]) | ~Q(pendiente="")`

El índice `models.Index(fields=["estado", "creado_en"], name="modelo_3d_cola")` sirve a la
cola. No hay `Meta.ordering`, para que el `select_for_update` de la cola no cruce tablas.

Funciones de módulo, al lado de `todos_los_dias` (`backend/menu/models.py:46-48`), para que
las migraciones las referencien:

- `ruta_glb(instancia, nombre)` → `f"platos/modelos/{uuid4().hex}.glb"`
- `ruta_usdz(instancia, nombre)` → `f"platos/modelos/{uuid4().hex}.usdz"`
- `ruta_pendiente(instancia, nombre)` → `f"{uuid4().hex}.glb"`
- `almacen_privado()` → `AlmacenPendientes()`, una subclase de `FileSystemStorage` cuyas
  `base_location` y `location` son `property` (no `cached_property`) que leen
  `settings.MODELO_3D_PENDIENTES_ROOT` en cada acceso. Django evalúa el `storage` invocable una
  sola vez, al cargar los modelos, y `FileSystemStorage(location=…)` fija la ruta: así
  `override_settings` no tendría efecto y las pruebas escribirían en la carpeta real.

### API

| Método y ruta | Quién | Qué hace | Respuesta |
|---|---|---|---|
| `GET /api/platos/` | Público | Como hoy, más `modelo_3d` y `modelo_3d_usdz`: la URL absoluta o `null` (S16) | 200 |
| `GET /api/platos/?todas=1` | Administrador | Como hoy, más `modelo_3d_estado` (`sin_modelo`, `pendiente`, `procesando`, `listo`, `error`) y `modelo_3d_publicado` | 200 |
| `GET /api/platos/<id>/modelo-3d/` | Administrador | El estado completo, los límites vigentes y `procesador_activo` | 200, también sin modelo (`"estado": "sin_modelo"`) |
| `POST /api/platos/<id>/modelo-3d/` | Administrador | Multipart con `archivo` (.glb). Encola un archivo nuevo; el vigente no se toca hasta que el nuevo quede listo | 202 · 400 · 404 · 413 |
| `PATCH /api/platos/<id>/modelo-3d/` | Administrador | JSON `{"publicado": true\|false}` | 200 · 409 si se pide encender sin archivo vigente |
| `DELETE /api/platos/<id>/modelo-3d/` | Administrador | Quita el modelo y sus archivos | 204 |
| `POST /api/platos/<id>/modelo-3d/medida/` | Administrador | JSON `{"eje": "ancho\|fondo\|alto", "cm": 26.0}`, con 1 ≤ cm ≤ 200 | 202 · 400 · 409 si hay un trabajo en curso o no hay archivo vigente |
| `POST /api/platos/<id>/modelo-3d/usdz/` | Administrador | Multipart con `archivo` (.usdz) y `confirmado=true` | 200 · 400 · 409 sin archivo vigente o con un trabajo en curso · 413 |
| `DELETE /api/platos/<id>/modelo-3d/usdz/` | Administrador | Quita el USDZ propio | 204 |

Lo que devuelve `GET …/modelo-3d/`:

```json
{
  "estado": "listo", "tarea": "", "error": "", "publicado": false, "procesador_activo": true,
  "archivo": "https://…/media/platos/modelos/3b1f….glb", "usdz": null,
  "nombre_original": "pollo-kiri.glb",
  "medidas_cm": {"ancho": 26.4, "fondo": 25.9, "alto": 7.2},
  "medida_corregida": {"eje": "ancho", "cm": 26.0},
  "triangulos": 49876, "peso": 3145728, "textura_px": 2048,
  "avisos": ["Se redujo de 1.240.112 a 49.876 triángulos"],
  "cambiado_por": "admin", "cambiado_en": "2026-11-10T15:04:00-05:00",
  "limites": {"peso_maximo_mb": 100, "usdz_peso_maximo_mb": 30, "tiempo_maximo_s": 300}
}
```

Los errores siguen el formato de la casa, `{"detalle": "…"}`
(`backend/menu/views.py:112-115`).

### Contrato del procesador (Node)

```
NODE_OPTIONS=--max-old-space-size=<MB> node procesar-modelo.mjs optimizar \
     --entrada <ruta> --salida <ruta> --triangulos 50000 --textura 2048 \
     --peso-objetivo <bytes> --peso-maximo <bytes>
NODE_OPTIONS=--max-old-space-size=<MB> node procesar-modelo.mjs escalar \
     --entrada <ruta> --salida <ruta> --eje ancho --cm 26
```

El tope del heap va en `NODE_OPTIONS`, no en la línea de comandos: así el procesador falso de
las pruebas, que es Python, no recibe una opción que no entiende. Ese tope solo acota el heap
de JavaScript; el de la memoria de verdad lo pone el servicio en producción (`MemoryMax`).

Escribe **una línea JSON** por stdout y sale con 0 si salió bien, o con 1 si no:

```json
{"ok": true, "medidas_cm": {"ancho": 26.4, "fondo": 25.9, "alto": 7.2},
 "triangulos": 49876, "textura_px": 2048, "peso": 3145728, "avisos": ["…"]}
{"ok": false, "error": "El modelo usa texturas KTX2: expórtalo con texturas JPG o PNG"}
```

Los mensajes de `error` y de `avisos` están en español y van dirigidos al administrador. El
stderr es para el registro técnico, y se guarda recortado (2.000 caracteres) solo si el
proceso falla sin JSON.

### Parámetros de configuración

Dos migraciones, una por etapa (D29), con `get_or_create`, que no pisa valores que ya se
cambiaron (como `backend/configuracion/migrations/0008_textos_promo_revision.py:14-21`). Cada
tupla lleva clave, etiqueta, valor y ayuda, como `0008`. La que se construya primero es la
0009 y la otra, la 0010, con la dependencia en ese orden.

**Migración de la hoja** (etapa 5), grupo `identidad`, orden desde 240, tipo texto:

| Clave | Valor inicial | Etiqueta en el panel | Ayuda |
|---|---|---|---|
| `texto-cerrar` | Cerrar | Botón para cerrar una hoja | Nombre que oye el lector de pantalla en la ✕ de la hoja de un plato |
| `texto-agregar-al-pedido` | Agregar al pedido | Botón para agregar al pedido | En la hoja de un plato, y nombre del botón «+» para el lector de pantalla |
| `texto-en-el-pedido` | en el pedido | Cuántos van en el pedido | Sigue al número: «· 2 en el pedido» |
| `texto-reintentar` | Reintentar | Botón para volver a intentar una carga | Sale cuando algo no carga |
| `texto-plato-no-disponible` | Ese plato ya no está en el menú. | Aviso de plato que ya no está | Sale al abrir el enlace de un plato que se quitó del menú |

**Migración de la AR** (etapa 4), grupo `realidad-aumentada`, orden desde 220:

| Clave | Valor inicial | Etiqueta en el panel | Ayuda |
|---|---|---|---|
| `realidad-aumentada-activa` (sí/no) | no | Realidad aumentada en el menú | Sí: los platos con modelo publicado muestran la insignia 3D y el visor. No: ningún cliente los ve, aunque estén publicados |
| `texto-insignia-3d` | 3D | Insignia de los platos en 3D | Sale sobre la foto de los platos que se pueden ver en 3D |
| `texto-ver-en-3d` | Ver en 3D | Nombre del ícono de 3D | Lo oye el lector de pantalla y aparece al pasar el ratón sobre el ícono |
| `texto-ver-en-tu-mesa` | Ver en tu mesa | Botón para verlo en la mesa | Abre la cámara del celular con el plato a tamaño real |
| `texto-ar-preparando` | Preparando el plato para tu mesa… | Mientras el iPhone prepara el plato | Sale en el botón mientras el teléfono convierte el modelo |
| `texto-ar-ayuda-mesa` | Se ve a tamaño real: para verlo de cerca, acerca el celular. | Nota junto al botón de la mesa | Explica que en la mesa el plato no se agranda |
| `texto-ar-aviso-presentacion` | La presentación puede variar ligeramente. | Nota sobre la presentación | Sale bajo el botón de la mesa. Si se deja vacío, no se muestra |
| `texto-ar-instrucciones-3d` | Gíralo con un dedo y acércalo con dos. | Ayuda bajo el visor 3D | Sale bajo el plato en 3D |
| `texto-ar-cargando` | Cargando el plato en 3D… | Mientras carga el modelo | También lo anuncia el lector de pantalla |
| `texto-ar-error` | No se pudo cargar el plato en 3D. | Si el modelo no carga | Va con el botón «Reintentar» |
| `texto-ar-no-compatible` | Este equipo no puede mostrar el plato en tu mesa. | Equipo sin realidad aumentada | Sale en un PC o en un teléfono sin realidad aumentada, sobre el código QR |
| `texto-ar-fallo-camara` | No se pudo abrir la cámara. Revisa el permiso de cámara del navegador y vuelve a intentarlo. | Si la cámara no se abre | Sale cuando el teléfono tiene realidad aumentada pero la cámara no se abrió |
| `texto-ar-volver-a-intentar` | Volver a intentar | Botón para reintentar la cámara | Recarga la página en el mismo plato |
| `texto-ar-aviso-recarga` | Para volver a intentarlo hay que recargar la página, y se perderá el pedido que no has enviado. ¿Seguir? | Aviso antes de recargar | Solo sale si hay algo en el pedido |
| `texto-ar-qr` | Escanea este código con tu celular para verlo en tu mesa. | Texto bajo el código QR | También es el texto alternativo del código |
| `texto-ar-copiar-enlace` | Copiar enlace | Botón para copiar el enlace del plato | Solo en teléfonos sin realidad aumentada |
| `texto-ar-enlace-copiado` | Enlace copiado | Confirmación al copiar el enlace | Reemplaza un momento al botón |
| `texto-ar-abrir-en-navegador` | Ábrelo en Chrome (Android) o Safari (iPhone) para verlo en tu mesa. | Nota para abrirlo en otro navegador | Solo en teléfonos sin realidad aumentada |
| `texto-ar-salir` | Salir | Botón para salir de la cámara | En Android, dentro de la cámara |
| `texto-ar-alt` | Modelo 3D de | Texto alternativo del visor | Va seguido del nombre del plato; lo oye el lector de pantalla |

La columna «Ayuda» es el texto que ve el administrador. Cinco claves dependen de una pregunta
de la spec y se quitan si el autor responde que no: `texto-ar-aviso-presentacion` (23),
`texto-ar-aviso-recarga` (21) y las tres de copiar el enlace (24). Con las 25 se
llega a unos 86 parámetros, todavía por debajo del tope de 100 por página
(`backend/nucleo/settings.py:135-136`; ver [[#Riesgos]]).

Las mismas tuplas de texto van en `TEXTOS` de
`backend/configuracion/management/commands/cargar_configuracion_demo.py`, después del bloque de
promos (`:99-109`). **El interruptor no**: ese comando usa `update_or_create` con todos los
campos (`:181-186`), así que volver a cargar el tema (`GUION-DEMO.md:5-8`) lo apagaría. Va en
una lista aparte con `get_or_create` (K4).

### Ajustes por instancia (`.env`)

| Variable | Por defecto | Para qué |
|---|---|---|
| `DJANGO_PROXY_HTTPS` | `False` | Activa `SECURE_PROXY_SSL_HEADER`. **Solo** detrás de un proxy que fije la cabecera (`tailscale serve`, nginx) |
| `MODELO_3D_NODE` | `node` | Binario de Node. Se resuelve a ruta absoluta con el `PATH` del proceso (`binario_node()`). En producción, ruta absoluta |
| `MODELO_3D_SCRIPT` | `BASE_DIR/herramientas/modelos3d/procesar-modelo.mjs` | El optimizador |
| `MODELO_3D_PESO_MAXIMO_MB` | `100` | GLB subido. Igual que `client_max_body_size` (más el margen del multipart) |
| `MODELO_3D_USDZ_PESO_MAXIMO_MB` | `30` | USDZ propio |
| `MODELO_3D_TRIANGULOS` | `50000` | Objetivo de triángulos |
| `MODELO_3D_TEXTURA_PX` | `2048` | Lado máximo de las texturas |
| `MODELO_3D_PESO_OBJETIVO_MB` / `MODELO_3D_PESO_SALIDA_MAXIMO_MB` | `5` / `10` | Por encima del objetivo, las texturas bajan a la mitad; por encima del máximo, error |
| `MODELO_3D_TIEMPO_MAXIMO_S` | `300` | Tope por trabajo |
| `MODELO_3D_MEMORIA_MB` | `2048` | Va en `NODE_OPTIONS=--max-old-space-size`: acota solo el heap de JavaScript |
| `MODELO_3D_INTERVALO_S` | `5` | Cada cuánto mira la cola el procesador |
| `MODELO_3D_GRACIA_S` | `600` | Cuánto se sigue sirviendo un archivo reemplazado o reescalado |
| `MODELO_3D_PENDIENTES_ROOT` | `BASE_DIR/privado/modelos-pendientes` | Archivos subidos que esperan proceso |
| `MODELO_3D_LATIDO` | `BASE_DIR/privado/latido-procesador` | El archivo que el procesador toca en cada vuelta |
| `MODELO_3D_CANDADO` | `BASE_DIR/privado/procesar_modelos_3d.lock` | Candado de archivo. En un VPS con varias instancias se apunta a uno común, para procesar de a uno en todo el servidor |
| `FILE_UPLOAD_TEMP_DIR` | vacío (`/tmp`) | En producción, una carpeta en disco: en este Fedora `/tmp` es RAM (tmpfs) |

## Fase 1 — etapas

### Después de esta tanda — Django 5.2 LTS (1,5 días; pregunta 16)

> [!note] Decidido el 2026-10-28
> Va **después** de la AR, como cambio aparte y antes del paso a producción. No bloquea
> ninguna etapa de este plan.

**Objetivo.** Que la subida de modelos no se abra sobre un Django sin parches de seguridad
(5.0.14 no los recibe desde abril de 2025), y que el código nuevo nazca con la forma actual.

- Un cambio aparte, con su propia entrada en la bitácora. `backend/requirements.txt`: Django
  5.2 (la última de la serie con más de dos semanas publicada) y las versiones de DRF,
  django-filter y django-cors-headers que declaren soporte para 5.2 *(por verificar al
  hacerlo)*.
- `CheckConstraint(check=…)` pasa a `condition=` en las cinco restricciones que existen
  (`backend/menu/models.py:113-130` y `:163`), con su migración.
- `python manage.py test` completo antes y después, y `makemigrations --check`.

**Hecha cuando.** La suite pasa igual que antes del cambio y `Stack Tecnologico` dice la
versión nueva.

### Etapa 0 — HTTPS de desarrollo y prueba técnica (1 día)

**Objetivo.** Abrir el sistema por HTTPS desde el celular de prueba, con direcciones
`https://`, y comprobar con modelos de muestra lo que el resto del plan supone. Los platos
reales llegan en la etapa 9 *(cambiado el 2026-10-28)*.

**0.A — HTTPS con `tailscale serve`** (medio día)

- En la consola de Tailscale, activar «HTTPS Certificates». El 2026-10-28, `tailscale status
  --json` (Tailscale 1.104.1) mostraba MagicDNS activo y ningún dominio de certificado
  (`CertDomains` vacío). El nombre del PC es `fedora.<tailnet>.ts.net` (campo `Self.DNSName`).
  Ojo: ese nombre se publica en los registros públicos de Certificate Transparency.
- `tailscale serve --bg http://127.0.0.1:5173`. Se revisa con `tailscale serve status` y se
  apaga con `tailscale serve reset`. Si pide permisos: `sudo tailscale set --operator=$USER`,
  una sola vez *(por verificar en Tailscale 1.104)*.
- **En el Android:** Ajustes → Redes → «DNS privado» en Automático o Desactivado. Si
  `https://fedora.<tailnet>.ts.net` no resuelve con Tailscale conectado, suele ser eso: el DNS
  privado del sistema se salta el de MagicDNS (fuente: foro de Tailscale, no documentación
  oficial).
- `frontend/vite.config.js:3-8` y `:10-13`: la configuración pasa a función, con `loadEnv`,
  y `server.allowedHosts` sale de `HOSTS_PERMITIDOS`, que va en
  `frontend/.env.development.local` (ya lo ignora `*.local` en `frontend/.gitignore`). Nunca
  `allowedHosts: true`.

  ```js
  import { defineConfig, loadEnv } from "vite";
  // …
  export default defineConfig(({ mode }) => {
    const entorno = loadEnv(mode, process.cwd(), "");
    return {
      plugins: [vue(), tailwindcss()],      // isCustomElement llega en la etapa 6
      server: {
        host: true,
        allowedHosts: (entorno.HOSTS_PERMITIDOS ?? "").split(",").map((h) => h.trim()).filter(Boolean),
        proxy: { /* igual que hoy, :27-30 */ },
      },
    };
  });
  ```

- `backend/nucleo/settings.py`, después de `:32`:

  ```python
  # SPEC-026: detrás de tailscale serve o de nginx, Django recibe HTTP y arma las
  # URLs de /media con http://. Solo se activa donde el proxy fija la cabecera.
  SECURE_PROXY_SSL_HEADER = (
      ("HTTP_X_FORWARDED_PROTO", "https") if _bool_env("DJANGO_PROXY_HTTPS") else None
  )
  ```

  En desarrollo no hace falta tocar `ALLOWED_HOSTS` ni `CSRF_TRUSTED_ORIGINS`: con
  `DEBUG=True`, `ALLOWED_HOSTS` vale `["*"]` (`:31-32`), y la API se autentica solo por token
  (`:126-128`).
- `.env.example:15-18`: agregar `DJANGO_PROXY_HTTPS=False`, con un comentario que diga cuándo
  activarla. En el `.env` local, `True`.
- `GUION-DEMO.md:13-25` (levantar servicios) y `:157-159`: la entrada por
  `https://fedora.<tailnet>.ts.net`, el nuevo inicio de sesión (el token se guarda por
  origen), el DNS privado del Android y que con HTTPS la cámara del escáner del mesero ya
  funciona en el celular.

**0.B — Prueba técnica con modelos de muestra, fuera del producto** (medio día; precedente:
`pruebas/prueba-qr/`)

> [!note] Cambiado el 2026-10-28
> Sin sesión de cocina. Se usan modelos de muestra con licencia libre (los glTF Sample
> Assets de Khronos y algún modelo de comida CC0 o CC-BY) que ejerciten lo difícil: uno con
> material `unlit`, uno sin normales, uno con texturas de más de 2048 px y uno girado o
> fuera de escala. Lo que sigue sobre escaneos reales se hace en la etapa 9, con los platos
> del autor, y con eso se recalibran los límites (pregunta 5).

- *En la etapa 9, no aquí:* **depende de los platos que escanea el autor** (pregunta 25): tres platos
  reales, uno seco (sánduche o empanada), uno con salsa (pasta) y uno en bol (sopa o ensalada),
  cada uno escaneado con KIRI Engine en el Android, KIRI en el iPhone y Object Capture en el
  iPhone Pro (USDZ → Blender → GLB). La comida debe escanearse en unos 10 minutos: hacen
  falta dos teléfonos en paralelo o tres emplatados por plato. KIRI procesa en la nube, de
  minutos a 20–30 min.
- `pruebas/prueba-ra/`, con su propio `package.json` en versiones exactas (`@google/model-viewer`
  4.4.0, `three` 0.183.2, `@gltf-transform/*` 4.5.1), `optimizar.mjs` (lo mínimo del
  pipeline, con un argumento de escala), y un `index.html` con Vite en el puerto 5190,
  publicado con `tailscale serve --bg --https=8443 http://127.0.0.1:5190`.
- Anotar por escaneo: peso, triángulos, texturas, orientación, **los códigos que da
  gltf-validator** (para ajustar las excepciones de severidad del paso 1 de la etapa 2), si
  trae normales y qué materiales usa (¿`unlit`?, ¿specular-glossiness?); tiempo y memoria
  pico de `optimizar.mjs` (`/usr/bin/time -v`); peso de salida; la medida del archivo contra
  la regla. En cada teléfono: si abre; el tamaño real con regla; que el pellizco no escale; el
  apoyo sobre la mesa; cuánto tarda el iPhone en convertir el USDZ y si Quick Look abre al
  primer toque; cómo se ven las texturas.
- **Línea base de R2:** `npx vite build` del frontend de hoy, con el gzip del chunk de entrada
  más el de `ClienteMenu`. La cifra exacta se escribe en R2 de la spec.
- **Calibrar R5:** con «Fast 4G» en DevTools, el tiempo desde tocar el ícono hasta ver un
  modelo de unos 5 MB. Con eso se fija la N de R5.

**Decisiones de detalle.** Si la prueba muestra escaneos torcidos o boca abajo, se decide
antes de la etapa 2 si entra una herramienta de rotación (hoy fuera de alcance). Si los
pesos o los tiempos reales piden otros límites, se cambia SPEC-026 (pregunta 5) antes de la
etapa 1.

**Pruebas automáticas.** `Spec026UrlsHttps`, en `backend/menu/tests_modelo_3d.py`: con
`override_settings(SECURE_PROXY_SSL_HEADER=…)` y `HTTP_X_FORWARDED_PROTO="https"`, la `foto`
de `GET /api/platos/` y las imágenes de `GET /api/configuracion/publica/` empiezan por
`https://` (S17). Sin la cabecera, `http://`.

**Verificación manual.**
`curl -s https://fedora.<tailnet>.ts.net/api/platos/ | grep -o '"foto":"[^"]*"' | head -3`
muestra `https://` (comprueba que el proxy de Vite pasa `X-Forwarded-Proto`, *por verificar*).
En el celular: el menú, el panel, la recarga en caliente de Vite (*por verificar* que su
WebSocket pase por `tailscale serve`) y la cámara del escáner del mesero.

**Hecha cuando.** E1 se cumple, la tabla de resultados con los modelos de muestra queda en
[[Realidad Aumentada de Platos]] («Prueba técnica ejecutada»), y la spec tiene la cifra de
R2 y la N de R5. Los límites quedan con sus valores iniciales hasta la etapa 9.

### Etapa 1 — Modelo de datos, migración y validación de archivos (1,25 días)

**Objetivo.** Poder guardar un modelo de forma segura, sin procesarlo todavía.

**Archivos.**

- `backend/menu/models.py`: `Modelo3D` y `AlmacenPendientes`, después de `:167`. `ruta_glb`,
  `ruta_usdz`, `ruta_pendiente` y `almacen_privado`, junto a `:46-48`. `Plato` (`:51-138`) no
  cambia.
- `backend/menu/migrations/0007_modelo_3d.py`: depende de `("menu", "0006_promociones")` y de
  `migrations.swappable_dependency(settings.AUTH_USER_MODEL)`.
- `backend/menu/modelos_3d.py` (nuevo): `ArchivoInvalido(ValueError)`;
  `validar_glb(archivo) -> InfoGlb`, `validar_usdz(archivo)`, `registrar_tipos_mime()` y
  `borrar_al_confirmar(*rutas)`.
- `backend/menu/apps.py:4-7`: `ready()` llama `registrar_tipos_mime()`
  (`mimetypes.add_type("model/gltf-binary", ".glb")` y `mimetypes.add_type("model/vnd.usdz+zip",
  ".usdz")`) y conecta el `post_delete` de `Modelo3D`, que borra con `transaction.on_commit` el
  archivo, el USDZ, el pendiente y los retirados.
- `backend/nucleo/settings.py`, después de `:116`: los `MODELO_3D_*` y `FILE_UPLOAD_TEMP_DIR`
  de la tabla de ajustes, leídos con `os.environ.get` y `_bool_env` (`:16-17`).
- `.env.example:25-35`: los mismos, comentados, con `MODELO_3D_NODE=/ruta/absoluta/a/node`.
  `.gitignore` de la raíz: `backend/privado/`.
- `backend/menu/admin.py`: `Modelo3D` en solo lectura, como herramienta de depuración
  (opcional).

**Qué revisa `validar_glb`** (Python puro, `struct` y `json`; sin librerías nuevas):

1. Cabecera de 12 bytes en little-endian: firma `0x46546C67` («glTF»), versión 2 y longitud
   igual al tamaño real.
2. Bloque 0 de tipo JSON (`0x4E4F534A`), de 32 MB o menos, con `asset.version == "2.0"`. Si hay
   un bloque BIN (`0x004E4942`), es el segundo y no se repite. Después pueden venir bloques de
   tipo desconocido, que se ignoran: la especificación obliga a ignorarlos. Todo bloque está
   alineado a 4 bytes, y la suma de cabeceras y longitudes coincide exactamente con la
   longitud total.
3. Ninguna `uri` en `buffers` ni en `images` (S3).
4. `extensionsRequired` dentro de la lista de entrada admitida: `KHR_draco_mesh_compression`,
   `EXT_meshopt_compression`, `KHR_mesh_quantization`, `KHR_texture_transform`,
   `KHR_materials_unlit`, `KHR_materials_pbrSpecularGlossiness` y `EXT_texture_webp` (el
   procesador convierte todas). `KHR_texture_basisu` (KTX2) se rechaza con su propio mensaje
   (S4).
5. Cada `bufferView` cabe en el BIN, y ningún `accessor` sin `bufferView` (salvo `sparse`).
6. Topes técnicos (constantes del módulo, no del `.env`): nodos ≤ 10.000, mallas ≤ 1.000,
   primitivas ≤ 5.000, materiales ≤ 64, imágenes ≤ 64, accessors ≤ 20.000, y la suma de
   `count` ≤ 50.000.000.
7. Al menos una malla con `POSITION`.
8. Cada imagen embebida, leída con Pillow sobre `BytesIO` (solo la cabecera): 8192 px de lado
   o menos, y entre todas, 268 millones de píxeles o menos (4 × 8192²). El procesador
   descomprime todas las texturas a la vez (`textureCompress` usa `Promise.all`), así que el
   tope es de la suma, no solo de cada una.

**Qué revisa `validar_usdz`** (`zipfile`): 512 entradas o menos; todas `ZIP_STORED` y sin
cifrar; sin rutas absolutas, sin `..` y sin `\`; extensiones dentro de usd, usda, usdc, png,
jpg, jpeg, exr, avif, m4a, mp3 y wav; el primer archivo es .usd, .usda o .usdc; y los datos de
cada entrada empiezan en un múltiplo de 64 bytes (se lee la cabecera local de cada una)
(S11).

**Pruebas automáticas** (`backend/menu/tests_modelo_3d.py`, con constructores de GLB y USDZ
en memoria en `backend/menu/pruebas_3d/fabricar.py`):

- `Spec026ValidacionGlb` (`SimpleTestCase`): un GLB mínimo válido pasa, y también uno con un
  bloque de tipo desconocido al final; firma, versión, longitud, JSON roto, un BIN antes del
  JSON, `uri` externa, KTX2, extensión desconocida, `bufferView` fuera del BIN, `accessor` sin
  datos, demasiadas imágenes y demasiados píxeles en total fallan, cada uno con su mensaje
  (S2–S4).
- `Spec026ValidacionUsdz` (`SimpleTestCase`): uno válido pasa; deflate, `..`, primer archivo
  PNG, desalineado y extensión `.exe` fallan (S11).
- `Spec026Archivos` (`TransactionTestCase`, con `override_settings(MEDIA_ROOT=<temporal>,
  MODELO_3D_PENDIENTES_ROOT=<temporal>)` y borrado en `addCleanup`): el nombre generado no es
  el del cliente; el pendiente no queda bajo `MEDIA_ROOT`; ningún archivo cae fuera de los
  directorios temporales; borrar el `Modelo3D` o su plato borra los archivos, retirados
  incluidos, después del commit (S6, S18); las cinco restricciones rechazan lo inválido
  (`IntegrityError`).
- **S19**, con una tabla de tipos limpia: `mock.patch("mimetypes._db", mimetypes.MimeTypes())`,
  luego `registrar_tipos_mime()`, y `guess_type("x.glb")[0] == "model/gltf-binary"` y
  `guess_type("x.usdz")[0] == "model/vnd.usdz+zip"`. No sirve `mimetypes.init(files=[])`:
  cuando la tabla ya existe la reutiliza, y en este Fedora `/etc/mime.types` ya trae los dos
  tipos (comprobado el 2026-10-28), así que la prueba pasaría sin probar nada.

**Verificación manual.** `python manage.py makemigrations --check` no detecta cambios después
de la 0007. `migrate` en la base de desarrollo.

**Hecha cuando.** Las pruebas pasan, y S2–S4, S6, S11, S18 y S19 se cumplen en lo que toca
al modelo.

### Etapa 2 — Procesamiento en el servidor (3 días)

**Objetivo.** Que un modelo pendiente pase solo a listo (o a error), con el archivo
optimizado y medido, que el reescalado genere un archivo nuevo, y que ningún archivo se
pierda ni quede huérfano.

**Archivos.**

- `backend/herramientas/modelos3d/package.json`: `"type": "module"`, `"engines": {"node":
  ">=20.9"}` (por sharp) y `"scripts": {"test": "node --test \"pruebas/**/*.test.mjs\""}`. Desde
  Node 21, `node --test <carpeta>` ya no recorre la carpeta: con Node 24 falla con «Cannot find
  module» (comprobado el 2026-10-28). Dependencias con **versiones exactas**:
  `@gltf-transform/core`, `@gltf-transform/extensions` y `@gltf-transform/functions` 4.5.1;
  `meshoptimizer` 1.2.0 y `draco3dgltf` 1.5.7 (las que fija el CLI 4.5.1, con más de dos
  semanas publicadas); `sharp` 0.35.5; `gltf-validator` 2.0.0-dev.3.10. Con `package-lock.json`
  y `npm ci`.
- `backend/herramientas/modelos3d/procesar-modelo.mjs`: las operaciones `optimizar` y
  `escalar` del contrato.
- `backend/herramientas/modelos3d/pruebas/procesar-modelo.test.mjs` y
  `pruebas/fabricar.mjs`, que arma GLB de prueba en memoria con `@gltf-transform/core` y
  `sharp`, sin archivos binarios en el repositorio. También fabrica el GLB con Draco que usa el
  recorrido del cliente (R4).
- `backend/menu/modelos_3d.py`: `binario_node()`, `ejecutar_procesador(argumentos) -> dict`,
  `ErrorProcesamiento`, `reclamar_siguiente()`, `procesar(modelo)`, `aplicar_resultado(...)`,
  `devolver_abandonados()`, `retirar_vencidos()`, `barrer_huerfanos()`, `tocar_latido()` y
  `procesador_activo()`.
- `backend/menu/management/commands/procesar_modelos_3d.py`: `--esperar` (bucle),
  `--pendientes` (procesa la cola y termina), `--plato <id>` y `--limpiar` (retirados vencidos
  y huérfanos).
- `backend/menu/pruebas_3d/procesador_falso.py`: hace de Node en las pruebas. Copia un GLB de
  muestra e imprime el JSON del contrato; con `PROCESADOR_FALSO_MODO=error|lento|basura`
  falla, se pasa del tiempo o devuelve un archivo que no es GLB.
- `GUION-DEMO.md:13-25`: un cuarto servicio, `python manage.py procesar_modelos_3d --esperar`.

**`optimizar`, en orden** (las funciones existen en 4.5.1, revisado en su código fuente):

1. `validateBytes(bytes, {maxIssues: 100, externalResourceFunction: rechazar,
   severityOverrides: {ACCESSOR_MIN_MISMATCH: 1, ACCESSOR_MAX_MISMATCH: 1,
   ACCESSOR_ELEMENT_OUT_OF_MIN_BOUND: 1, ACCESSOR_ELEMENT_OUT_OF_MAX_BOUND: 1,
   ACCESSOR_VECTOR3_NON_UNIT: 1}})`, donde 1 es aviso. Para el validador esos casos son
   errores (ISSUES.md de glTF-Validator), pero no le hacen daño a three.js y se corrigen al
   reescribir: rechazarlos dejaría fuera escaneos reales. Los demás errores rechazan la entrada,
   con el primero en palabras. La lista se ajusta con los códigos que dé la etapa 0.
2. Decodificadores y lectura:

   ```js
   await MeshoptDecoder.ready;                       // la documentación lo exige antes de leer
   const decodificadorDraco = await draco3d.createDecoderModule();
   const io = new NodeIO()
     .registerExtensions(ALL_EXTENSIONS)
     .registerDependencies({ "draco3d.decoder": decodificadorDraco, "meshopt.decoder": MeshoptDecoder });
   const doc = await io.readBinary(bytes);           // NUNCA io.read(ruta): resolvería `uri` con fs.readFile
   ```

3. Si hay KTX2, error.
4. `dequantize()`, `uninstance()`, `metalRough()` (pasa specular-glossiness a metal y
   rugosidad sin perder la textura: el paso 10 desecha todas las extensiones, y three ya no
   entiende esa), `dedup()`, `flatten()`, `join()` y `weld()`.
5. Si los triángulos superan el objetivo: `simplify({simplifier: MeshoptSimplifier, ratio:
   objetivo / actuales, error: 0.001})`, subiendo `error` hasta 0.01 si no llega al objetivo
   (después de `await MeshoptSimplifier.ready`).
6. **Normales.** Si una primitiva no trae `NORMAL`: `normals()`, que genera normales planas y
   desuelda esa primitiva, y el aviso «El modelo no traía normales: se generaron y puede verse
   facetado. Si la app permite exportar con normales, vuelve a exportarlo». Va después del
   paso 5, que necesita la malla soldada. Las normales que no miden 1 se normalizan (un paso
   propio de pocas líneas sobre los accessors `NORMAL`). Sin normales, el exportador a USDZ
   del iPhone escribe (0, 0, 0) en cada vértice y la luz sale rota.
7. `COLOR_0`: se quita si el material tiene textura base. Si no tiene textura y trae colores
   de vértice, error: «exporta con textura».
8. `prune()`.
9. Se guarda una copia con `cloneDocument(doc)`, de `@gltf-transform/functions`
   (`doc.clone()` lanza un error en 4.5.1). Luego, con `sharp.concurrency(1)` y
   `sharp.cache(false)`, `textureCompress({encoder: sharp, resize: [px, px], quality: 85, …})`,
   textura por textura: JPEG si su material es opaco y PNG si tiene alfa.
10. **`unlit` pasa a PBR.** Cada material con `KHR_materials_unlit`:
    `material.setExtension("KHR_materials_unlit", null).setMetallicFactor(0).setRoughnessFactor(1)`,
    conservando `baseColorTexture` y `baseColorFactor`, con el aviso «El modelo venía sin
    iluminación (unlit); se convirtió para que funcione en iPhone». three carga un material
    `unlit` como `MeshBasicMaterial`, y el exportador a USDZ omite esas mallas: el plato saldría
    vacío solo en el iPhone, y en la vista previa del PC se vería bien. Después se desechan
    todas las extensiones salvo `KHR_texture_transform` (`extension.dispose()`), y con eso se
    escribe sin compresión.
11. Más de un juego de UV en uso se deja, con un aviso.
12. `center({pivot: "below"})`.
13. `io.writeBinary(doc)`. Si pesa más del objetivo, se repite el paso 9 sobre la copia, a la
    mitad del lado. Si pesa más del máximo, error.
14. `getBounds(scene)` da las medidas (X = ancho, Z = fondo, Y = alto, en cm con un decimal).
    Si el ancho o el fondo quedan por debajo de 5 cm o por encima de 80 cm, o difieren entre
    sí más de un 15 %, un aviso.
15. La salida pasa `gltf-validator` **sin excepciones de severidad**, y debe dar 0 errores.

**`escalar`:** `readBinary` del GLB vigente; `s = cm / 100 / medida_actual(eje)`; un nodo raíz
con escala `[s, s, s]`; `clearNodeTransform` de la raíz y de cada nodo con malla, después de
`flatten`, para hornear la escala en los vértices; `center({pivot: "below"})`; escribir; y la
salida pasa el validador sin excepciones. **No** se vuelven a comprimir las texturas: los bytes
de la imagen pasan tal cual.

**El lado Python.**

- `binario_node()`: `shutil.which(settings.MODELO_3D_NODE)` con el `PATH` del proceso, y
  devuelve una ruta absoluta. Si no la encuentra, el trabajo queda en error: «No se encontró
  Node en el servidor». El procesador registra `node --version` al arrancar. En este PC, con
  el `PATH` reducido del subproceso, `node` sería `/usr/bin/node` v22.23.1 y no el v24.13.1 de
  `~/.local/bin` con el que se hizo `npm ci` (comprobado el 2026-10-28).
- `ejecutar_procesador`:

  ```python
  subprocess.run(
      [binario_node(), str(settings.MODELO_3D_SCRIPT), *argumentos],
      capture_output=True, text=True, timeout=settings.MODELO_3D_TIEMPO_MAXIMO_S, check=False,
      cwd=carpeta_temporal,
      env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": carpeta_temporal,
           "NODE_OPTIONS": f"--max-old-space-size={settings.MODELO_3D_MEMORIA_MB}"},
  )
  ```

  Lista de argumentos y nunca `shell=True`. `TimeoutExpired` se vuelve error: «El proceso
  tardó más de 5 minutos».
- La salida pasa otra vez por `validar_glb` y por el tope de peso antes de guardarse:
  `modelo.archivo.save(ruta_glb(...), File(f), save=False)` dentro de `transaction.atomic`. Si
  la transacción falla, el archivo recién escrito se borra (`try/except` alrededor del
  `atomic`).
- `reclamar_siguiente()`: en una transacción corta,
  `Modelo3D.objects.select_for_update(skip_locked=True).filter(estado="pendiente").order_by("creado_en").first()`;
  la pasa a `procesando`, `procesando_desde=now()` e `intentos += 1`, y confirma. El trabajo
  corre **fuera** de esa transacción. Si es una optimización y su pendiente ya no existe (un
  respaldo restaurado no trae `privado/`), la fila pasa a error: «El archivo subido se perdió;
  súbelo de nuevo» (S24).
- `aplicar_resultado()`: en otra transacción, `select_for_update().filter(pk=…).first()`.
  **Si la fila ya no existe** (se quitó el modelo o se borró el plato), se borra la salida
  temporal y termina. **Si `trabajo` cambió**, el resultado se descarta y se borra el temporal
  (S14). Si no:
  - en `optimizar`, el archivo nuevo pasa a vigente; el anterior, si lo había, y el USDZ
    propio pasan a `retirados` con `hasta = now() + MODELO_3D_GRACIA_S`; `publicado = False`,
    porque un archivo nuevo se revisa antes de mostrarse (S12); con `on_commit` se borra el
    pendiente;
  - en `escalar`, lo mismo con el archivo y el USDZ, pero `publicado` no cambia (pregunta 19;
    S9, S10);
  - en los dos, las medidas, los triángulos, el peso, los avisos, `estado="listo"`, `error=""`
    y `tarea=""`.
- **Un error** deja `estado="error"`, el mensaje y `tarea=""`. Con `on_commit` se borra el
  pendiente y el campo queda vacío; la restricción lo permite, porque el estado ya no es
  pendiente ni procesando (S24). El archivo vigente, si lo había, no se toca, ni su
  publicación (S13).
- `devolver_abandonados()`: cada fila «procesando» con `procesando_desde` anterior a
  `MODELO_3D_TIEMPO_MAXIMO_S` + 60 s vuelve a «pendiente» si `intentos < 2`. Si no, pasa a
  error: «El proceso se interrumpió dos veces; sube el archivo de nuevo» (S15).
- `retirar_vencidos()`: borra los archivos de `retirados` cuyo `hasta` ya pasó y los quita de
  la lista (S21).
- `barrer_huerfanos()`, una vez por hora y con `--limpiar`: borra de
  `MODELO_3D_PENDIENTES_ROOT` y de `media/platos/modelos/` los archivos que ninguna fila
  referencia (archivo, USDZ, pendiente o retirados) y que tienen más de una hora.
- **Latido:** el bucle toca `MODELO_3D_LATIDO` en cada vuelta. `procesador_activo()` es
  verdadero si el latido tiene menos de 30 s (o de 3 × `MODELO_3D_INTERVALO_S`, si es mayor), o
  si hay un trabajo «procesando» desde hace menos de `MODELO_3D_TIEMPO_MAXIMO_S` + 60 s:
  mientras procesa, el bucle no late (S23).
- **Candado:** `os.open(ruta, os.O_RDWR | os.O_CREAT, 0o660)` y
  `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)`. Si lanza `BlockingIOError`, otra instancia
  del mismo servidor está procesando: este procesador no reclama nada, duerme y sigue.
- El bucle de `--esperar`:

  ```python
  while True:
      tocar_latido()
      devolver_abandonados()
      retirar_vencidos()
      barrer_huerfanos_si_toca()                      # una vez por hora
      with candado(settings.MODELO_3D_CANDADO) as tengo_turno:
          if tengo_turno and (modelo := reclamar_siguiente()):
              procesar(modelo)
              continue
      time.sleep(settings.MODELO_3D_INTERVALO_S)
  ```

  Ante SIGTERM termina el trabajo en curso o lo abandona; la fila se recupera en el
  siguiente arranque. El registro va a stdout, y en producción al journal.

**Pruebas automáticas.**

- `npm test` en `backend/herramientas/modelos3d/`. Una caja de X = 20, Y = 10 y Z = 30 cm se
  mide como ancho 20 × fondo 30 × alto 10 (S8). Una entrada con Draco o meshopt sale sin esas
  extensiones, y una textura de 4096 px sale de 2048 en JPEG; con alfa, en PNG (S7). Un modelo
  con 200 k triángulos queda en ≤ 55 k (S7). Una entrada `unlit` sale sin la extensión, con
  metallic 0 y roughness 1; una sin `NORMAL` sale con `NORMAL`; una specular-glossiness sale con
  `baseColorTexture` (S7). Un GLB con una textura de 4096 px de puro ruido que pasa del peso
  objetivo repite el paso de texturas y sale con texturas de 1024 (la rama de `cloneDocument`).
  Una entrada con `min`/`max` mal declarados y normales de largo distinto de 1 pasa, y su
  salida valida sin errores (S25). Se quita `COLOR_0` con textura, y solo con colores de vértice
  da error. Una `uri` externa da error (S3) y KTX2 también (S4). `escalar` con ancho = 26 da
  26,0 y las otras dos en proporción, con la base en y = 0 y centrada (S9). Toda salida pasa
  `gltf-validator` sin excepciones. El JSON trae las claves del contrato.
- `Spec026Procesamiento` (`TransactionTestCase`, con `override_settings(MODELO_3D_NODE=sys.executable,
  MODELO_3D_SCRIPT=<procesador_falso.py>)` y carpetas temporales para medios, pendientes y
  latido):
  - pendiente → listo con medidas; error del procesador, tiempo agotado y salida basura →
    «error» con mensaje, y el pendiente borrado (S13, S24);
  - un reemplazo de un modelo publicado: mientras se procesa, el archivo vigente no cambia y
    sigue publicado; al terminar bien, queda sin publicar y el anterior pasa a retirados; si
    falla, el anterior sigue vigente y publicado (S12);
  - dos subidas seguidas dejan un solo pendiente; un pendiente que no existe deja el error
    «El archivo subido se perdió…» (S24);
  - una subida nueva mientras se procesa, o quitar el modelo mientras se procesa: el resultado
    viejo se descarta y su temporal se borra (S14);
  - un trabajo abandonado se reintenta y a la segunda queda en error (S15);
  - reescalar: archivo con otro nombre, el anterior y el USDZ en retirados, que siguen en disco
    hasta vencer y después se borran (S9, S10, S21); un reescalado fallido deja el anterior
    publicado (S13);
  - con el latido viejo y nada procesando, `procesador_activo()` es falso (S23).
- `Spec026ProcesadorReal`, con `@skipUnless(binario_node() y la carpeta node_modules de
  backend/herramientas/modelos3d/)`: el procesador de verdad sobre un GLB fabricado, de punta a
  punta.

**Verificación manual.** Pasar por el procesador los escaneos de la etapa 0 y comparar con lo
que midió la prueba técnica. Ver en el journal (o en la terminal) un trabajo de punta a punta.

**Hecha cuando.** S6–S10, S12–S15, S21 y S23–S25 pasan, y los escaneos reales quedan dentro de
los límites.

### Etapa 3 — API (1,5 días)

**Objetivo.** El panel sube, consulta, publica, reescala y quita. El cliente recibe la URL del
modelo solo cuando debe.

**Archivos.**

- `backend/menu/serializers.py`:
  - `PlatoLecturaSerializer` (`:199-265`): `modelo_3d` y `modelo_3d_usdz` como
    `SerializerMethodField`, agregados a `Meta.fields` (`:257-264`). Devuelven
    `request.build_absolute_uri(...)` solo si `self.context["ar_activa"]`,
    `plato.tipo == Plato.PLATO`, el modelo está publicado y tiene archivo vigente, **cualquiera
    sea el estado de su último trabajo** (S16). Si no, `None`.
  - Después de `:265`: `PlatoPanelSerializer(PlatoLecturaSerializer)`, con
    `modelo_3d_estado` y `modelo_3d_publicado`, y `Modelo3DSerializer`, que da la forma de
    `GET …/modelo-3d/`, con `procesador_activo`.
- `backend/menu/views.py`:
  - `:73-77`: `select_related("categoria", "modelo_3d")`, para que no haya N+1.
  - `get_serializer_context` (`:117-131`): `contexto["ar_activa"] =
    config("realidad-aumentada-activa", False) is True`, leído una vez por petición.
  - `get_serializer_class` (`:135-138`): `PlatoPanelSerializer` con GET, `todas=1` e
    `is_staff`, como ya se filtra en `:90`.
  - Después de `:181`: `Modelo3DPlatoView` (GET, POST, PATCH, DELETE), `Modelo3DMedidaView`
    (POST) y `Modelo3DUsdzView` (POST, DELETE). Todas con `permission_classes = [IsAdminUser]`
    (como `backend/configuracion/views.py:23`) y `parser_classes = [MultiPartParser,
    JSONParser]`.
- `backend/nucleo/api_router.py:39-45`: las importaciones. Después de `:121`:

  ```python
  path("platos/<int:pk>/modelo-3d/", Modelo3DPlatoView.as_view(), name="plato-modelo-3d"),
  path("platos/<int:pk>/modelo-3d/medida/", Modelo3DMedidaView.as_view(), name="plato-modelo-3d-medida"),
  path("platos/<int:pk>/modelo-3d/usdz/", Modelo3DUsdzView.as_view(), name="plato-modelo-3d-usdz"),
  ```

**Decisiones de detalle.**

- El peso se mira **antes de tocar `request.data`**:
  `int(request.META.get("CONTENT_LENGTH") or 0) > máximo + 64 KB` responde 413 con «El
  archivo pesa X MB; el máximo es N MB» (S5). DRF analiza el cuerpo solo cuando se lee. Ya
  leído, si `archivo.size` supera el máximo, también 413: el margen de 64 KB para el multipart
  deja pasar un archivo algo mayor. Sin `Content-Length`, Django lee un cuerpo vacío (su
  `LimitedStream` queda en 0 bytes; revisado en el código de Django 5.0.14), así que no llega
  ningún archivo y responde 400.
- POST: plato inexistente → 404; promoción → 400 (S20); `validar_glb` → 400 con el motivo.
  Si pasa, se crea o se actualiza el `Modelo3D` en `transaction.atomic`: `pendiente` nuevo (si
  quedaba otro sin empezar, se borra con `on_commit`), `nombre_original` saneado,
  `estado="pendiente"`, `tarea="optimizar"`, `trabajo` nuevo, `intentos=0`, y `cambiado_por` y
  `cambiado_en`. **No toca `archivo`, `usdz`, `publicado` ni las medidas** (D23). Responde 202.
- Medida: 409 si `estado` es pendiente o procesando, o si no hay archivo vigente. Si no, se
  guardan `medida_eje` y `medida_cm`, y `tarea="escalar"` con un trabajo nuevo. Responde 202.
- PATCH de `publicado`: encenderlo sin archivo vigente → 409; apagarlo se permite siempre. Los
  errores de la base no se exponen: la restricción y la vista dicen lo mismo.
- USDZ: 409 sin archivo vigente o con un trabajo en curso («Espera a que termine el proceso
  del modelo»); 400 si falta `confirmado=true` o si `validar_usdz` falla. Guarda en `usdz`, y
  el anterior pasa a retirados.
- `PlatoSerializer` (`:91-113`) **no** recibe campos de modelo: un PATCH del formulario nunca
  puede tocarlos.

**Pruebas automáticas** (`backend/menu/tests_modelo_3d.py`):

- `Spec026PermisosApi`: cada endpoint, sin sesión (401), con mesero, cajero y cocina (403) y
  con administrador (2xx) (S1).
- `Spec026SubidaApi`: 202 y la fila pendiente; 413 por `CONTENT_LENGTH` sin leer el cuerpo y
  413 por el tamaño leído; sin `Content-Length`, 400 (S5); 400 con promoción (S20); subir un
  archivo nuevo a un modelo publicado no cambia lo que entrega la API pública mientras se
  procesa (S12); DELETE borra (S18); medida con trabajo en curso → 409; USDZ sin confirmar → 400;
  USDZ con un trabajo en curso → 409; encender `publicado` sin archivo → 409, y apagarlo, 200.
- `Spec026MenuPublico`, con `cache.clear()` y `addCleanup(cache.clear)` en `setUp`, como
  `BasePromociones` (`backend/menu/tests.py:283-288`): con el interruptor en No, `modelo_3d` es
  `null`; en Sí y sin publicar, `null`; en Sí, publicado y con archivo vigente, es la URL,
  también con el último trabajo en «procesando» o en «error» (S16, S13); nunca en una promo;
  apagar y encender el interruptor no cambia `publicado` (S22). El panel ve `modelo_3d_estado`
  con `?todas=1`, el público no. Se cuentan las consultas de `GET /api/platos/` con 20 platos
  con modelo (`assertNumQueries`), para descartar un N+1.

**Verificación manual.** Con `curl` y un token de administrador: subir un GLB real, ver el
202, consultar hasta «listo», publicar y verlo en `GET /api/platos/`.

**Hecha cuando.** S1, S5, S12, S13, S16, S18, S20 y S22 pasan, y el recorrido con `curl`
funciona.

### Etapa 4 — Configuración: interruptor general y textos (1 día)

**Objetivo.** Que exista el interruptor, que estén los textos de la AR y que los sí/no se
manejen como interruptores.

**Archivos.**

- `backend/configuracion/models.py:31-51`: `GRUPO_REALIDAD_AUMENTADA = "realidad-aumentada"` y
  su par `"Realidad aumentada"` en `GRUPOS`.
- `backend/configuracion/migrations/00NN_realidad_aumentada.py`: el `AlterField` de `grupo`
  con las nuevas opciones (como `0007_grupo_cobro.py:44-63`) y un `RunPython(crear, noop)` con
  el interruptor y los textos de la AR de la tabla de parámetros. Depende de la última
  migración de `configuracion` en ese momento (D29).
- `backend/configuracion/management/commands/cargar_configuracion_demo.py`: las tuplas de texto
  después de `:109`, y el interruptor en una lista aparte con `get_or_create` (K4).
- `frontend/src/components/Interruptor.vue` (nuevo): `defineModel()` booleano, props
  `etiqueta` y `ocupado`. Un `<button role="switch" :aria-checked>` de 44 px o más, con los
  colores del panel.
- `frontend/src/views/admin/AdminConfiguracion.vue`:
  - `:6`: borrar el comentario que ya no es cierto.
  - `:18-27`: `"realidad-aumentada": "Realidad aumentada"` en `ETIQUETAS_GRUPO`.
  - `:146-152`: el `<select>` del booleano pasa a `<Interruptor>`, con
    `alternarBooleano(p)` optimista y reversión, como en `AdminMenu.vue:341-350`.
  - `:166-169`: el botón «Guardar» no aparece en los booleanos.

**Pruebas automáticas.** `backend/configuracion/tests.py` (nuevo: `configuracion` no tiene
pruebas). `Spec026Parametros(TransactionTestCase)`, con `cache.clear()` y
`addCleanup(cache.clear)`. Lo que crea el `RunPython` de una migración no sobrevive en un
`TransactionTestCase`, que vacía las tablas al terminar cada prueba; por eso la prueba importa
la migración con `importlib` (precedente: `backend/nucleo/tests.py:100-112`), llama
`crear(apps, None)` y comprueba cada clave con su tipo, grupo, etiqueta y valor inicial (el
interruptor, en «no»). La llama dos veces, para probar que `get_or_create` no pisa un valor
cambiado. Además: `/api/configuracion/publica/` devuelve `"realidad-aumentada-activa": false`
como booleano, y `cargar_configuracion_demo` no cambia el tipo del interruptor ni lo apaga si
estaba encendido (K4).

**Verificación manual.** En el panel, Configuración → Realidad aumentada. Tocar el interruptor
lo guarda, y sin red vuelve atrás con un aviso. «Unificar estaciones» conserva su valor.

**Hecha cuando.** K1, K2 y K4 se cumplen. K3 se completa en la etapa 6, con los textos en el
cliente.

### Etapa 5 — Hoja de detalle del plato (2,5 días)

**Objetivo.** La decisión 5, para todos los platos, con o sin modelo. **No depende de la AR**:
trae su propia migración de textos y se puede construir primero y publicarse sola
(pregunta 17).

**Archivos.**

- `backend/configuracion/migrations/00NN_textos_hoja_detalle.py`: las cinco claves de la hoja,
  grupo `identidad`, orden desde 240, con `get_or_create`; depende de la última migración de
  `configuracion` en ese momento. Las mismas tuplas en `TEXTOS` de `cargar_configuracion_demo`.
- `frontend/src/lib/bloqueoScroll.js` (nuevo): `bloquearScroll()` y `liberarScroll()` con un
  contador, sobre `document.documentElement`. Así no choca con los tres componentes que hoy
  escriben `body.style.overflow` cada uno por su lado (`PromocionDetalle.vue:27,32`,
  `CarritoPanel.vue:244-245`, `BarraLateral.vue:68-71`).
- `frontend/src/components/HojaDetalle.vue` (nuevo):
  - Un `<dialog>` que se abre con `showModal()` al montar. Ocupa el viewport, es transparente y
    su `::backdrop` lleva `bg-tinta/55` y `backdrop-blur-sm`. Dentro, el panel con las clases
    de hoy (`PromocionDetalle.vue:44-47`): `max-h-[88dvh]`, `rounded-t-[26px]` que pasa a
    `sm:rounded-[26px]`, y `sm:max-w-[560px]`.
  - La zona de medios es `aspect-[16/10] w-full max-h-[45dvh]`, y la foto o el visor la llenan.
    Con el teléfono en horizontal (812 × 375), el marco heredado dejaría una foto de 350 px en un
    panel de 330 px, y el pie quedaría cortado.
  - Ranuras `medios`, la de por defecto y `pie`. Props `tituloId` (para `aria-labelledby`) y
    `textoCerrar`. Emite `cerrar`.
  - Escape llega como evento `cancel` del diálogo: se previene y se emite `cerrar`, para que
    Vue mande. **También escucha `close`:** Chrome puede saltarse `cancel`, o hacerlo no
    cancelable, si no hubo interacción con la página (la regla de CloseWatcher, que también
    rige el botón atrás de Android). Entonces el diálogo se cierra solo, y la hoja se da por
    cerrada igual.
  - Tocar fuera cierra solo si `pointerdown` y `click` cayeron los dos en el fondo; así,
    arrastrar el visor y soltar fuera no cierra.
  - Al cerrar, el foco va al botón del nombre del plato de origen
    (`#plato-<id> [aria-haspopup=dialog]`), nunca a la foto, que está oculta al lector.
  - Transición de Vue: en el teléfono el panel sube con `translate-y`; desde `sm`, escala y
    opacidad; el fondo, fundido. La regla global de `style.css:124-129` la corta con
    `prefers-reduced-motion`.
  - El pie lleva `pb-[calc(1rem+env(safe-area-inset-bottom))]`, como `CarritoPanel.vue:493`.
- `frontend/src/components/PlatoDetalle.vue` (nuevo): el contenido de un plato o una promo,
  con `esPromocion` (`frontend/src/lib/promociones.js`). Arriba, la foto `aspect-[16/10]` o la
  inicial, y el ícono de AR, que se completa en la etapa 6. El cuerpo: el plato con
  descripción, alérgenos, métricas y etiquetas, o la promo con su «Incluye», como
  `PromocionDetalle.vue:71-96`. El pie: «Agregar al pedido · N en el pedido» o «Agotado hoy».
  Props `plato`, `config`, `cantidad` y `vistaInicial`. Emite `agregar`, `cerrar` y `refrescar`.
- `frontend/src/components/PromocionDetalle.vue`: **se retira**. Su contenido pasa a
  `PlatoDetalle`.
- `frontend/src/lib/enlacePlato.js` (nuevo): `urlDelPlato(router, route, id, { vista })`,
  que devuelve `new URL(router.resolve({ name: route.name, params: route.params, query: {
  plato: id, ...(vista && { vista }) } }).href, location.origin).href`.
- `frontend/src/views/ClienteMenu.vue`:
  - `:12`: además `useRouter`. `:23`: la importación de `PromocionDetalle` cambia por
    `PlatoDetalle`.
  - `:39`: `promoAbierta` pasa a `platoAbierto = ref(null)`, que guarda **el objeto** para
    ver en vivo si se agota (como hoy, ver `:46-68`), y `abiertoDesdeLaPagina = ref(false)`.
  - `:89-92`: `agregarPromo` pasa a `agregarDesdeHoja(p)`: agrega y cierra.
  - Funciones nuevas. `abrirPlato(p)`: `router.push({ query: { ...route.query, plato: p.id } })`
    y `abiertoDesdeLaPagina = true`. `cerrarHoja()`: **no hace nada si la dirección ya no lleva
    `plato`** (la cerró el historial: así un `close` que llega tarde no retrocede dos veces ni
    saca al visitante del sitio); si la abrió la página, `router.back()`; si no,
    `router.replace` sin `plato` ni `vista` y `scrollIntoView` de la tarjeta (sin animación con
    `prefers-reduced-motion`). Y `watch(() => route.query.plato, sincronizar)`, que busca el
    plato en `platos.value` y nunca lo pide por id: `GET /platos/<id>/` no filtra las promos
    programadas (`backend/menu/views.py:79-99`).
  - `:154`: después de `cargando.value = false`, `sincronizar()` para la entrada por
    enlace. Si el id no está, el aviso `texto-plato-no-disponible`.
  - Tarjeta de promo: `:313-326` y `:365-368` pasan a `abrirPlato(p)`. La foto (`:313-316`)
    queda como la del plato, con `tabindex="-1"` y `aria-hidden="true"` y sin su `aria-label`
    fijo «Ver qué incluye …» (D13): el control accesible es el enlace «Ver qué incluye»
    (`texto-ver-promo`). `:349-351`: el nombre también abre la hoja (decisión 5).
  - Tarjeta de plato:
    - `:380-385`: `:id="`plato-${p.id}`"` y `scroll-mt-[162px]`, como los títulos (`:301`,
      `:377`).
    - `:390-397`: la foto o la inicial dentro de un `<button type="button" tabindex="-1"
      aria-hidden="true" @click="abrirPlato(p)">`.
    - `:399` y `:406`: `pointer-events-none` en las etiquetas y en el velo de agotado, como
      en la promo (`:328`, `:332`).
    - `:425-427` (y `:349-351` en la promo): `<h3 …><button type="button"
      aria-haspopup="dialog" …>{{ p.nombre }}</button></h3>`. Se conserva el encabezado. El
      botón tiene un área de 44 px por relleno y margen negativo (SPEC-022, regla 4).
    - `:415` (y `:341` en la promo): `:aria-label="`${p.nombre}: ${config['texto-agregar-al-pedido'] || 'Agregar al pedido'}`"`,
      para que cada «+» conserve el nombre de su plato.
  - `:568-575`: `<PlatoDetalle v-if="platoAbierto" …>` en lugar de `PromocionDetalle`.
- `pruebas/spec-026/requirements.txt`: `playwright==1.64.0` (versión exacta, de más de dos
  semanas; hoy Playwright no está en `backend/.venv` ni en `backend/requirements.txt`), y
  `python -m playwright install chromium`.
- `pruebas/spec-026/recorrido_hoja.py` (nuevo, fuera del producto): Playwright. Pide el token
  con `POST /api/auth/login/`, con usuario y clave de variables de entorno (`RECORRIDO_USUARIO`,
  `RECORRIDO_CLAVE`, y las de un usuario de cocina para H13), sin `django.setup()`:
  `backend/capturas_responsive.py:25-37` lo hace desde dentro de `backend/`, y desde
  `pruebas/` no encontraría `nucleo.settings` ni el `.env`.

**Decisiones de detalle.**

- La hoja de la promo conserva lo que muestra hoy. Solo cambian el marco y los textos que
  estaban escritos a mano («Agregar al pedido», «Cerrar»).
- Agregar desde la hoja la cierra, como `agregarPromo` hoy.
- `router.push` y no `replace` al abrir: así el botón atrás de Android cierra la hoja en vez
  de salir del sitio.

**Pruebas automáticas.** `recorrido_hoja.py`, a 320 × 568, 375 × 812, 768 × 1024, 812 × 375 y
1366 × 768 (los tamaños de `backend/capturas_responsive.py:47-53`):

1. Abre la hoja tocando la foto y tocando el nombre; el «+» agrega sin abrirla (H1, H2).
2. Revisa `role="dialog"` y el título (H3).
3. Escape, la ✕, tocar fuera y `page.go_back()` la cierran, y el foco vuelve al nombre del
   plato (H4).
4. Con Tab, el foco no sale del diálogo (H5).
5. `/?plato=<id>` y `/m/<codigo>?plato=<id>` la abren; al cerrar, la URL ya no lleva `plato`
   y la tarjeta queda a la vista (H6).
6. Un id que no existe muestra el aviso (H7).
7. Un plato agotado muestra «Agotado hoy» (H8).
8. Con `emulate_media(reduced_motion="reduce")`, la duración de la transición es casi 0
   (H9).
9. Inyecta `frontend/herramientas/diagnostico-responsive.js`, llama `window.__diag()` y exige
   `ov === 0`, `nCortado === 0` y `bajo44 === 0`, y que la ✕ y «Agregar al pedido» queden dentro
   del viewport (H10).
10. «Agregar al pedido» suma una unidad en el «+» y en el botón flotante, cierra la hoja y quita
    `plato` de la URL; al reabrirla, dice «· N en el pedido» (H12).
11. Con la hoja abierta, agota el plato por la API con el usuario de cocina: en 65 s o menos el
    pie dice «Agotado hoy» y la hoja sigue abierta (H13).
12. Cambia por la API el valor de cada clave de texto de la hoja y lo ve al recargar (H11).

**Verificación manual.** TalkBack en el Android y VoiceOver en el iPhone: la hoja se anuncia
como diálogo con el nombre del plato. El botón atrás de Android, con la hoja abierta desde la
tarjeta y desde un enlace: un solo toque la cierra y deja la página en el menú (H14). El gesto
atrás del iPhone. La hoja de una promo, con lo que incluye.

**Hecha cuando.** H1–H14 pasan en el recorrido y en el teléfono, y los criterios de
promociones de [[SPEC-023 - Promociones]] siguen cumpliéndose (sección «Cliente»).

### Etapa 6 — Visor 3D y realidad aumentada (2,5 días)

**Objetivo.** Las decisiones 6, 7 y 10 en el cliente, con carga diferida y sin CDN.

**Archivos.**

- `frontend/package.json`: `npm install --save-exact @google/model-viewer@4.4.0 three@0.183.2`.
  `three` no está hoy en el frontend. Se instala fijo en 0.183.2 porque model-viewer exige
  `^0.183.0` como dependencia par, y la última publicada (0.186.1) no entra en ese rango. Debe
  quedar una sola copia (`npm ls three`): con dos, falla Quick Look (#5113).
- `frontend/vite.config.js:8`: `vue({ template: { compilerOptions: { isCustomElement: (tag) =>
  tag === "model-viewer" } } })`. **No** `features.customElement`, que es para otra cosa.
- `frontend/src/lib/visor3d.js` (nuevo):

  ```js
  // SPEC-026 · ADR-010: el visor se descarga al pedirlo, una sola vez. Sus decodificadores
  // apuntan a esta misma instancia y no existen: el GLB que entrega el servidor nunca los
  // necesita (ADR-011). Si un modelo comprimido se colara, falla aquí en vez de ir a un CDN.
  const base = import.meta.env.BASE_URL;
  let carga;
  export function cargarVisor3D() {
    self.ModelViewerElement ??= {};
    self.ModelViewerElement.dracoDecoderLocation ??= `${base}decodificadores/draco/`;
    self.ModelViewerElement.ktx2TranscoderLocation ??= `${base}decodificadores/basis/`;
    self.ModelViewerElement.lottieLoaderLocation ??= `${base}decodificadores/lottie.js`;
    return (carga ??= import("@google/model-viewer"));
  }
  export const MODOS_AR = "webxr quick-look";
  ```

  Además:
  - `A11Y_ES`, el texto JSON **ya serializado** del atributo `a11y`, con las doce claves que
    lee model-viewer (`front`, `right`, `back`, `left`, `upper-front`, `upper-right`,
    `upper-back`, `upper-left`, `lower-front`, `lower-right`, `lower-back` y `lower-left`) más
    `interaction-prompt`, en español (pregunta 10). Las que falten se anuncian en inglés
    («View from stage …»).
  - `ETIQUETA_ANUNCIOS = "Anuncios del visor"`, para la región de anuncios.
  - `iosSinTamanoFijo()`: verdadero en un iPhone o iPad con iOS anterior a 15.5, según el
    agente de usuario (D10).
  - `arFallidaEnEstaVisita`, una variable de módulo que se marca cuando WebXR falla, igual que
    la de model-viewer: hasta recargar, la AR de Android no vuelve.
  - Meshopt queda sin activar: sin `meshoptDecoderLocation`, un GLB con meshopt no carga, y el
    servidor nunca entrega meshopt.
- `frontend/src/components/VisorModelo3D.vue` (nuevo): monta `<model-viewer>` después de
  `await cargarVisor3D()`, con:

  ```html
  <model-viewer :src :ios-src.attr="iosSrc" :poster :alt camera-controls touch-action="none"
                max-camera-orbit="auto 90deg auto"
                :ar="permiteAR" :ar-modes="MODOS_AR" ar-scale="fixed" ar-placement="floor"
                ar-usdz-max-texture-size="2048" :interaction-prompt="sinMovimiento ? 'none' : 'auto'"
                :a11y.attr="A11Y_ES" class="block h-full w-full"
                style="--progress-bar-color: var(--color-marca)">
    <button slot="ar-button" @click.stop.prevent="abrirAR" …>
      {{ preparando ? textos.preparando : textos.verEnTuMesa }}
    </button>
    <button slot="exit-webxr-ar-button" …>{{ textos.salir }}</button>
  </model-viewer>
  ```

  - `permiteAR = !iosSinTamanoFijo() || !!iosSrc`. Con `ar` en falso, model-viewer no habilita
    el botón; si quedara fijo, en un iOS viejo mostraría «Ver en tu mesa» junto al QR.
  - `touch-action="none"` (el valor por defecto de la 4.4.0): un deslizamiento vertical sobre
    el visor gira el plato, en vez de desplazar la hoja, que se desplaza arrastrando fuera del
    visor. `max-camera-orbit` deja la cámara sobre el plano de la mesa: por defecto llega a π y
    mostraría el fondo abierto del escaneo.
  - `abrirAR`, llamada en el mismo toque:

    ```js
    async function abrirAR() {
      preparando.value = true;
      try {
        await visor.value.activateAR();
      } catch {
        emit("ar-fallida");            // iPhone: no se pudo preparar el USDZ (no hay ar-status)
      } finally {
        preparando.value = false;
      }
    }
    ```

    `stopPropagation` impide que el clic llegue al contenedor de la ranura, que llamaría
    `activateAR()` otra vez sin atrapar su error. La ranura se sigue mostrando u ocultando sola.
  - `ar-status: failed` (el camino de WebXR, en Android) → marca `arFallidaEnEstaVisita` y
    emite `ar-fallida`.
  - **Si el equipo tiene AR** (D27): model-viewer lo decide de forma asíncrona (en Android
    espera `isSessionSupported`) y sin evento, así que leer `canActivateAR` en `load` es una
    carrera. Un `MutationObserver` sobre el atributo `class` de `.slot.ar-button`, en su shadow
    root (que es abierto), avisa cuando habilita o deshabilita la AR. En cada aviso, y 1 s
    después de `load`, se lee `canActivateAR`: si es verdadero, emite `con-ar` (sin QR); si a
    1 s sigue falso, `sin-ar`; si se vuelve verdadero después, `con-ar` quita el QR. Depende
    del marcado interno de la 4.4.0 (versión fija): el recorrido lo cubre.
  - Al montar: `visor.shadowRoot.querySelector('[role="region"]')?.setAttribute("aria-label",
    ETIQUETA_ANUNCIOS)`. model-viewer trae esa región con «Live announcements», en inglés, y
    `a11y` no la cambia.
  - Sin `auto-rotate` ni `xr-environment`: este último tiene problemas conocidos de luz.
  - El alto lo da el contenedor `aspect-[16/10] w-full min-w-0 max-h-[45dvh]`, porque el
    `:host` trae 300 × 150 px fijos.
  - Escucha `load`, `progress`, `error` y `ar-status`. `sinMovimiento` sale de
    `matchMedia("(prefers-reduced-motion: reduce)")`, como `useEntradaLateral.js:9-11`:
    model-viewer no lo consulta solo.
  - Props `src`, `iosSrc`, `poster`, `alt` y `textos`. Emite `con-ar`, `sin-ar`, `ar-fallida`
    y `error`. Lo usan el cliente y el panel.
- `frontend/src/components/PlatoDetalle.vue`:
  - El ícono de AR (un cubo entre corchetes en SVG, `viewBox="0 0 24 24"` y
    `stroke="currentColor"`, como `PromocionDetalle.vue:61-63`), arriba a la izquierda en
    `size-11`, con `aria-pressed` y `aria-label` desde `texto-ver-en-3d`. Va solo con
    `plato.modelo_3d`. Al tocarlo, `defineAsyncComponent(() => import("./VisorModelo3D.vue"))`
    reemplaza la foto; tocarlo otra vez vuelve a la foto aunque el modelo siga cargando (si la
    descarga se corta o no lo decide el navegador, *por verificar*).
  - Con `vistaInicial === "3d"` (desde el QR) entra directo al 3D, **solo si** el plato trae
    `modelo_3d`; si no, abre con la foto y sin aviso (A15).
  - Debajo: `texto-ar-instrucciones-3d`, `texto-ar-ayuda-mesa`, `texto-ar-aviso-presentacion`
    (si no está vacío), `texto-ar-cargando` (en una región `aria-live="polite"`) y
    `texto-ar-error` con `texto-reintentar`.
  - «Reintentar» emite `refrescar` (`ClienteMenu` llama `refrescarDisponibilidad()`) y vuelve a
    montar el visor con la URL que llegue. Si el plato ya no trae `modelo_3d`, vuelve a la foto y
    quita el ícono.
  - Si `plato.modelo_3d` cambia con la hoja en 3D, el visor se vuelve a montar con la URL
    nueva; si pasa a `null`, vuelve a la foto.
  - Con `ar-fallida`, o si `arFallidaEnEstaVisita` ya estaba marcada: `texto-ar-fallo-camara`,
    el QR y `texto-ar-volver-a-intentar`, que pide confirmación con `texto-ar-aviso-recarga`
    solo si hay algo en el pedido, y luego `location.replace(urlDelPlato(router, route,
    plato.id, { vista: "3d" }))`.
- `frontend/src/views/ClienteMenu.vue`, `aplicarDisponibilidad` (`:46-68`): copia también
  `plato.modelo_3d` y `plato.modelo_3d_usdz` en cada refresco. Así publicar, despublicar,
  reescalar, reemplazar, quitar y el interruptor llegan a los menús abiertos.

**Decisiones de detalle.**

- Android usa solo WebXR (D9). Si el autor quiere Scene Viewer de respaldo, se agrega al final
  de `MODOS_AR`, y entonces hay que probar que su `#model-viewer-no-ar-fallback` y su
  `history.back()` no cierren la hoja.
- El GLB lo descarga el navegador del cliente. Las dos listas de modos lo bajan una sola vez.

**Pruebas automáticas.** Se amplía `recorrido_hoja.py`:

1. Hasta tocar el ícono no hay peticiones a `model-viewer` ni a `.glb`; con `/?plato=<id>`
   tampoco; con `/?plato=<id>&vista=3d`, sí (R1).
2. Después, `model-viewer` tiene `ar-scale="fixed"`, `ar-modes="webxr quick-look"`, un `alt` en
   español, el JSON de `a11y` con las doce posiciones y la región de anuncios con su etiqueta
   en español (A11).
3. Con `reduced_motion="reduce"`, `interaction-prompt="none"` (A11).
4. **R4:** con `page.route` se sirve un plato cuyo `modelo_3d` apunta a un GLB de prueba con
   `KHR_draco_mesh_compression` (de `fabricar.mjs`). Se exige una petición a
   `/decodificadores/draco/…`, que responde 404, y ninguna a `gstatic.com` ni a `jsdelivr.net`.
   Sin esto, la prueba pasaría aunque la configuración de los decodificadores estuviera mal.
5. Un `.glb` roto, servido por `page.route`, muestra el error y «Reintentar», y «Reintentar»
   vuelve a pedir `GET /api/platos/` (A10).
6. Tocar otra vez el ícono mientras el modelo carga vuelve a la foto (A13).
7. `?plato=<id>&vista=3d` de un plato sin modelo abre con la foto, sin aviso (A15).
8. Con el agente de usuario de un iPhone con iOS 15.4 y sin USDZ propio, `ar` queda en falso y
   aparecen el aviso y el QR (A16).
9. Cambia por la API el valor de cada clave de texto de la AR y lo ve al recargar (H11, K3).

Además, `npx vite build` con el tamaño gzip del JavaScript inicial contra la línea base de la
etapa 0 (R2), y `npm ls three` muestra una sola copia.

**Verificación manual.** En el PC, ratón, rueda y flechas (A2). En el Android, «Ver en tu
mesa» y la mesa (A3), y el permiso de cámara negado (A8). En el iPhone, Quick Look (A4) y el
GLB con KTX2 cargado a mano (A8). Las mediciones completas van en la etapa 9.

**Hecha cuando.** A1, A2, A10, A11, A13, A15, A16, R1, R2 y R4 pasan, y A3 y A4 funcionan en un
primer intento con un modelo subido por `curl`.

### Etapa 7 — Administración (2,5 días)

**Objetivo.** Las decisiones 1 (guía), 9, 10 y 13 en el panel.

**Archivos.**

- `frontend/src/api/modelo3d.js` (nuevo): `obtenerModelo3D(id)`; `subirModelo3D(id, archivo,
  { alProgresar, senal })`, con `onUploadProgress` y un `AbortController`;
  `publicarModelo3D(id, publicado)`; `corregirMedida(id, eje, cm)`; `quitarModelo3D(id)`;
  `subirUsdz(id, archivo, opciones)`; `quitarUsdz(id)`.
- `frontend/src/components/AdminModelo3D.vue` (nuevo): la tarjeta, con el molde de
  `AdminMenu.vue:739-749` (`mb-4 rounded-xl border border-panel-borde bg-panel-alt/35 p-3`):
  - Arriba, una línea: «Lo que haces aquí se guarda al instante; no depende de Guardar ni de
    Cancelar» (P16). Precedente: las observaciones del plato, que ya se guardan así
    (`AdminMenu.vue:38-44`).
  - La píldora de estado, con el molde de `ESTADOS_PROMOCION` (`AdminMenu.vue:409-412`).
  - El archivo: `accept=".glb,model/gltf-binary"`. Si un teléfono deshabilita el `.glb` en el
    selector, se quita `accept` y se revisa en código (P11).
  - El progreso y «Cancelar». La consulta cada 3 s mientras está pendiente o procesando, que
    se detiene al cerrar.
  - Con `procesador_activo` en falso y un trabajo pendiente: «El procesamiento está detenido:
    avisa a quien administra el servidor», en lugar de «Optimizando…» (P15).
  - `VisorModelo3D` como vista previa, con el poster de la foto. Mientras se procesa un archivo
    nuevo, sigue mostrando el vigente, con la nota «Se está optimizando un archivo nuevo:
    cuando termine, reemplazará a este y quedará sin publicar».
  - La caja medida dibujada sobre el modelo, con las cotas de su ancho y su fondo: hotspots de
    model-viewer con `getDimensions()` y `getBoundingBoxCenter()`, como su ejemplo de cotas
    (P3).
  - «Mide A × F × A cm», triángulos, peso y avisos, incluidos el de medida rara y el de ancho y
    fondo que difieren más de un 15 % (P13).
  - El formulario de medida: un selector de eje y los cm, con la vista previa proporcional de
    las otras dos.
  - `<details>` con el USDZ propio, su casilla de confirmación y el aviso de que se quita al
    cambiar el GLB (P12).
  - `<Interruptor>` «Publicar en AR»: no se puede encender sin archivo vigente; apagar se
    permite siempre (P5).
  - «Reemplazar» y «Quitar», con `confirm()` (precedente: `AdminCobro.vue:191`). Reemplazar uno
    publicado avisa que el nuevo quedará sin publicar, y si hay USDZ propio, que se quitará
    (P12, P13).
  - El aviso de interruptor apagado, con el molde de `AdminEstaciones.vue:100-112`, leído
    como en `:28-34`.
  - Los errores: 413 da «pesa más de N MB»; 400 o 409, el `detalle`; sin respuesta, «No se
    pudo subir». **Nunca** se muestra el cuerpo HTML (P7).
  - Expone si hay una subida en curso, para que el formulario pida confirmar antes de cerrarse
    y la cancele con el `AbortController` (P16).
- `frontend/src/components/GuiaCaptura3D.vue` (nuevo): la guía completa de la spec §10 (qué se
  necesita, los 12 pasos numerados, cómo exportar en cada app, los errores comunes y la
  inocuidad), con su fecha de revisión y el peso máximo desde `limites` (P8).
- `frontend/src/views/admin/AdminMenu.vue`:
  - `:19-21`: importar `AdminModelo3D`.
  - Después de `:774`: `<AdminModelo3D v-if="editando.tipo === 'plato'" :plato-id="editando.id"
    :foto="editando.foto" @cambio="cargar" />`. Sin id, muestra «Disponible después de
    guardar», como `:809-811`.
  - `editarPlato` (`:208-215`): copiar también `foto`, para el poster.
  - `:573`: `@click.self` pasa a un cierre que exige `pointerdown` y `click` sobre el fondo
    (D14, P9) y que, con una subida en curso, pide confirmar (P16).
  - `:528-531`: la píldora 3D junto al nombre, con `modelo_3d_estado` y `modelo_3d_publicado`
    (P10).

**Decisiones de detalle.** Las llamadas del modelo van aparte de `guardarPlato`
(`frontend/src/api/menu.js:52-62`): así no se heredan el doble guardado ni el plato duplicado
cuando falla la foto. El modal del formulario conserva su ancho (`sm:max-w-lg`, `:575`): un
visor de unos 480 × 300 basta para revisar.

**Pruebas automáticas.** Lo del servidor ya está cubierto (etapas 1 a 3). Se agrega
`pruebas/spec-026/recorrido_panel.py` (Playwright): sube un GLB fabricado, espera «Listo» (con
el procesador corriendo), corrige el ancho, publica y lo comprueba en `GET /api/platos/`.
Arrastrar fuera del formulario no lo cierra (P9). Cerrar y reabrir el formulario mientras
procesa muestra el estado al día (P14). Con el procesador detenido, la tarjeta muestra el aviso
en 30 s o menos (P15). Cerrar el formulario a mitad de una subida pide confirmación, y después
no queda ninguna fila pendiente (P16).

**Verificación manual.** En el Android: subir un `.glb` desde Descargas, con progreso y
cancelación, y abrir AR desde la vista previa. En el iPhone: elegirlo desde Archivos y abrir
Quick Look desde la vista previa, también con un USDZ propio (P11). Simular un 413 con un
archivo grande.

**Hecha cuando.** P1–P16 se cumplen.

### Etapa 8 — Insignia 3D y QR para equipos sin AR (0,75 días)

**Objetivo.** Las decisiones 8 y 14.

**Archivos.**

- `frontend/src/views/ClienteMenu.vue`, en la `<figure>` del plato (`:387-421`), antes del
  velo de agotado (`:406`): `<span v-if="p.modelo_3d" class="pointer-events-none absolute
  bottom-1.5 left-1.5 … md:bottom-3.5 md:left-3.5">`, con el cubo y
  `config["texto-insignia-3d"] || "3D"`. Insignia del sistema: `bg-lienzo`, `text-marca`, 9
  a 10 px en mayúsculas, como las etiquetas de `:400-403`. Así queda bajo el velo cuando el
  plato está agotado.
- `frontend/src/components/PlatoDetalle.vue`: con `sin-ar`, el bloque con
  `texto-ar-no-compatible` y el QR; con `ar-fallida`, el de la cámara (etapa 6), también con el
  QR. El QR sale de `await import("qrcode")` y
  `QRCode.toDataURL(urlDelPlato(router, route, plato.id, { vista: "3d" }), { errorCorrectionLevel: "M", margin: 2, scale: 8 })`:
  negro sobre blanco, el valor por defecto de la librería, como `AdminMesas.vue:71` y
  `CarritoPanel.vue:141`. Con un tema oscuro o de poco contraste, tomar los colores del tema
  podría dejarlo ilegible, y `qrcode` solo acepta colores en hexadecimal. Su `alt` sale de
  `texto-ar-qr`.
- Si se acepta la pregunta 24: en una pantalla táctil (`matchMedia("(pointer: coarse)")`), bajo
  el QR van `texto-ar-copiar-enlace` (`navigator.clipboard.writeText`, que exige HTTPS; al
  copiar, `texto-ar-enlace-copiado` un momento) y `texto-ar-abrir-en-navegador`.

**Decisiones de detalle.** El QR lleva la mesa si la URL actual la lleva (pregunta 11). En el
PC de desarrollo, el QR solo sirve si se entró por `https://fedora.<tailnet>.ts.net`, no por
`localhost`: está en el guion. Es la misma limitación de `AdminMesas.vue:65-71`.

**Pruebas automáticas.** En `recorrido_hoja.py`: la insignia aparece solo con `modelo_3d`;
tocar sus coordenadas abre la hoja (la foto recibe el toque); a 320 px no se cruza con el «+»
ni con las etiquetas (se comparan los `getBoundingClientRect`) (A12). En Chromium de
escritorio, el bloque del QR aparece después de `load` y el QR es negro sobre blanco (A7).

**Verificación manual.** Escanear el QR del PC con los tres teléfonos (A7). Firefox para
Android y la app de Google en iOS (A17, si se acepta la pregunta 24).

**Hecha cuando.** A7, A8 y A12 se cumplen (y A17, si se acepta la pregunta 24).

### Etapa 9 — Pruebas de punta a punta y matriz de dispositivos (3 días, con arreglos)

**Objetivo.** Marcar cada criterio de SPEC-026 con evidencia, o dejarlo sin marcar con la
razón.

- `python manage.py test` completo, `npm test` en `backend/herramientas/modelos3d/`, y los
  dos recorridos de `pruebas/spec-026/`.
- **Los escaneos reales del autor** (cambiado el 2026-10-28): lo que la 0.B anotaba por
  escaneo (peso, triángulos, texturas, orientación, códigos del validador, normales,
  materiales, tiempo y memoria del optimizador), y con eso se recalibran los límites de la
  pregunta 5 en la spec.
- La [[#Plan de pruebas en dispositivos|matriz de dispositivos]], completa, con esos platos,
  y A5 medido contra el plato servido.
- La red limitada («Fast 4G» y «Slow 4G» en DevTools, y datos móviles reales en el Android): el
  menú carga igual que antes; el poster y el progreso; el tiempo hasta ver el modelo de 5 MB
  contra la N de R5.
- TalkBack y VoiceOver sobre la hoja y el visor.
- Se escriben en SPEC-026 el callout «Cómo se verificó (fecha)» y en la bitácora del día lo que
  salió al construir, con las medidas de A5.

**Hecha cuando.** Todos los criterios están marcados, o sin marcar con la razón (precedente:
`SPEC-003:92-98`), y la spec pasa a Implementada.

### Etapa 10 — Preparación de producción (1,25 días)

> [!note] Fuera de esta tanda (decidido el 2026-10-28)
> Se hace con el paso a producción, que todavía no tiene spec. Hasta entonces esta sección
> y el [[#Plan de producción]] quedan como referencia.

**Objetivo.** Dejar probado, fuera del VPS (que no tiene spec todavía), lo que la AR le exige
al servidor. Lo que sigue va al [[#Plan de producción]] y a la futura spec del paso a
producción.

- Un **ensayo de nginx en Docker**, con una configuración temporal fuera del producto, sobre
  el `MEDIA_ROOT` de desarrollo. `curl -I` de un `.glb` debe dar `Content-Type:
  model/gltf-binary`, `Cache-Control: public, max-age=31536000, immutable`,
  `X-Content-Type-Options: nosniff` y las cabeceras de seguridad del `server`. Lo mismo para un
  `.usdz`, con `model/vnd.usdz+zip`. Subir un archivo más grande que el límite debe dar 413 de
  nginx, y el panel debe mostrarlo en palabras.
- **Node desde cero:** en un contenedor `node:24-bookworm-slim`, `npm ci --omit=dev` y
  `npm test` en `backend/herramientas/modelos3d/`. Prueba que el lockfile reproduce todo y que
  sharp trae su binario para linux-x64.
- `DJANGO_DEBUG=False` con `DJANGO_PROXY_HTTPS=True` detrás de ese nginx: las URLs salen con
  `https://` y `/media` lo sirve nginx.
- **El procesador como servicio:** la unidad de systemd del plan de producción, probada en el
  PC con `systemd-run --user` (*por verificar*) o, si no, como proceso suelto, con un reinicio
  a mitad de un trabajo (S15). Además:
  - dos instancias de prueba, con usuarios distintos y el mismo candado: el segundo procesador
    no toma trabajo mientras el primero procesa, cada archivo termina en su propio
    `MEDIA_ROOT`, y los dos arrancan después de reiniciar el equipo (tmpfiles.d);
  - el procesador no puede abrir una conexión a una IP externa (lo prueba un script que lo
    intenta).
- **Restaurar un respaldo** en una instancia nueva y abrir en 3D un plato publicado; un modelo
  que estaba en espera queda en error con su mensaje (S24).

**Hecha cuando.** La lista se cumple y la sección de producción de este plan queda lista para
copiarse a la spec del paso a producción.

## Dependencias entre etapas y estimación

```
0 HTTPS + prueba técnica ─► 1 Modelo ─► 2 Procesamiento ─► 3 API ──┐
                  (con modelos de muestra)                          │
                                          4 Configuración ──────────┼─► 6 Visor y AR ─► 7 Panel ─► 8 Insignia y QR ─► 9 Pruebas y escaneos reales
                                                                                                            (10 Producción y Django 5.2: después)
                                          5 Hoja de detalle ────────┘
```

- **Camino crítico de esta tanda:** 0 → 1 → 2 → 3 → 6 → 7 → 8 → 9. La 10 y Django 5.2 van
  después, con el paso a producción (decidido el 2026-10-28).
- **La etapa 4** no depende de las anteriores (su migración es de `configuracion`, no de
  `menu`). Conviene hacerla antes de la 3, para la verificación manual; las pruebas de la 3
  crean el parámetro por su cuenta.
- **La etapa 5** no depende de la AR: trae su propia migración de textos (D29) y puede ir
  primero o en paralelo, y publicarse sola (pregunta 17). La migración de configuración que se
  construya primero es la 0009.
- **La etapa 9** necesita el HTTPS de la 0 y los platos que escanea el autor.
- **Dependencias externas:** los escaneos del autor (etapa 9), acordados con el
  restaurante; un Android que esté en la lista de ARCore (si no, se consigue otro antes de la
  etapa 6); los certificados HTTPS activados en Tailscale (etapa 0).

| Etapa | Días |
|---|---|
| Después — Django 5.2 LTS (fuera de esta tanda) | (1,5) |
| 0 — HTTPS de desarrollo y prueba técnica con modelos de muestra | 1 |
| 1 — Modelo, migración y validación | 1,25 |
| 2 — Procesamiento | 3 |
| 3 — API | 1,5 |
| 4 — Configuración e interruptor | 1 |
| 5 — Hoja de detalle | 2,5 |
| 6 — Visor 3D y AR | 2,5 |
| 7 — Administración | 2,5 |
| 8 — Insignia y QR | 0,75 |
| 9 — Pruebas de punta a punta y arreglos | 3 |
| 10 — Preparación de producción (fuera de esta tanda) | (1,25) |
| Documentación (spec, bitácora, `Inicio`, `Stack`, `Glosario`) | 0,5 |
| **Total de esta tanda** | **≈ 19 días** (≈ 20,5 con producción, ≈ 22 con Django 5.2) |

El borrador del plan estimaba 17 días. La revisión del 2026-10-28 sumó trabajo real: la
conversión de materiales y normales, el tiempo de gracia, el latido, el barrido de huérfanos,
el fallo de la cámara, la hoja en horizontal, la detección de AR sin carrera, la caja medida en
el panel, más criterios y pruebas, y dos días de cocina en vez de uno. Las respuestas del
autor del 2026-10-28 lo bajaron a unos 19: sin sesión de cocina en la etapa 0, y sin la
etapa 10 ni Django 5.2 en esta tanda.

## Plan de pruebas en dispositivos

**Equipos** (decisión 3): **AND**, el Android con Chrome (en la lista de ARCore; pregunta 25);
**IPH**, el iPhone normal con Safari (iOS ≥ 15.5), y además Chrome para iOS; **PRO**, el iPhone
Pro con LiDAR y Safari; **PC**, Chrome y Firefox de escritorio. Todos entran por
`https://fedora.<tailnet>.ts.net`.

**Platos:** los tres de la etapa 0 (seco, con salsa, en bol), uno sin modelo y uno agotado.
**Para medir:** una regla y el plato real servido al lado.

| Caso | AND | IPH | PRO | PC | Criterio |
|---|---|---|---|---|---|
| M1 Foto y nombre abren la hoja; «+» agrega sin abrir | ✓ | ✓ | ✓ | ✓ | H1, H2 |
| M2 Atrás (botón o gesto) cierra la hoja con un solo toque y deja la página en el menú, también si se abrió desde un enlace | ✓ | ✓ (gesto) | ✓ | ✓ | H4, H6, H14 |
| M3 Ícono de AR solo en platos publicados, con el interruptor en Sí | ✓ | ✓ | ✓ | ✓ | A1 |
| M4 Girar y acercar en el visor (dedos, ratón, rueda, flechas); la cámara no baja de la mesa | ✓ | ✓ | ✓ | ✓ | A2 |
| M5 «Ver en tu mesa» abre la AR | WebXR | Quick Look | Quick Look | — (QR) | A3, A4 |
| M6 El plato se apoya en una mesa (lisa y con mantel con textura), sin flotar ni hundirse | ✓ | ✓ | ✓ (LiDAR) | — | A3, A4 |
| M7 Tamaño real con regla (procedimiento abajo) | ✓ | ✓ | ✓ | — | A5 |
| M8 Pellizcar en AR no escala; acercar el celular sí deja ver de cerca | ✓ | ✓ | ✓ | — | A6 |
| M9 QR del PC → ese plato ya en 3D | escanea | escanea | escanea | muestra | A7 |
| M10 Sin AR: aviso y QR (Firefox Android; app de Google en iOS) | Firefox | app de Google | — | ✓ | A7, A17 |
| M10b Enlace del plato abierto desde el navegador interno de una app (Instagram o Facebook): aviso y QR | ✓ | — | — | — | A7 |
| M11 USDZ propio frente al generado | — | ✓ | ✓ | — | A9 |
| M12 Tiempo de conversión del USDZ (s) y si Quick Look abre al primer toque con el plato más pesado | — | medir | medir | — | Riesgos RG9 y RG27 |
| M13 Reducir movimiento («Quitar animaciones» / «Reducir movimiento») | ✓ | ✓ | — | ✓ (emulado) | H9, A11 |
| M14 Lector de pantalla (TalkBack / VoiceOver): hoja, visor y región de anuncios en español | ✓ | ✓ | — | — | H4, A11 |
| M15 Red lenta: el menú no baja nada del 3D; poster, progreso y tiempo contra R5 | datos móviles | — | — | Fast 4G y Slow 4G | R1, R5, A10 |
| M16 Panel: subir un .glb desde la app de escaneo, con progreso y cancelación | ✓ | ✓ (Archivos) | ✓ | ✓ | P2, P11 |
| M17 Panel: vista previa con la caja medida, en AR, y comparación con el plato real | ✓ | ✓ | ✓ | — | P3 |
| M18 Los cinco tamaños de H10, incluido el teléfono en horizontal | emulado | emulado | — | ✓ | H10 |
| M19 Plato agotado: hoja, 3D y sin agregar | ✓ | ✓ | — | ✓ | H8 |
| M20 Interruptor en No: ni insignias ni íconos | ✓ | — | — | ✓ | S16 |
| M21 WebXR dentro de la hoja: el botón «Salir» y su capa no se recortan | ✓ | — | — | — | A3 |
| M22 Chrome para iOS: Quick Look con el USDZ generado | — | ✓ | — | — | A4 |
| M23 La cámara del escáner del mesero funciona por HTTPS | ✓ | ✓ | — | — | E1 |
| M24 Carrito con 3 platos, AR del plato más pesado, volver: el pedido sigue igual. En el Android, el botón atrás dentro de la AR solo sale de la AR | ✓ | ✓ | ✓ | — | A3, A4; pregunta 21 |
| M25 Negar el permiso de cámara: aviso de cámara, otro plato igual, «Volver a intentar» con aviso si hay pedido | ✓ | — | — | — | A8 |
| M26 Con la hoja abierta: reescalar desde el panel y apagar el interruptor | ✓ | — | — | — | A14 |

**Procedimiento para M7 (A5):** el plato servido sobre la mesa, con una regla real apoyada al
lado; en AR, el modelo junto a la misma regla. Se lee en la pantalla el ancho del modelo (el
lado mayor, si no es redondo) contra la regla, y con la misma regla el del plato real. Por plato
se prueban dos modelos: uno de KIRI sin LiDAR, corregido en el panel, y uno de Object Capture sin
corregir; en los iPhone, con el USDZ generado y con uno propio. Las medidas van a la bitácora.
Si falla en un solo equipo, es un problema del visor de ese equipo; si falla en todos, es la
escala del archivo (etapa 2).

## Plan de producción

Hoy no hay spec de producción ([[Preguntas Abiertas]]). Esto es lo que la AR le exige, para
copiarlo a esa spec. Las rutas `/srv/menuflow/<instancia>/` son ilustrativas.

**1. HTTPS obligatorio.** WebXR solo corre en un contexto seguro. Sin HTTPS no hay AR en
Android. nginx fija `proxy_set_header X-Forwarded-Proto $scheme;` (pisa lo que mande el
cliente), y la instancia lleva `DJANGO_PROXY_HTTPS=True`.

**2. Node en el servidor** (decisión 11). Un Node LTS (24) para todas las instancias, y por
instancia `npm ci --omit=dev` en `backend/herramientas/modelos3d/`. Se comprueba con
`node --input-type=module -e "await import('sharp')"`. sharp trae binarios para linux-x64
(glibc ≥ 2.28 o musl ≥ 1.2.5, con SSE4.2). `MODELO_3D_NODE` con ruta absoluta
(`/usr/bin/node`). Si el backend se mete algún día en un contenedor, la imagen lleva Python y
Node.

**3. El procesador, como servicio por instancia.** Con `ProtectSystem=strict`, todo el sistema
de archivos queda de solo lectura salvo `/dev`, `/proc`, `/sys` y lo que diga
`ReadWritePaths` (systemd.exec). Por eso el candado común va en `/run/menuflow`, que está en esa
lista; como `/run` es tmpfs y cada instancia corre con su propio usuario, tmpfiles.d lo vuelve
a crear en cada arranque con un grupo común:

```ini
# /etc/tmpfiles.d/menuflow.conf
d /run/menuflow 2770 root menuflow -
f /run/menuflow/modelos3d.lock 0660 root menuflow -
```

```ini
# /etc/systemd/system/menuflow-modelos3d@.service
[Unit]
Description=MenúFlow — procesador de modelos 3D (%i)
After=network.target postgresql.service

[Service]
User=menuflow-%i
SupplementaryGroups=menuflow
WorkingDirectory=/srv/menuflow/%i/backend
EnvironmentFile=/srv/menuflow/%i/.env
ExecStart=/srv/menuflow/%i/backend/.venv/bin/python manage.py procesar_modelos_3d --esperar
Restart=always
RestartSec=5
Nice=10
MemoryMax=3G
TimeoutStopSec=30
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/srv/menuflow/%i/backend/media /srv/menuflow/%i/backend/privado /run/menuflow
# Sin red, salvo la base de datos local. Si PostgreSQL vive en otra máquina, su IP va en IPAddressAllow.
IPAddressDeny=any
IPAddressAllow=localhost
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6

[Install]
WantedBy=multi-user.target
```

`MemoryMax` es el tope real de memoria: cubre al proceso de Python y a su Node hijo, con los
búferes, el WASM de meshoptimizer y Draco y la memoria nativa de sharp, que el
`--max-old-space-size` de Node no cuenta. Con varias instancias en el VPS,
`MODELO_3D_CANDADO=/run/menuflow/modelos3d.lock`, común a todas, procesa de a un modelo en todo
el servidor. Así la memoria no se multiplica.

**4. nginx.** Su `mime.types` de serie **no** trae `glb` ni `usdz` (revisado en
`nginx/conf/mime.types` el 2026-10-28). Dos bloques `types` en el mismo nivel se suman (si una
extensión se repite, gana la última y nginx avisa), así que basta declararlos una vez:

```nginx
# En http {}, una sola vez, justo después de: include /etc/nginx/mime.types;
types { model/gltf-binary glb; model/vnd.usdz+zip usdz; }

location ^~ /media/platos/modelos/ {
    alias /srv/menuflow/<instancia>/backend/media/platos/modelos/;
    add_header Cache-Control "public, max-age=31536000, immutable" always;
    add_header X-Content-Type-Options nosniff always;
    # Un add_header en esta location anula todos los que el server hereda (HSTS y demás):
    # hay que repetir aquí las cabeceras de seguridad que defina la spec de producción.
    include snippets/cabeceras-seguridad.conf;
}
location ~ ^/api/platos/\d+/modelo-3d/(usdz/)?$ {
    client_max_body_size 105m;          # = MODELO_3D_PESO_MAXIMO_MB + margen del multipart
    proxy_request_buffering on;         # el worker de Django no espera una subida lenta
    proxy_read_timeout 60s;             # la petición solo valida; el proceso va aparte
    proxy_pass http://127.0.0.1:<puerto>;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

La caché larga es segura porque **cada archivo nuevo tiene un nombre nuevo** y nunca se
sobrescribe. Un archivo reemplazado se sigue sirviendo durante la gracia y después se borra. El
gzip para `model/gltf-binary` es opcional: en las texturas JPEG ahorra poco, y la geometría se
medirá en la etapa 10.

**5. Django.** `DJANGO_DEBUG=False`; `FILE_UPLOAD_TEMP_DIR` en disco, por instancia (`/tmp`
puede ser RAM); los `MODELO_3D_*`; y `MODELO_3D_PESO_MAXIMO_MB` igual al
`client_max_body_size` menos el margen.

**6. Sin decodificadores que servir.** Sus direcciones apuntan a la instancia, pero no existen
(D26): el GLB servido nunca los usa. Ninguna petición va a gstatic ni a jsDelivr (R4).

**7. Respaldo y disco.** El respaldo de la carpeta de medios ([[SPEC-009 - Portabilidad Multi-restaurante]],
regla 4) ahora incluye `platos/modelos/`, unos 3 a 10 MB por plato. `backend/privado/` **no** se
respalda: es transitorio. Por eso, al restaurar, un modelo que estaba en espera queda en error
con «El archivo subido se perdió; súbelo de nuevo» (S24). Para estimar el disco: 40 platos × 10
MB = 400 MB por restaurante, en el peor caso.

**8. Vigilancia.** Los errores del procesador van al journal (`journalctl -u
menuflow-modelos3d@<instancia>`) y el administrador los ve en el panel. Si el servicio no corre,
la tarjeta del modelo lo dice en 30 s o menos (S23, P15). `procesar_modelos_3d --pendientes`,
ejecutado a mano, vacía la cola, y `--limpiar` borra retirados vencidos y huérfanos.

**9. Actualizaciones.** model-viewer y three se actualizan juntos (dependencia par) y con
versión exacta. Después: recorridos, `npm ls three` y la matriz reducida (M5, M7, M8, M22). La
observación de la ranura del botón y la etiqueta de la región de anuncios dependen del marcado
interno de model-viewer: se revisan en cada actualización. Hay que seguir los issues #5210,
#5150 y #5113, y la 4.0 enseñó que hay versiones con cambios de aspecto.

**10. CSP, si algún día se pone una.** Necesita `blob:` para el USDZ generado, y lo que pidan
model-viewer y three en ese momento *(por verificar al escribirla)*.

**11. Django 5.0.14 no tiene soporte.** Se pasa a 5.2 LTS después de esta spec y antes de
abrir esta subida en un servidor público (pregunta 16, decidida el 2026-10-28).

## Riesgos

| # | Riesgo | Mitigación | Dónde |
|---|---|---|---|
| RG1 | Scene Viewer está roto (#5210, 2026-10-26) | Fuera de los modos. WebXR es la vía de Android | D9, etapa 6 |
| RG2 | En WebXR, manipular objetos pequeños es incómodo: el anillo mínimo es de 0,105 m (#5150) | El tamaño fijo reduce la necesidad de manipular; la ayuda dice «acércate». Se mide en M6 y M8 | Etapa 9 |
| RG3 | ARCore no detecta mesas lisas o brillantes | La ayuda pide apuntar a una superficie con textura (un mantel, el borde de la mesa). Se prueba en M6 | Etapa 9 |
| RG4 | Escaneos malos de comida (salsas brillantes, vidrio, vapor, hielo) | La guía, la revisión obligatoria antes de publicar (decisión 13) y la prueba técnica con tres tipos de plato | Etapas 0 y 7 |
| RG5 | La escala de un escaneo sin LiDAR sale mal, o se mide otra cosa que la caja | Las medidas a la vista con la caja dibujada, la guía que pide el ancho total, la corrección por un eje y los avisos | Etapas 2 y 7 |
| RG6 | Escaneos torcidos o con otro eje hacia arriba | Se ve en la vista previa antes de publicar. La etapa 0 decide si hace falta rotar | Etapa 0 |
| RG7 | Memoria y tiempo del proceso con escaneos de 100 MB | Topes de peso, de píxeles, de tiempo y de heap; `MemoryMax` del servicio como tope real; candado común en el VPS; calibrado en la etapa 0 | Etapas 0, 2 y 10 |
| RG8 | sharp sin binario para la plataforma del servidor | Ensayo en contenedor (etapa 10) y glibc ≥ 2.28 | Etapa 10 |
| RG9 | En el iPhone, el USDZ generado infla las texturas a PNG y tarda en cada toque | `ar-usdz-max-texture-size` y texturas ≤ 2048, medido en M12. Plan B: el USDZ propio | Etapas 6 y 9 |
| RG10 | La app de Google en iOS no ofrece AR | Aviso y QR, como cualquier equipo sin AR (M10; pregunta 24) | Etapa 8 |
| RG11 | Contenido mixto: URLs `http://` detrás de un proxy HTTPS | `DJANGO_PROXY_HTTPS` y la prueba S17 | Etapa 0 |
| RG12 | El visor pesa unos 289 KB gzip | Carga diferida (R1 de la spec) | Etapa 6 |
| RG13 | Dos copias de three rompen Quick Look (#5113) | Versión exacta y `npm ls three` | Etapa 6 |
| RG14 | Django 5.0 sin parches de seguridad | Django 5.2 después de esta spec, antes de producción (pregunta 16) | Después |
| RG15 | Subidas grandes por el Wi-Fi del restaurante | Progreso, cancelar, reintentar y 100 MB como máximo | Etapa 7 |
| RG16 | El celular de prueba sin Tailscale conectado, con el «DNS privado» de Android activado (no resuelve MagicDNS; fuente: foro de Tailscale), o el nombre de la máquina en los registros públicos de certificados | Está en el guion; el autor ya aceptó lo último al elegir `tailscale serve` | Etapa 0 |
| RG17 | El token se guarda por origen: en el `https://` hay que volver a iniciar sesión | Está en el guion | Etapa 0 |
| RG18 | El formulario del panel se cerraba al soltar fuera | El cierre exige que el toque empiece en el fondo | Etapa 7 |
| RG19 | Más de 100 parámetros o platos no llegan (`page_size` se ignora, `settings.py:135-136`) | Con las 25 claves nuevas quedan unos 86 parámetros. Pendiente aparte | Pendientes |
| RG20 | Inocuidad: escanear comida que se va a servir | La guía: nada no comestible y 2 horas como máximo | Etapa 7 |
| RG21 | Una actualización de model-viewer cambia el aspecto (como la 4.0) | Versión exacta y revisión de la matriz reducida al actualizar | Producción §9 |
| RG22 | La capa de WebXR dentro de `<dialog>` se recorta o se oculta *(por verificar)* | M21. Plan B: abrir el visor a pantalla completa, fuera del diálogo | Etapas 6 y 9 |
| RG23 | El proxy de Vite no reenvía `X-Forwarded-Proto` *(por verificar)* | Se verifica con `curl` en la etapa 0. Plan B: los campos nuevos devuelven ruta relativa | Etapa 0 |
| RG24 | El teléfono descarta la pestaña al volver de Quick Look o de WebXR y se pierde el carrito | Texturas ≤ 2048, medición en M12 y M24, y la pregunta 21 | Etapas 0 y 9 |
| RG25 | Un escaneo `unlit`, sin normales o specular-glossiness sale vacío o mal iluminado en el iPhone | El pipeline los convierte (pasos 4, 6 y 10 de `optimizar`) y `npm test` lo prueba | Etapa 2 |
| RG26 | La detección de AR y la etiqueta de anuncios dependen del marcado interno de model-viewer 4.4.0 | Versión exacta; el recorrido lo cubre; se revisa en cada actualización | Etapa 6, producción §9 |
| RG27 | Quick Look no abre al primer toque si preparar el USDZ tarda, porque se pierde la activación del usuario *(por verificar)* | Medido en M12; texturas ≤ 2048; plan B: el USDZ propio | Etapa 9 |
| RG28 | Un fallo de WebXR deja la AR de Android bloqueada hasta recargar | El aviso de cámara y «Volver a intentar», que recarga avisando si hay pedido (D28) | Etapa 6 |

## Fase 2 — esbozo

*Decisión 1: solo esbozada. Los datos vienen de [[Realidad Aumentada de Platos]], §9. Los
plazos de desarrollo son inferidos [I].*

**Qué sería.** Capturar el plato **con la cámara desde Administración**, sin app externa. El
panel guiaría las tres vueltas: el contador por vuelta, la inclinación del teléfono con
`DeviceOrientationEvent` para saber en qué vuelta va, el aviso de foto movida (varianza del
laplaciano sobre una miniatura, en un Web Worker) y de mala exposición (histograma). Subiría
las fotos de a una y un **proveedor de reconstrucción** devolvería un GLB que entra al mismo
camino de la Fase 1: validar, optimizar, medir, revisar y publicar.

**Opciones de reconstrucción.**

| Opción | Pago inicial | Por plato | Desarrollo | Lo que pesa |
|---|---|---|---|---|
| A. API de KIRI Engine | USD 500 (recarga mínima; confirmado en kiriengine.app/api el 2026-10-28) | 1 crédito = USD 1 por llamada (*por verificar* si un escaneo fallido consume crédito) | 2 a 4 semanas [I] | «Still in its testing stage»: el precio puede cambiar. Borra los modelos a los 3 días y el enlace de descarga dura 60 minutos: hay que descargar al instante (webhook o consulta) |
| B. COLMAP + OpenMVS en una GPU alquilada (RunPod RTX 4090 community, desde USD 0,34 por hora) | 0 | ≈ USD 0,34 a 0,68 con 1 a 2 h de GPU [I: el tiempo está por medir; los 88 s citados son solo COLMAP con 76 fotos, sin OpenMVS], más almacenamiento y arranque del pod (*por verificar*) | 4 a 8 semanas [I] | Una cola propia, el ajuste de parámetros, y OpenMVS es AGPL-3.0 |
| C. RealityScan de escritorio por línea de comandos, en un PC con NVIDIA | Hardware | 0 (gratis con menos de USD 1 M de ingresos al año) | Medio a alto [I] | No está verificado si su licencia permite automatizarlo como servicio |
| D. Un Mac con Apple silicon y `PhotogrammetrySession` | Un Mac | 0 | Medio a alto (Swift) [I] | Todo local, sin nube |

**Lo que necesita.** HTTPS en producción (`getUserMedia` lo exige). Datos reales de la Fase 1:
cuántos platos, con qué calidad, cuánto se usa. Un presupuesto. Aceptar que las fotos vayan a
la nube de un tercero (A), o tener una GPU o un Mac (B, C, D). Wi-Fi para subir de 35 a 120 MB
por plato (80 fotos de 2048 px).

**Arquitectura en grande.** Una interfaz `ProveedorReconstruccion`, con `enviar(fotos)`,
`estado(trabajo)` y `descargar(trabajo)`, elegida en configuración. Un modelo `CapturaPlato`,
con sus fotos temporales. Un endpoint de webhook o el mismo procesador consultando. Las fotos se
borran al terminar, y la subida de GLB de la Fase 1 sigue siempre como alternativa.

**Riesgos.** Safari no deja bloquear enfoque ni exposición, así que la captura web puede salir
peor que en una app nativa. Hay un proveedor en pruebas (A). Las salsas, el vidrio y el vapor
fallan con cualquier método. Sin LiDAR no hay escala, y la corrección de la Fase 1 sigue
haciendo falta.

**Preguntas para decidir la Fase 2.** ¿Qué presupuesto hay? ¿Se adelantan USD 500 a KIRI? ¿Hay
un PC con NVIDIA o un Mac? ¿Se aceptan fotos en la nube? ¿Cuántos platos tendrán 3D? ¿Cuándo hay
servidor con HTTPS? ¿Interesa el «gaussian splatting» solo para el visor? (Hoy no sirve en AR.)
Recomendación: decidir con datos de uso de la Fase 1, y no invertir los USD 500 antes.

## Pendientes (fuera de la Fase 1)

- **Métricas de uso** de 3D y AR (decisión 15): cuántas hojas abren el visor, cuántas la
  cámara, en qué equipos
- **Modelos para promociones** (pregunta 2)
- **El carrito en `sessionStorage`** (pregunta 21), si la prueba M24 lo pide: enmienda a
  SPEC-002 y SPEC-003
- **El peso del modelo junto al ícono** (pregunta 22)
- **QR impreso por plato** en Administración, para cartas físicas
- **Volver a evaluar Scene Viewer** cuando se cierre #5210
- **Girar o enderezar un modelo** desde el panel, si la etapa 0 lo pide
- **Verificar las medidas del USDZ propio** en el servidor (pregunta 13)
- **La spec del paso a producción**: servidor, HTTPS, respaldos y la sección de producción de
  este plan
- **Del cliente:** cargar `qrcode` solo al generar el pedido (`CarritoPanel.vue:11` lo baja con
  el menú: 8,9 KB gzip); pasar el carrito y la barra lateral al bloqueo común de scroll y a
  `<dialog>`; los textos que siguen fijos («Ver pedido», `ClienteMenu.vue:561`; «Cargando
  menú…», `:260`); el efecto `group-hover` muerto (`:392`); `viewport-fit=cover`
  (`index.html:6`) para que las áreas seguras funcionen
- **Del panel:** `primerError` muestra HTML crudo (`AdminMenu.vue:122-129`); el doble guardado
  y el plato duplicado al fallar la foto; los avisos que se cortan (`:131-134`); el modal sin
  `role="dialog"` ni Escape
- **De la configuración:** `cargar_configuracion_demo` vuelve a poner en «no» «Unificar
  estaciones» cada vez que se carga (`:181-186`), igual que haría con el interruptor nuevo
- **De la API:** `page_size` ignorado (más de 100 platos o parámetros); `disponible_cambiado_por`
  expuesto en la API pública (`serializers.py:259`); las fotos viejas que quedan en disco
- **Una URL pública configurable** para los QR (este y el de `AdminMesas.vue:65-71`), si algún
  día el sitio vive en más de un dominio

## Actualizaciones de la bóveda que quedan pendientes

El 2026-10-28 se actualizaron [[Inicio]], [[Preguntas Abiertas]], el [[Glosario]] (solo
«Promoción», que faltaba) y la frase falsa de [[SPEC-023 - Promociones]] sobre el detalle de
los platos. Lo demás espera, porque documentaría como hecho algo que todavía no está aprobado o
no existe ([[Metodologia - Spec Driven Development]], regla 2).

**Al aprobar SPEC-026**

- [[SPEC-003 - Menu del Cliente]]: después del callout de estado (línea 15), con una línea en
  blanco antes, como `SPEC-018:31`:

  ```
  > [!note] Ampliado el <fecha de aprobacion> por [[SPEC-026 - Realidad Aumentada del Plato]]
  > Tocar la foto o el nombre de cualquier plato abre su hoja de detalle (las promos ya la
  > tenian), y los platos con modelo publicado se ven en 3D y sobre la mesa. El "+" sigue
  > agregando directo.
  ```

  Y `actualizado:` con la fecha de aprobación.
- [[SPEC-023 - Promociones]]: en la frase corregida de «Al tocarla» y en la línea de
  [[SPEC-003 - Menu del Cliente]] de «Dependencias», agregar que la hoja común para platos y
  promos la define [[SPEC-026 - Realidad Aumentada del Plato]].
- [[Glosario]], en su estilo sin tildes, después de «Promocion»:

  ```
  | **Hoja de detalle** | Ficha de un plato que se abre al tocar su foto o su nombre en el menu. En el telefono sube desde abajo |
  | **Modelo 3D** | Version en tres dimensiones de un plato real, escaneado con el celular. Se gira y se acerca en el visor 3D |
  | **Realidad aumentada (AR)** | Ver el modelo 3D sobre la mesa real, a traves de la camara del celular, siempre a tamaño real |
  | **Fotogrametria** | Sacar un modelo 3D de muchas fotos tomadas alrededor del objeto |
  | **GLB** | El archivo del modelo 3D que sube el administrador y que ve el cliente (glTF binario) |
  | **USDZ** | El formato que usa el iPhone para la realidad aumentada. El visor lo genera solo a partir del GLB |
  | **Publicar en AR** | Dejar que los clientes vean el modelo de un plato, despues de revisarlo |
  ```

  Y en «Terminos que NO usamos»: `~~"Holograma"~~ --> usamos **Modelo 3D**` y
  `~~"RA"~~ --> usamos **AR** o **realidad aumentada** (como dice el autor)`.
- [[Inicio]]: la fila de SPEC-026 pasa a «Aprobada»; los ADR-010 y ADR-011 pierden
  « — propuesta» si se aceptan; la «Proxima etapa» pasa a la etapa 0.
- ADR-010 y ADR-011: `estado: aceptada` y la fecha.

**Al construir**

- **Django 5.2 (después):** [[Stack Tecnologico]], la versión de Django y de las dependencias que suban.
- **Etapa 1:** [[Stack Tecnologico]], la fila de Pillow pasa a «Valida las imágenes que se
  suben: las de `configuracion.Parametro` (hero, decoración), las fotos de `Plato` y la cabecera
  de las texturas de un GLB ([[SPEC-026 - Realidad Aumentada del Plato]])». De paso, la fila de
  Python dice 3.11 y el entorno corre 3.12.15.
- **Etapa 2:** [[Stack Tecnologico]], una sección nueva antes de «Frontend», «Procesamiento de
  modelos 3D — `backend/herramientas/modelos3d/`», con Node.js 24 (mínimo 20.9; no atiende
  peticiones: Django sigue siendo la única API), glTF Transform 4.5, meshoptimizer 1.2, sharp
  0.35, draco3dgltf 1.5 (solo para **leer** entradas con Draco) y glTF Validator
  2.0.0-dev.3.10, con el enlace a [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]].
  Y en «Qué NO usa este proyecto»: «Sin cola de tareas (Celery, RQ)». En
  [[ADR-006 - Stack Django, Vue y PostgreSQL]], al final de «Consecuencias», un callout
  «Ampliado el <fecha> por ADR-011»: Node entra al servidor **solo** para optimizar los modelos
  3D, con un proceso aparte por instancia, sin atender peticiones.
- **Etapa 4:** [[Inicio]], en «Pruebas», quitar «`configuracion` no tiene pruebas» y nombrar
  `configuracion/tests.py`; en «Pendiente de producto», quitar «configuraciones como
  interruptores».
- **Etapa 6:** [[Stack Tecnologico]], en la tabla del frontend, model-viewer 4.4 (muestra el
  modelo y abre la AR: WebXR en Android, AR Quick Look en iPhone; se descarga solo al pedirlo;
  [[ADR-010 - Realidad aumentada en el navegador con model-viewer]]) y three.js 0.183 (motor de
  model-viewer, dependencia par, versión exacta, una sola copia). En «Cómo encajan las piezas»:
  los `.glb` y `.usdz` se sirven desde `/media/platos/modelos/` con un nombre único por versión,
  así que se guardan en caché para siempre, y el navegador los pide solo al abrir el visor. En
  «Qué NO usa»: «Sin app nativa ni SDK de AR de pago» y «Sin CDN en tiempo de ejecución». En
  «Enlaces», los dos ADR, y `actualizado:` con la fecha del cambio.
- **Etapas 0 y 2:** `GUION-DEMO.md` (raíz, fuera de la bóveda): `tailscale serve`, el
  procesador como cuarto servicio, la cámara del mesero por HTTPS y el DNS privado de Android.
- **Etapa 9:** en SPEC-026, el callout «Cómo se verificó (fecha)» y los criterios marcados.

**Fuera de la bóveda, lo aplica el autor**

- `CLAUDE.md` (raíz del repositorio): su tabla «Estado actual» todavía dice 2026-09-16,
  «SPEC-001 a SPEC-024» y «ADR-001 a ADR-009», y el próximo paso es el costo de envío, que ya se
  hizo. Al aprobar, dice SPEC-026 y ADR-011, y el próximo paso, la etapa 0. Ningún agente lo
  edita sin que el autor lo pida.
- `CONTEXTO.md:26` también está atrasado («ADR-001 a ADR-006»), pero el archivo dice «No edites
  este archivo».

**Opcionales, que decide el autor:** agregar a [[Vision del Producto]] (línea 51, «Aplicacion
nativa. Todo corre en navegador.») que la AR también corre en el navegador; y usar la AR en la
§4 del `BORRADOR - Presentacion del Proyecto` («Defensa como proyecto de tecnología emergente»).

## Preguntas abiertas: qué etapa bloquea cada una

Las preguntas están en la spec (sección «Preguntas abiertas»). **El autor resolvió del 1 al
24 el 2026-10-28**; de la 25 quedan los datos. Esta tabla dice cuándo hace falta cada uno.

| Pregunta de la spec | Hace falta antes de |
|---|---|
| 25 (a): certificados HTTPS de Tailscale | Etapa 0 |
| 25 (b) y (c): modelo del Android y versión de iOS | Etapa 6 |
| 25 (d): los platos que escanea el autor | Etapa 9 |
| 14 (quién escanea y con qué app) | Etapa 0 |
| 16 (Django 5.2) | Resuelta: después de esta spec |
| 5 (límites) y 4 (original) | Etapa 1, tras la prueba técnica |
| 13 (medidas del USDZ), 19 (reescalar sin revisión) y 20 (el USDZ al cambiar el GLB) | Etapa 2 |
| 6, 7 y 8 (interruptor, grupo, sí/no) | Etapa 4 |
| 1, 2, 11, 15, 17 y 21 (agotado, promos, mesa en el QR, Playwright, hoja primero, carrito) | Etapa 5 |
| 10, 12, 22 y 23 (frases del lector, Scene Viewer, peso visible, nota de presentación) | Etapa 6 |
| 3 y 9 (vajilla, guía en el código) | Etapa 7 |
| 24 (qué acompaña al QR en un teléfono) | Etapa 8 |
| 18 (dónde vive este plan) | Al aprobar |

## Enlaces

- [[SPEC-026 - Realidad Aumentada del Plato]]
- [[ADR-010 - Realidad aumentada en el navegador con model-viewer]]
- [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]
- [[Realidad Aumentada de Platos]]
- [[2026-10-28 - Realidad aumentada - estudio, spec y plan]]
