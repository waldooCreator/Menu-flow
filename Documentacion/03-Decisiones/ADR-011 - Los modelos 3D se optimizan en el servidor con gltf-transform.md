---
tipo: adr
id: ADR-011
estado: propuesta
fecha: 2026-10-28
specs: [SPEC-026, SPEC-009]
tags: [realidad-aumentada, modelo-3d, servidor, node, procesamiento, archivos, seguridad]
---

# ADR-011 — Los modelos 3D se optimizan en el servidor, en segundo plano, con gltf-transform

**Estado:** Propuesta · **Fecha:** 2026-10-28

## Contexto

En [[SPEC-026 - Realidad Aumentada del Plato]] el administrador sube el GLB que le dio una app
de escaneo, y el autor decidió que **el servidor lo optimice solo al subirlo, con
gltf-transform, aceptando Node.js en producción** (decisión 11). También decidió que el
sistema muestre lo que mide el modelo y que, si no coincide, **reescale el archivo**
(decisión 9).

El problema tiene varias partes:

- **Los escaneos son pesados.** De un escaneo de celular sale del orden de 1 a 2 millones de
  triángulos, con texturas de 4K a 8K y entre 30 y 150 MB. *(Por medir en la etapa 0 del
  plan.)* Lo que un teléfono muestra bien, según la guía de Scene Viewer, que es la fuente
  oficial más estricta: hasta 100 k triángulos (lo ideal, de 30 a 50 k), texturas de 2048 px o
  menos, 10 MB como recomendación, un solo juego de UV y sin colores de vértice.
- **Los visores no leen lo mismo.** La especificación de Scene Viewer solo admite las
  extensiones `KHR_materials_unlit` y `KHR_texture_transform`. El exportador a USDZ que usa el
  iPhone falla con texturas KTX2 y convierte todas las texturas a PNG. Además, omite las mallas
  que no son `MeshStandardMaterial`, como las de un material `KHR_materials_unlit` (three lo
  carga como `MeshBasicMaterial`), y escribe normales (0, 0, 0) si faltan: en los dos casos el
  plato sale vacío o con la luz rota solo en el iPhone, mientras en el PC se ve bien. Draco,
  meshopt y KTX2 dependerían de un CDN o de servirlos aparte.
- **La escala tiene que ir dentro del archivo.** Scene Viewer y Quick Look leen el archivo por
  su cuenta: el atributo `scale` de model-viewer no viaja con ellos, ni llega a un USDZ propio.
- **No hay colas de tareas.** No hay Celery, ni RQ, ni cron, ni nada parecido. El «tiempo real»
  del sistema es consultar cada pocos segundos ([[Stack Tecnologico]]).
- **Varias instancias en un mismo VPS**, cada una con su base y su `MEDIA_ROOT`
  ([[ADR-006 - Stack Django, Vue y PostgreSQL]]). Django es 5.0.14, sin soporte.
- **Seguridad.** El archivo viene de afuera. El CLI de gltf-transform, y `NodeIO.read(ruta)`,
  resuelven las `uri` del archivo con `fs.readFile`, así que un GLB armado a propósito podría
  hacer leer archivos del servidor. `readBinary(bytes)` los rechaza. Lo verificamos en el
  código de la 4.5.1.

## Opciones consideradas

**1. Dónde se optimiza.**

- **A. En el servidor, con Node.** Lo decidió el autor.
- **B. En el navegador del administrador** (gltf-transform también corre en WASM). No suma
  nada al servidor, pero un teléfono puede no aguantar un escaneo de 100 MB, y el resultado
  dependería de su equipo.
- **C. Fuera del sistema:** el administrador optimiza en su PC con el CLI. Pide conocimientos
  técnicos que el restaurante no tiene, y la calidad varía.

**2. Cómo se invoca.**

- **A. El CLI, `gltf-transform optimize`.** Por defecto comprime con meshopt y activa
  `instance` (`EXT_mesh_gpu_instancing`), `palette` y `sparse` (código del CLI 4.5.1): no sirve
  tal cual para los visores de los teléfonos. Además lee rutas.
- **B. Un script propio que use la API** (`@gltf-transform/core`, `extensions` y `functions`),
  con `readBinary` y un perfil de salida decidido aquí.

**3. Cuándo se procesa.**

- **A. Dentro de la petición.** Es lo más simple, pero ocupa un worker entre 10 y 90 segundos,
  en pleno servicio, mientras los clientes y la cocina consultan cada 3 a 5 segundos. Si el
  celular del administrador bloquea la pantalla, la petición se corta. Habría que subir los
  tiempos de gunicorn y de nginx.
- **B. Un hilo dentro del proceso web.** Muere cuando se recicla el worker, deja el modelo en
  «procesando» para siempre y no tiene reintentos.
- **C. Un proceso que la petición lanza al confirmar** (`Popen`). Sobrevive al worker, pero
  hereda el grupo de memoria del servicio web: un modelo pesado puede hacer que el sistema mate
  a gunicorn. Y un reinicio del servicio lo mata a mitad del trabajo.
- **D. Celery o RQ.** Son robustos, pero exigen un *broker* y un *worker* más que vigilar por
  instancia. Es desproporcionado para unas pocas subidas al mes por restaurante.
- **D′. La API estándar `django.tasks` (Django 6.0), con un backend de base de datos de
  terceros** (el paquete `django-tasks`). No pide *broker*. Pero Django 6.0 solo trae
  backends para desarrollo y pruebas, sin uno para producción ni un *worker*: exige esa
  dependencia nueva, y además Django 6.0, o el paquete sobre 5.2 (pregunta 16 de la spec). El
  procesador propio tiene la misma forma (la cola en la base y un *worker* por instancia), así
  que pasar después a `django.tasks` cambiaría el procesador, no la tabla `Modelo3D` ni la API.
- **E. Un procesador propio por instancia, con el estado en la base.** Un comando de gestión
  que mira una cola chica y procesa de a uno. En producción es un servicio de systemd con su
  propio tope de memoria.

**4. Dónde vive el estado.**

- **A. Columnas en `Plato`.** El procesador tocaría la misma fila que bloquean la venta y la
  cocina (`select_for_update`), y `Plato` ya carga columnas que no usa
  ([[ADR-009 - La promocion es un tipo de plato]]).
- **B. Una tabla `Modelo3D`,** uno a uno con el plato.

**5. Qué se guarda.**

- **A. El original y el optimizado.** Permite reprocesar con otras reglas, pero multiplica el
  respaldo de medios (decenas de MB por plato) y deja el archivo crudo en disco.
- **B. Solo el optimizado.**

**6. Cómo se reescala.**

- **A. Guardar un factor y que lo aplique el visor.** No llega a Scene Viewer, a Quick Look ni
  a un USDZ propio.
- **B. Reprocesar desde el original.** Exige guardar el original.
- **C. Generar un archivo nuevo desde el optimizado,** con la escala pareja horneada en los
  vértices.

## Decisión

1-A, 2-B, 3-E, 4-B, 5-B y 6-C:

- **Un script propio**, `backend/herramientas/modelos3d/procesar-modelo.mjs`, con las
  operaciones `optimizar` y `escalar`. Usa `@gltf-transform/*` **4.5.1**, `meshoptimizer`
  1.2.0, `draco3dgltf` 1.5.7 (solo para leer entradas comprimidas), `sharp` 0.35.5 y
  `gltf-validator` 2.0.0-dev.3.10, todos con versión exacta y `package-lock.json`. Lee siempre
  con `readBinary`, y **nunca** con rutas. Devuelve una línea JSON con las medidas.
- **Un perfil de salida conservador:** sin Draco, meshopt, cuantización, KTX2 ni WebP; JPEG
  (PNG si hay transparencia) de 2048 px o menos; unos 50 k triángulos; sin colores de vértice;
  materiales PBR de metal y rugosidad (uno `unlit` o specular-glossiness se convierte);
  normales en toda primitiva; `KHR_texture_transform` como única extensión; apoyado en y = 0 y
  centrado. Si pasa de 5 MB, las texturas bajan a la mitad. Si pasa de 10 MB, es un error.
- **La entrada se revisa con `gltf-validator`**, bajando a aviso los errores que no le hacen
  daño a three.js y que se corrigen al reescribir (mínimos y máximos mal declarados, normales
  que no miden 1). La salida tiene que pasarlo sin excepciones.
- **Un procesador por instancia,** `manage.py procesar_modelos_3d --esperar`. Toma la fila con
  `select_for_update(skip_locked=True)` y la marca «procesando». Corre Node con lista de
  argumentos, sin shell, con un entorno mínimo, con tope de tiempo (300 s) y de heap de V8
  (`NODE_OPTIONS=--max-old-space-size`). El tope real de memoria lo da el servicio en
  producción (`MemoryMax`), que además lo deja sin red salvo la base de datos; en desarrollo no
  hay tope real. Vuelve a validar la salida en Python, y la guarda con un nombre nuevo. Un
  número de trabajo (`UUID`) descarta resultados viejos. Los trabajos abandonados se
  reintentan una vez. Un candado de archivo opcional, en `/run/menuflow` con un grupo común,
  permite procesar de a uno en todo el VPS.
- **Un archivo nuevo no destruye al vigente.** La subida solo encola; el vigente se cambia
  cuando el nuevo queda listo, y si el nuevo falla, queda como estaba. Un archivo reemplazado o
  reescalado se sigue sirviendo 10 minutos (`MODELO_3D_GRACIA_S`), para los menús que ya
  estaban abiertos, y después lo borra el procesador, que además barre cada hora los archivos
  que ninguna fila referencia. El procesador late en un archivo, y el panel avisa si está
  detenido.
- **`menu.Modelo3D`**, uno a uno con `Plato` y con `CASCADE`. El subido espera en
  `backend/privado/` (**fuera** de `MEDIA_ROOT`) y se borra al procesarlo. Solo se guarda el
  optimizado, en `media/platos/modelos/<uuid>.glb`.
- **Reescalar** genera un GLB nuevo desde el vigente, con la escala pareja horneada en los
  vértices (`flatten` + `clearNodeTransform`), sin volver a comprimir las texturas. El USDZ
  propio se quita.

## Justificación

- **El archivo es lo único que todos los visores leen igual.** Si la escala y el perfil están
  en él, Android, iPhone, el visor 3D y un USDZ propio coinciden.
- **Ningún cliente espera, y el servicio no se resiente.** Ninguna petición web hace el
  trabajo pesado. Las peticiones de subida solo validan, y responden 202.
- **Aislado.** El procesador es otro proceso, con su tope de tiempo. En producción, su
  servicio lo limita en memoria y en red; el tope de Node solo acota su heap. Un escaneo
  patológico mata al procesador, no a la venta.
- **Sobrevive a reinicios y despliegues.** El estado está en la base: lo que se interrumpió se
  retoma.
- **Sin dependencias nuevas en Python** y sin SQL crudo
  ([[SPEC-009 - Portabilidad Multi-restaurante]], regla 6). Las filas se bloquean con el ORM, y
  el candado es un `flock`.
- **Reescalar no pierde calidad.** Las texturas pasan intactas, y como el archivo nuevo tiene
  un nombre nuevo, la caché del navegador y de nginx se invalida sola.
- **Respaldo liviano y nada crudo a la vista.** Lo que se publica es siempre lo procesado.
- **Se prueba sin Node.** Las pruebas de Django usan un procesador falso; el script de Node
  tiene sus propias pruebas (`node --test`).
- **Tabla aparte, menos riesgo.** El procesador nunca toca una fila de `Plato`. Una
  restricción en la base impide un modelo «listo» sin archivo y uno publicado sin archivo.

## Consecuencias

**Positivas**

- Un camino único y reproducible: el mismo GLB va a todos los visores, a la vista previa del
  administrador y al respaldo.
- El panel solo consulta un estado, con el mismo patrón de polling que ya usa el sistema.
- La Fase 2 ([[SPEC-026 - Realidad Aumentada del Plato]], plan) puede entregar su GLB a este
  mismo camino.

**Negativas / a vigilar**

- **Node entra al servidor de producción.** Es un segundo *runtime* en el VPS, con `npm ci` en
  cada despliegue y actualizaciones de seguridad para Node y sharp (libvips). Hay que
  anotarlo en [[Stack Tecnologico]] al construir. No cambia la regla de
  [[ADR-006 - Stack Django, Vue y PostgreSQL]]: **Django sigue siendo la única API**, y Node no
  atiende peticiones, solo procesa archivos.
- **Un proceso más por instancia**, con su unidad de systemd. En desarrollo es una cuarta
  terminal. La memoria en reposo está *por medir*.
- **Hay demora.** Hasta 5 segundos antes de empezar (`MODELO_3D_INTERVALO_S`), más el proceso.
  El panel lo muestra como «En cola» y «Optimizando…».
- **Sin el original, una regla de optimización nueva exige volver a subir el archivo.** Se
  acepta: la app de escaneo lo conserva.
- **sharp y libvips son código nativo** que decodifica imágenes que vienen de afuera. Se acota
  antes con Pillow (solo lee la cabecera; 8192 px de lado o menos, y un tope de píxeles
  sumados, porque `textureCompress` descomprime todas las texturas a la vez), con
  `limitInputPixels`, `sharp.concurrency(1)` y `sharp.cache(false)`, con el aislamiento de
  systemd (`NoNewPrivileges`, `ProtectSystem=strict`, `PrivateTmp`, `MemoryMax`, sin red) y
  manteniéndolo actualizado. El modo de permisos de Node 24 (`--permission`)
  no cubre los complementos nativos. Queda como refuerzo opcional, *por verificar*.
- **`gltf-validator` es una versión «dev»** (2.0.0-dev.3.10, de 2024): la última que existe.
- **Una subida de 100 MB pasa por un temporal de Django.** En producción va en disco
  (`FILE_UPLOAD_TEMP_DIR`) y nginx la limita antes (`client_max_body_size`).
- **El USDZ propio no se procesa ni se mide.** Se quita cuando cambia el GLB, y el
  administrador confirma que lo revisó.
- **Las restricciones:** Django 5.2 va después de la AR (pregunta 16, decidida el
  2026-10-28), así que nacen con `check=`, como hoy, y se renombran a `condition=` al
  actualizar.
- **En desarrollo no hay tope real de memoria**: un escaneo patológico puede ocupar la memoria
  del PC. El de producción lo pone el servicio.
- **Un archivo reemplazado vive diez minutos más en disco**, y el procesador debe estar
  corriendo para borrarlo. Si no corre, el barrido horario lo recoge cuando vuelva.

> [!important] Mientras se reescala o se procesa un reemplazo, se sigue viendo el anterior
> El cliente ve el archivo vigente hasta que el nuevo esté listo, y si el nuevo falla, el
> vigente sigue ahí. Reescalar no despublica (pregunta 19). Lo que **sí** despublica es un
> archivo nuevo, cuando queda listo: hay que revisarlo antes de mostrarlo (decisión 13).

## Enlaces

- [[SPEC-026 - Realidad Aumentada del Plato]] y su [[SPEC-026 - Plan de implementacion|plan]]
- [[ADR-010 - Realidad aumentada en el navegador con model-viewer]]
- [[ADR-006 - Stack Django, Vue y PostgreSQL]]
- [[ADR-009 - La promocion es un tipo de plato]] — por qué no van más columnas en `Plato`
- [[SPEC-009 - Portabilidad Multi-restaurante]]
- [[Realidad Aumentada de Platos]]
- [[Stack Tecnologico]]
