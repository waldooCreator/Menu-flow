---
tipo: spec
id: SPEC-026
estado: aprobada
actualizado: 2026-10-28
tags: [menu, cliente, realidad-aumentada, modelo-3d, administracion, archivos]
---

# SPEC-026 — Realidad Aumentada del Plato

> [!success] Estado: Aprobada (2026-10-28) — el autor dio luz verde para construir, con las 16 decisiones y las 25 preguntas resueltas
> Nada de esto se construye hasta que pase a Aprobada
> ([[Metodologia - Spec Driven Development]], regla 1). Cada pregunta abierta trae una
> **propuesta**: aprobar la spec es confirmar esas propuestas o cambiarlas. La última pregunta
> no es una decisión: pide los datos que necesita la etapa 0.
>
> El porqué de la librería está en [[ADR-010 - Realidad aumentada en el navegador con model-viewer]];
> el del procesamiento, en [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]];
> cómo se fabrica un modelo, en [[Realidad Aumentada de Platos]]; cómo se construye, en
> [[SPEC-026 - Plan de implementacion]].
>
> Revisada el 2026-10-28 por tres críticos (técnica, encaje con el código y completitud). Lo que
> cambió está en la bitácora [[2026-10-28 - Realidad aumentada - estudio, spec y plan]].

## Propósito

Que el cliente vea un plato **en 3D** desde el menú y, con la cámara de su celular,
**sobre su mesa y a tamaño real** antes de pedirlo, sin instalar nada.

## El problema real

Una foto cuadrada no dice cuánto se sirve. ¿La hamburguesa es grande? ¿La pasta alcanza
para dos? El cliente lo pregunta al mesero o pide a ciegas.

El autor lo pidió así (2026-10-28): al tocar un plato en el menú se abre su detalle; arriba,
un ícono de realidad aumentada muestra el plato en 3D y, desde ahí, abre la cámara para
verlo sobre la mesa a tamaño real. El modelo de cada plato se sube desde Administración.

Lo que había (revisado en código el 2026-10-28):

- **Un plato normal no tiene detalle.** En su tarjeta solo se toca el «+»
  (`frontend/src/views/ClienteMenu.vue:412-420`). Solo las promociones abren una hoja
  (`frontend/src/components/PromocionDetalle.vue`).
- [[SPEC-023 - Promociones]] decía que la promo abre «el mismo detalle que ya tienen los
  platos» (`SPEC-023:168-170`). Ese detalle no existía; la frase ya se corrigió. Esta spec
  crea la hoja para todos los platos.
- `Plato` solo tiene foto (`backend/menu/models.py:78`). No hay dónde guardar un modelo.
- Hoy el sistema solo corre en local, sin HTTPS, y la AR de Android lo exige
  (`GUION-DEMO.md:157-159` ya lo vivió con la cámara del mesero).

## Lo que decidió el autor (2026-10-28)

| # | Pregunta | Decisión |
|---|---|---|
| 1 | ¿Hasta dónde llega esta spec? | **Fase 1 detallada**: el administrador sube el GLB hecho con una app externa de fotogrametría; el sistema da una **guía de captura** paso a paso, deja el modelo a **escala real**, lo **optimiza solo en el servidor** y lo muestra en AR al cliente. **Fase 2 solo esbozada**: captura guiada con la cámara dentro de Administración y reconstrucción fotos → 3D (API de KIRI o servidor propio); se decide después |
| 2 | ¿De dónde salen los modelos? | De **platos reales escaneados** |
| 3 | ¿Con qué se prueba? | Un Android con Chrome, un iPhone normal, un iPhone Pro con LiDAR y el PC |
| 4 | ¿Qué ritmo? | **Producto real, sin prisa**: robustez, producción y mantenimiento antes que lo vistoso |
| 5 | ¿Qué abre el detalle? | Tocar la tarjeta (**foto o nombre**) abre una **hoja de detalle** con el mismo marco que la de las promociones: desde abajo en teléfono, panel centrado en pantallas grandes. El **«+»** sigue agregando directo, sin abrir nada. Vale para **todos** los platos, tengan o no modelo |
| 6 | ¿Cómo se entra al 3D? | Un **ícono de AR arriba** en la hoja. Al tocarlo, la foto se reemplaza por el **visor 3D** (girar, acercar con los dedos) y un **botón grande «Ver en tu mesa»** abre la cámara |
| 7 | ¿Se puede agrandar en la mesa? | **No.** En AR el plato está **siempre a tamaño real**: sin pellizcar para escalar. Para verlo de cerca se acerca el celular |
| 8 | ¿Y en un PC o en un teléfono sin AR? | Se muestra el visor 3D y un **QR que abre ese mismo plato en el celular** para verlo en la mesa |
| 9 | ¿Cómo se asegura el tamaño real? | Al subir el modelo, el sistema muestra lo que mide (**ancho × fondo × alto en cm**). Si no coincide con el plato real, el administrador escribe la medida real y el sistema **reescala el archivo** |
| 10 | ¿Y el iPhone? | El USDZ lo **genera solo el visor** a partir del GLB. Además se puede subir, **opcionalmente**, un USDZ propio por plato como plan B |
| 11 | ¿Quién optimiza el archivo? | **El servidor, solo, al subirlo**, con gltf-transform. Se acepta Node.js en el servidor de producción |
| 12 | ¿Cómo se prueba con HTTPS en desarrollo? | Con **`tailscale serve`**. El celular de prueba tiene la app de Tailscale en la misma red |
| 13 | ¿Cómo se enciende? | Un **interruptor general** en Configuración, para todo el restaurante, y **«Publicar en AR» por plato**, para revisarlo antes de mostrarlo |
| 14 | ¿Cómo sabe el cliente qué platos tienen AR? | Una **insignia pequeña «3D»** en las tarjetas de los platos con AR publicado |
| 15 | ¿Se mide cuánto se usa? | **No por ahora.** Queda anotado como pendiente |
| 16 | ¿Qué se entrega en esta etapa? | El plan de implementación, esta spec y los ADR en la bóveda, siguiendo SDD. **No se toca código** |

## Alcance

### Cliente

- **Hoja de detalle para todos los platos**, abierta desde la foto o el nombre. Las
  promociones, que ya tenían la suya, pasan al mismo marco
- Una **dirección propia** por hoja (`?plato=<id>`), que el botón atrás respeta
- **Ícono de AR** en la hoja de los platos con modelo publicado, **visor 3D** y botón
  **«Ver en tu mesa»**
- AR en **Android** (dentro de Chrome) y en **iPhone** (el visor de AR del sistema),
  siempre a tamaño real
- En un **PC o un teléfono sin AR**: visor 3D, aviso y **QR** a ese plato
- **Insignia «3D»** en las tarjetas
- **Carga diferida:** nada del 3D se descarga hasta pedirlo

### Administración

- Tarjeta **«Modelo 3D y realidad aumentada»** en la ficha de cada plato: subir el GLB,
  estado del proceso, vista previa 3D (y AR desde el celular del administrador), medidas,
  corrección de escala, USDZ propio opcional, **«Publicar en AR»**, reemplazar y quitar
- **Guía de captura** paso a paso
- El estado 3D de cada plato en la lista del menú

### Servidor

- Revisión del archivo subido y **optimización automática en segundo plano**
- **Reescalado del archivo** a la medida real
- La API pública solo entrega modelos publicados y con el interruptor encendido
- Aviso al panel cuando el procesamiento está detenido

### Configuración

- **Interruptor general** «Realidad aumentada en el menú», en un grupo propio de
  Configuración, y los textos que ve el cliente
- Los parámetros sí/no de Configuración se ven como **interruptores** que se guardan al
  tocarlos (también los dos que ya existen)

### Entorno de desarrollo

- **HTTPS con `tailscale serve`**, con las direcciones de fotos y modelos en `https://`
  detrás de ese proxy

## Fuera de alcance

Lo que dice «Decidido por el autor» viene de sus respuestas del 2026-10-28. Lo demás lo
propone el diseño y se confirma al aprobar.

- **Fase 2: captura guiada dentro de Administración y reconstrucción fotos → 3D.** Decidido
  por el autor: solo esbozada. El esbozo está en el plan, sección «Fase 2»
- **Métricas de uso** (cuántos abren el 3D o la cámara). Decidido por el autor: pendiente
- **Modelos 3D en promociones.** Un combo son varias cosas, y escanearlas juntas no da la
  medida de ninguna. La promo sí usa la hoja nueva. *(Propuesta: pregunta abierta 2.)*
- **Otros formatos de entrada.** Solo GLB. Nada de OBJ, glTF con archivos sueltos, ZIP ni
  USDZ como modelo principal: el USDZ de Object Capture se pasa a GLB antes de subirlo, y
  la guía dice cómo
- **Generar el USDZ en el servidor.** Decidido por el autor: lo genera el visor y el propio
  es opcional
- **Girar o enderezar un modelo desde el panel.** Un escaneo torcido se corrige en la app de
  escaneo y se vuelve a subir. Se revisa después de la prueba técnica del plan (etapa 0)
- **Animaciones, sonido, varios modelos por plato y «gaussian splatting»**: este último no
  llega a la AR del iPhone ni a la de Android en 2026 ([[Realidad Aumentada de Platos]])
- **El paso a producción** (servidor, dominio, certificado, respaldos): necesita su propia
  spec ([[Preguntas Abiertas]]). Aquí solo se deja anotado lo que la AR le exige
- **Guardar el carrito para que sobreviva a una recarga.** Hoy vive solo en memoria, a
  propósito ([[SPEC-002 - QR de Pedido]], [[SPEC-003 - Menu del Cliente]]). *(Propuesta:
  pregunta abierta 21.)*
- **Un QR impreso por plato** en Administración, para cartas físicas. Pendiente
- **Arreglos vecinos que esta spec no necesita**: fotos viejas que quedan en disco al
  reemplazarlas, accesibilidad del carrito, más de 100 platos o parámetros por página.
  Quedan en los pendientes del plan. Actualizar Django va como cambio aparte, después de esta
  spec (pregunta 16)

## Comportamiento

### 1. La hoja de detalle del plato

Vale para **todos** los platos del menú, tengan o no modelo, y para las promociones.

1. En la tarjeta, **tocar la foto o el nombre** abre la hoja del plato. **Tocar «+»** lo
   agrega al pedido sin abrir nada, como hoy.
2. La hoja usa el marco de la de promociones: **sube desde abajo en el teléfono** y es un
   **panel centrado** en pantallas grandes, sobre el menú oscurecido.
3. Arriba va la foto, o la inicial sobre el color de marca si no tiene. En la esquina
   superior derecha, cerrar. En la superior izquierda, el ícono de AR, solo si el plato
   tiene modelo publicado (sección 2).
4. Debajo: nombre y precio, la descripción (la lista de ingredientes,
   [[SPEC-003 - Menu del Cliente]]), alérgenos, métricas y etiquetas. Una promo muestra lo
   que incluye en lugar de la descripción, como hoy.
5. Al pie: **«Agregar al pedido»**, y cuántos van ya («· 2 en el pedido»). Agregar desde la
   hoja suma una unidad y la cierra. Si el plato está agotado, el pie dice **«Agotado hoy»**
   y no deja agregar.
6. Se cierra con la ✕, con **Escape**, tocando fuera del panel y con el **botón atrás** del
   teléfono o del navegador. Un solo toque de atrás la cierra y deja al visitante en el menú.
   Al cerrar, el foco vuelve al nombre del plato en su tarjeta.
7. **Cada hoja tiene su dirección.** Abrirla agrega `?plato=<id>` a la página (`/` o
   `/m/<codigo>`) sin cambiar de página. Entrar directo a esa dirección abre el menú con la
   hoja abierta; al cerrarla, la página queda en la tarjeta del plato y el visitante no
   sale del sitio.
8. Si la dirección apunta a un plato que ya no está en el menú (se borró, o es una promo
   que dejó de valer), se abre el menú con un aviso breve y sin hoja. Si trae `vista=3d` y
   el plato ya no tiene modelo publicado, o el interruptor general está en No, la hoja abre
   con la foto, sin aviso de error.
9. Si el plato se agota con la hoja abierta, la hoja lo muestra en el siguiente refresco
   del menú (cada 60 segundos, [[SPEC-017 - Agotar un Plato desde Cocina]]) sin cerrarse.
10. **Con el teléfono en horizontal** la hoja cabe en la pantalla: la foto o el visor se
    achican para que la ✕, el ícono de AR, «Ver en tu mesa» y «Agregar al pedido» se vean
    sin desplazarse.

### 2. Ver el plato en 3D

1. El **ícono de AR** (un cubo entre corchetes) aparece arriba a la izquierda de la hoja
   **solo** si el plato tiene un modelo publicado y el interruptor general está en Sí.
2. Al tocarlo, **la foto se reemplaza por el visor 3D**, en el mismo sitio y del mismo
   tamaño. El visor se descarga en ese momento, no antes. Mientras carga se ve la foto (o
   la inicial, si no tiene) con una barra de progreso.
3. En el visor, el plato se **gira** con un dedo (o con el ratón, o con las flechas) y se
   **acerca o aleja pellizcando** (o con la rueda). Esto mueve la cámara del visor; no
   cambia el tamaño del plato. La cámara no baja del plano de la mesa. Un dedo sobre el
   visor gira el plato; para desplazar la hoja se arrastra fuera del visor.
4. Bajo el visor va una ayuda corta: «Gíralo con un dedo y acércalo con dos».
5. Si el equipo puede mostrar AR, aparece sobre el visor un **botón grande «Ver en tu
   mesa»**, con una nota: se verá a tamaño real y, para verlo de cerca, se acerca el celular.
6. Tocar otra vez el ícono vuelve a la foto, también mientras el modelo carga.
7. Si el modelo no carga (por la red o por el archivo), se ve un mensaje y «Reintentar».
   Reintentar vuelve a pedir el menú: si el modelo cambió, carga el nuevo; si el plato ya
   no tiene modelo, vuelve a la foto y quita el ícono. La hoja sigue funcionando.
8. El visor **no gira solo**. Con `prefers-reduced-motion` tampoco muestra la animación que
   invita a girarlo.
9. Si el modelo del plato cambia o se apaga con la hoja abierta (el administrador lo
   reescaló, lo reemplazó, lo quitó o apagó la AR), la hoja lo refleja en el siguiente
   refresco del menú: carga el archivo nuevo o vuelve a la foto (sección 11).

### 3. Ver el plato en tu mesa

| Equipo | Al tocar «Ver en tu mesa» | Qué necesita |
|---|---|---|
| **Android con Chrome** | La cámara se abre **dentro del navegador**. Se señala la mesa y el plato se apoya encima, a tamaño real. Se mueve con un dedo y se gira con dos. «Salir» vuelve a la hoja, en la vista 3D, con el pedido intacto | Teléfono compatible con ARCore, «Servicios de Google Play para AR» y HTTPS |
| **iPhone** (Safari o Chrome) | Se abre **AR Quick Look**, el visor de AR del sistema, con el plato a tamaño real. Mientras el teléfono prepara el modelo, el botón dice «Preparando el plato para tu mesa…». Al cerrarlo se vuelve a la hoja, con el pedido intacto | iOS 15.5 o posterior. Antes, Quick Look no respeta el tamaño fijo con el modelo que genera el visor: hasta la 15.0 lo ignora y deja escalar, y de la 15.1 a la 15.4 ni siquiera abre el modelo. Esos equipos se tratan como sin AR, salvo que el plato tenga USDZ propio |
| **PC, o teléfono sin AR** | No hay botón: se ve el visor 3D, el aviso y el QR (sección 4) | — |
| **La cámara no se abre en Android** (por ejemplo, se negó el permiso) | Se vuelve a la hoja con el aviso «No se pudo abrir la cámara. Revisa el permiso de cámara del navegador y vuelve a intentarlo.», el botón «Volver a intentar» y el QR | — |
| **El iPhone no puede preparar el modelo** | El mismo aviso, con el QR | — |

En AR el plato está **siempre a tamaño real**. No se puede agrandar ni achicar pellizcando,
en ningún equipo. Para ver un detalle, el cliente acerca el celular.

Dos casos que el sistema no puede evitar, y cómo se manejan:

- **En Android, después de un fallo de la cámara, el navegador no deja reintentar sin
  recargar la página** (model-viewer bloquea la AR para toda la visita). Por eso «Volver a
  intentar» recarga la página en ese mismo plato y en 3D. Si hay algo en el pedido, avisa
  antes que se perderá, porque el pedido vive solo en memoria ([[SPEC-002 - QR de Pedido]];
  *propuesta: pregunta abierta 21*). Los demás platos de esa visita muestran el mismo aviso
  de cámara, no el de «equipo sin AR».
- **En el iPhone, si Quick Look abre pero no muestra el plato**, la página no se entera: el
  cliente lo cierra y sigue en la hoja.

### 4. Equipos sin AR: el QR a este plato

1. En un PC o en un teléfono sin AR, en lugar del botón se ve el aviso «Este equipo no puede
   mostrar el plato en tu mesa» y un **QR**.
2. El QR abre **ese mismo plato** en el celular, ya en 3D y con «Ver en tu mesa» a la vista.
3. Abre la misma página desde la que se miraba: con la mesa si el visitante entró por el QR
   de una mesa (`/m/<codigo>`), sin mesa si no. *(Propuesta: pregunta abierta 11.)*
4. Es **negro sobre blanco**, como los QR del pedido y de las mesas. Nunca usa los colores
   del tema.
5. En un **teléfono** sin AR, bajo el QR van además **«Copiar enlace»** y la nota «Ábrelo en
   Chrome (Android) o Safari (iPhone) para verlo en tu mesa». *(Propuesta: pregunta
   abierta 24.)*

### 5. La insignia «3D»

1. Las tarjetas de los platos con AR publicado, con el interruptor en Sí, llevan una
   **insignia pequeña «3D»** abajo a la izquierda de la foto.
2. **No se toca.** Tocar la foto abre la hoja, como en cualquier plato. No tapa las
   etiquetas (arriba a la izquierda) ni el «+» (abajo a la derecha).
3. En un plato agotado queda bajo el velo de «Agotado hoy», como la foto.

### 6. Administración: subir el modelo

1. En **Administración → Menú**, al editar un plato **ya guardado** aparece la tarjeta
   «Modelo 3D y realidad aumentada», después de «Foto». En un plato nuevo dice «Disponible
   después de guardar», como las observaciones. Las promociones no la tienen.
2. **Lo que se hace en esta tarjeta se guarda al instante.** Subir, publicar, corregir la
   medida o quitar no dependen de «Guardar» ni de «Cancelar» del formulario del plato, y la
   tarjeta lo dice en una línea.
3. Se elige un archivo **.glb**, exportado desde la app de escaneo. Antes de enviarlo, el
   panel revisa la extensión y el peso máximo.
4. Mientras sube se ve el porcentaje, y se puede cancelar. Cerrar el formulario a mitad de
   una subida pide confirmar y la cancela. Al llegar, el servidor revisa el archivo (regla
   5). Si no sirve, lo dice en palabras y no guarda nada.
5. Si sirve, el modelo queda **«En cola»** y el servidor lo optimiza solo: baja triángulos
   y texturas, quita lo que los visores de los teléfonos no entienden, lo apoya sobre su
   base y lo mide. Puede tardar unos minutos. Una vez subido, el trabajo sigue aunque se
   cierre el formulario.
6. El panel se actualiza solo: **«Optimizando…»** y luego **«Listo · sin publicar»**, o
   **«Error»** con el motivo. Si el procesador del servidor no está corriendo, el panel no
   se queda en «En cola» para siempre: dice **«El procesamiento está detenido: avisa a quien
   administra el servidor»**.
7. Con el modelo listo se ven la **vista previa 3D** (desde un celular con AR, también «Ver
   en tu mesa»), **lo que mide** («26,4 × 25,9 × 7,2 cm — ancho × fondo × alto»), con la caja
   medida dibujada sobre el modelo y las cotas de su ancho y su fondo, los triángulos, el
   peso y los avisos del proceso («Se redujo de 1.240.112 a 49.876 triángulos»).

| Estado | Qué ve el administrador | Qué ve el cliente |
|---|---|---|
| Sin modelo | «Sin modelo», elegir archivo y la guía | La hoja con la foto |
| Subiendo | «Subiendo 37 %» y «Cancelar» | Lo mismo que antes de subir |
| En cola / Optimizando | «Optimizando el modelo…» (o el aviso de procesamiento detenido); se puede cerrar el formulario. Si es un reemplazo, la vista previa sigue mostrando el modelo actual | Si había un modelo publicado, lo sigue viendo |
| Listo, sin publicar | Vista previa, medidas, avisos, corregir medida, USDZ propio, «Publicar en AR» apagado | La hoja con la foto |
| Publicado | Lo mismo, con «Publicar en AR» encendido | Insignia e ícono, si el interruptor general está en Sí |
| Error con un archivo nuevo | El motivo en palabras y «Subir otro archivo». Si había un modelo antes, sigue ahí con su publicación como estaba | Si el anterior estaba publicado, lo sigue viendo; si no había, la foto |
| Error al reescalar | El motivo y la medida para intentarlo de nuevo | Si estaba publicado, sigue viendo el archivo anterior |

### 7. Medidas y escala real

1. Las medidas son las del archivo ya optimizado: **ancho** (de izquierda a derecha),
   **fondo** (de adelante hacia atrás) y **alto**, en centímetros con un decimal. Son las de
   la caja que envuelve **todo** el modelo, eje por eje: si algo sobresale del plato (pan, una
   ramita, restos de la base), cuenta.
2. Si no coinciden con lo real (pasa con los escaneos hechos sin LiDAR), el administrador
   elige **una** de las tres y escribe su valor real, medido igual que la caja: el ancho total
   de lo escaneado, de lado a lado por la parte más ancha, incluido lo que sobresalga (si nada
   sobresale, es el diámetro del plato); por ejemplo, «Ancho: 26 cm». Antes de aplicar, el
   panel muestra cómo quedarán las otras dos: el modelo crece o se achica **parejo**, sin
   deformarse.
3. Al aplicar, el servidor **reescala el archivo**: genera uno nuevo a esa medida, apoyado
   sobre su base. Mientras tanto, y si el reescalado falla, el cliente sigue viendo el
   anterior, si estaba publicado. Reescalar no despublica. *(Propuesta: pregunta abierta 19.)*
4. Si una medida parece imposible para un plato (menos de 5 cm o más de 80 cm de ancho o
   de fondo), el panel lo advierte. Si el ancho y el fondo difieren más de un 15 %, avisa:
   «El modelo no es redondo o algo sobresale: mide la parte más ancha». Ninguno de los dos
   avisos impide aplicar.
5. Si el plato no es redondo y su lado mayor no queda de izquierda a derecha en la vista
   previa, lo correcto es volver a exportarlo de frente desde la app, no corregir la medida.

### 8. USDZ propio: el plan B del iPhone

1. En el iPhone, el visor genera el USDZ a partir del GLB cada vez que se toca «Ver en tu
   mesa». Si con un plato eso falla o se ve mal, el administrador puede subir **un USDZ
   propio** para ese plato. Va plegado, como opción avanzada.
2. Solo se acepta con un GLB vigente y sin un trabajo en curso, y debe medir lo mismo: el
   panel muestra las medidas del GLB y pide confirmar que el USDZ se revisó en un iPhone.
   *(Propuesta: pregunta abierta 13.)*
3. El servidor revisa que el USDZ esté bien formado. No lo procesa ni lo mide.
4. Si se reemplaza el GLB o se cambia su medida, el USDZ propio **se quita** cuando el GLB
   nuevo queda listo (el panel avisa antes). El iPhone vuelve al generado, que sí queda a la
   medida nueva. *(Propuesta: pregunta abierta 20.)*

### 9. Publicar, reemplazar y quitar

1. **«Publicar en AR»** es un interruptor por plato. Encenderlo exige un archivo vigente;
   apagarlo se permite siempre. Se guarda al tocarlo.
2. **Reemplazar** (subir otro .glb): mientras el nuevo se procesa, el cliente sigue viendo el
   actual, si estaba publicado. Cuando el nuevo queda listo, reemplaza al actual y el plato
   queda **sin publicar** hasta revisarlo (decisión 13). Si el nuevo falla, el actual sigue
   como estaba. Si estaba publicado, el panel lo advierte antes de subir.
3. **Quitar** borra el modelo y su USDZ, con confirmación. Un cliente que tenía la hoja
   abierta vuelve a la foto en el siguiente refresco.
4. La **lista de platos** muestra el estado 3D de cada uno: publicado, sin publicar,
   procesando o con error.
5. Con el **interruptor general en No**, la tarjeta lo avisa y dice dónde se cambia. Se puede
   preparar todo antes de encenderlo.

### 10. La guía de captura

Desde la tarjeta, **«Cómo escanear un plato»** abre esta guía. Vive en el código, con su
fecha de revisión *(propuesta: pregunta abierta 9)*, y dice el peso máximo vigente del
servidor. Su contenido obligatorio es este; las fuentes están en [[Realidad Aumentada de Platos]].

**Qué se necesita:** el celular con la app de escaneo (KIRI Engine en los dos sistemas;
RealityScan como alternativa en Android), una base giratoria (sirve una manual con marcas
cada 15°), una cartulina mate de un solo color, dos lámparas con difusor o una ventana sin
sol directo, una regla, un paño y el plato recién emplatado.

1. **Prepara el lugar antes de cocinar.** Cartulina detrás y debajo, la base al centro y luz
   suave desde arriba y desde un lado. Sin flash.
2. **Mide con la regla el ancho total de lo que vas a escanear**: de lado a lado por la
   parte más ancha, con el plato de frente, incluido lo que sobresalga. Si nada sobresale,
   es el diámetro. Anótalo: lo vas a escribir si las medidas no coinciden.
3. **Emplata como para servir** y limpia el borde: las gotas y las huellas salen en el 3D.
4. **Crea el escaneo en modo foto** (KIRI: Photo Scan; RealityScan: Object Mode), con el
   recorte automático del objeto.
5. **Bloquea enfoque y exposición** (mantén pulsado sobre el plato). Sin zoom.
6. **Primera vuelta** a la altura del plato, algo inclinado: unas 24 fotos, girando 15° cada
   vez. El plato debe ocupar más de la mitad de la pantalla.
7. **Segunda vuelta** a unos 30–45° por encima: otras 24.
8. **Tercera vuelta** casi desde arriba, 24 más, y de 6 a 10 primeros planos. Unas 80 fotos
   en total. Termina en unos 10 minutos desde que sirves.
9. **Revisa** que no falten zonas y envía a procesar.
10. **Recorta** la mesa, la base y la cartulina. Deja el plato con su vajilla. Si no es
    redondo, déjalo de frente: su lado mayor, de izquierda a derecha.
11. **Revisa el modelo:** gíralo y busca huecos, manchas o partes «derretidas». Si salió mal,
    repite: no lo publiques.
12. **Exporta en GLB** y súbelo en Administración → Menú → el plato → «Modelo 3D y realidad
    aumentada». Míralo en 3D y en tu mesa antes de publicarlo.

**Cómo exportar en cada app:** KIRI Engine → exportar → GLB. RealityScan en Android →
exportar → GLB. Object Capture en el iPhone Pro con LiDAR da el tamaño real, pero entrega
USDZ: se abre en Blender (Importar → USD) y se exporta como glTF 2.0 en un solo archivo
(.glb).

**Errores comunes:** flash o sol directo; gente o cosas moviéndose al fondo; un fondo con
dibujos; zoom o un cambio de exposición a mitad de la captura; fotos movidas por girar muy
rápido; pocas fotos desde arriba; vasos, hielo o cubiertos brillantes en el encuadre; no
recortar la base; olvidar la medida.

**Inocuidad:** nada que no sea comestible (sprays de escaneo, talco, maicena, laca) sobre un
plato que se va a servir, y no más de 2 horas fuera de temperatura segura (1 hora si hace
más de 32 °C).

### 11. El interruptor general

En **Configuración → Realidad aumentada → «Realidad aumentada en el menú»**:

| Valor | Qué pasa |
|---|---|
| **No** (al instalar) | Ningún cliente ve insignias, íconos ni modelos, aunque estén publicados. El panel sigue dejando subir, revisar y publicar |
| **Sí** | Los platos publicados muestran insignia e ícono |

- Apagarlo **no despublica** nada: al volver a encenderlo, vuelve lo que estaba publicado.
- Se guarda al tocarlo. Los otros dos sí/no de Configuración («Unificar estaciones» y «Los
  meseros también pueden cobrar») pasan a verse y a guardarse igual, sin cambiar su valor.
- **Cuándo lo ve el cliente:** un menú ya abierto lo refleja en su siguiente refresco, en 2
  minutos o menos (60 s del refresco del menú más hasta 60 s de la caché de configuración del
  servidor). Lo mismo vale para publicar, despublicar, reescalar, reemplazar o quitar un
  modelo. Un **texto** cambiado se ve al recargar el menú.

### 12. Qué ve el cliente, en resumen

| Interruptor | Modelo del plato | El cliente ve |
|---|---|---|
| No | Cualquiera | La hoja con foto. Sin insignia ni ícono |
| Sí | Sin modelo, o con un primer archivo en proceso o con error | La hoja con foto. Sin insignia ni ícono |
| Sí | Con archivo vigente, sin publicar | Igual |
| Sí | Con archivo vigente y publicado | Insignia «3D» e ícono de AR. También mientras se reescala o se procesa un reemplazo, y después de un reescalado fallido |

## Reglas

1. **Siempre a tamaño real.** En AR no se escala en ningún equipo. La escala viaja **dentro
   del archivo**, no en un ajuste del visor, porque cada visor del sistema lee el archivo
   por su cuenta.
2. **El servidor decide qué se ve.** La API pública entrega el modelo de un plato solo con
   el interruptor en Sí, «Publicar en AR» encendido y un archivo vigente, cualquiera sea el
   estado del último trabajo. Nunca para una promoción. Un modelo sin publicar no aparece en
   la API pública, igual que una promo programada ([[SPEC-023 - Promociones]]). Su archivo vive
   en `/media` con un nombre aleatorio que no se lista ni aparece en la API pública: quien
   tenga la dirección lo puede descargar, igual que una foto.
3. **Lo que no se pide no se descarga.** Ni el visor ni ningún modelo se descargan al abrir
   el menú ni al abrir una hoja: solo al tocar el ícono, o al entrar por el QR de un plato
   (`vista=3d`), que ya es pedirlo.
4. **Solo el administrador** sube, mide, publica y quita modelos, **también desde la API**.
5. **Nada del archivo se ejecuta ni se sirve tal como llegó.** Se revisa su estructura, se
   rechaza el que pida archivos externos y se procesa en un proceso aparte, con tiempo máximo;
   en producción, además, con la memoria limitada por el servicio y sin red, salvo la base de
   datos. Se guarda con un nombre generado, nunca con el que trae. El original no pasa por la
   carpeta pública y se borra al terminar, con éxito o con error.
6. **Un modelo nuevo no se publica solo.** Un archivo nuevo, al quedar listo, deja el plato
   sin publicar hasta revisarlo. Mientras se procesa, se sigue viendo el anterior.
7. **La escala se corrige en el archivo, pareja.** Una medida manda y las otras dos la siguen.
8. **El USDZ propio va atado a su GLB.** Si el GLB cambia, se quita.
9. **Las promociones no llevan modelo** en esta fase.
10. **Nada escrito a mano.** Los textos visibles del cliente salen de la configuración, y los
    colores, de los tokens del tema ([[SPEC-023 - Promociones]], regla 8). La única excepción
    son las frases que solo oye el lector de pantalla dentro del visor *(propuesta: pregunta
    abierta 10)*. El QR es negro sobre blanco por legibilidad.
11. **Sin terceros al mirar el menú.** Ni el visor ni sus decodificadores se piden a un CDN:
    el visor lo sirve cada instancia, y los decodificadores apuntan a la propia instancia (el
    modelo que entrega el servidor nunca los necesita). Ningún dato del cliente sale del
    sistema.
12. **Cada restaurante, sus archivos.** Los modelos viven en el `MEDIA_ROOT` de la instancia,
    con rutas relativas, y viajan con su respaldo ([[SPEC-009 - Portabilidad Multi-restaurante]]).
13. **Accesible.** La hoja atrapa y devuelve el foco, se cierra con Escape y se anuncia con
    el nombre del plato. El visor tiene texto alternativo en español y se maneja con
    teclado. Con `prefers-reduced-motion` no hay movimiento. Todo lo tocable mide 44 px o
    más, y nada desborda a 320 px ni con el teléfono en horizontal
    ([[SPEC-022 - Auditoria Responsive]]).
14. **Agotado no es invisible.** Un plato agotado se puede ver en 3D y en la mesa, pero no se
    puede agregar. *(Propuesta: pregunta abierta 1.)*
15. **Sin métricas de uso** en esta fase.
16. **Ninguna dirección muere de golpe.** Un archivo reemplazado o reescalado se sigue
    sirviendo durante un tiempo de gracia (10 minutos, ajustable) para que un menú ya abierto
    no falle antes de su siguiente refresco.

## Criterios de aceptación

Cada criterio dice cómo se comprueba. Los códigos (S1, P1…) los usa el plan para
relacionarlos con las decisiones del autor y con sus etapas.

### En el servidor — pruebas en `backend/menu/tests_modelo_3d.py` y `backend/herramientas/modelos3d/pruebas/`

- [ ] **S1** Solo el administrador sube, reescala, publica o quita un modelo. Sin sesión
      responde 401; mesero, cajero y cocina reciben 403, **también desde la API**
- [ ] **S2** Un archivo que no es GLB 2.0 (firma, versión, longitud, orden de los bloques o
      JSON) se rechaza con un mensaje en palabras, y no queda nada guardado. Un GLB válido con
      bloques de tipo desconocido después de JSON y BIN se acepta
- [ ] **S3** Un GLB que pide archivos externos (una `uri` en sus buffers o imágenes) se rechaza
- [ ] **S4** Un GLB con texturas KTX2, o con una extensión obligatoria no admitida, se
      rechaza nombrando el problema
- [ ] **S5** Un archivo de más del peso máximo responde 413 sin llegar a leerse entero (por su
      `Content-Length`). Uno que pasa esa revisión pero, ya leído, supera el máximo, también
      responde 413. Una subida sin `Content-Length` no se procesa (400)
- [ ] **S6** El archivo se guarda con un nombre generado (`<uuid>.glb`), nunca con el que
      trae. Mientras espera, queda fuera de `MEDIA_ROOT`, y se borra al terminar, con éxito o
      con error
- [ ] **S7** El GLB optimizado no usa Draco, meshopt, cuantización, KTX2, WebP ni
      `KHR_materials_unlit`: todos sus materiales son PBR de metal y rugosidad, y toda
      primitiva tiene `NORMAL`. Sus texturas son JPEG o PNG de 2048 px o menos, tiene a lo sumo
      el objetivo de triángulos más un 10 %, su base queda en y = 0 y centrada, y pesa 10 MB
      o menos
- [ ] **S8** Las medidas que informa el servidor son las del archivo: una caja de prueba de
      X = 20, Y = 10 y Z = 30 cm se informa como ancho 20,0 × fondo 30,0 × alto 10,0 cm
- [ ] **S9** Reescalar a «ancho = 26 cm» deja el ancho en 26,0 cm y las otras dos medidas en
      proporción. El archivo nuevo tiene otro nombre, y el anterior se borra pasado el tiempo
      de gracia
- [ ] **S10** Reemplazar o reescalar el GLB quita el USDZ propio cuando el GLB nuevo queda listo
- [ ] **S11** Se rechaza un USDZ propio comprimido, con rutas `..`, cuyo primer archivo no
      sea USD o con datos mal alineados
- [ ] **S12** Reemplazar un modelo publicado lo deja sin publicar cuando el nuevo queda listo.
      Mientras se procesa, la API pública sigue entregando el anterior; si el nuevo falla, el
      anterior sigue vigente y publicado
- [ ] **S13** Si el procesador falla o se pasa del tiempo, el modelo queda en «error» con un
      motivo legible. Si había un archivo vigente publicado, sigue publicado y
      `GET /api/platos/` lo sigue entregando
- [ ] **S14** Un trabajo viejo que termina después de una subida nueva, o después de que se
      quitara el modelo, no pisa nada: su resultado se descarta y su temporal se borra
- [ ] **S15** Un trabajo que quedó «procesando» porque el proceso murió se reintenta una vez;
      la segunda vez queda en error
- [ ] **S16** La API pública trae `modelo_3d` solo con el interruptor en Sí, «Publicar en AR»
      encendido y un archivo vigente, cualquiera sea el estado del último trabajo, y nunca
      para una promoción. En cualquier otro caso es `null`
- [ ] **S17** Detrás de un proxy HTTPS (`X-Forwarded-Proto: https`, con `DJANGO_PROXY_HTTPS`
      activo), las direcciones de la foto y del modelo salen con `https://`
- [ ] **S18** Borrar el plato o quitar su modelo borra los archivos del disco
- [ ] **S19** Django sirve los `.glb` como `model/gltf-binary` y los `.usdz` como
      `model/vnd.usdz+zip` aunque el sistema operativo no conozca esos tipos (la prueba usa
      una tabla de tipos limpia, sin la del sistema)
- [ ] **S20** Una promoción no acepta modelo (400)
- [ ] **S21** Tras reescalar o reemplazar un modelo, el archivo anterior se sigue sirviendo
      durante el tiempo de gracia (10 minutos por defecto) y después se borra
- [ ] **S22** Apagar y encender el interruptor general deja «Publicar en AR» igual en todos
      los modelos
- [ ] **S23** Con el procesador detenido, `GET /api/platos/<id>/modelo-3d/` dice
      `"procesador_activo": false` en 30 segundos o menos
- [ ] **S24** Un trabajo con error no deja su archivo en espera; dos subidas seguidas dejan un
      solo archivo en espera; y si el archivo subido ya no existe al procesarlo (por ejemplo,
      tras restaurar un respaldo), el modelo queda en error con «El archivo subido se perdió;
      súbelo de nuevo»
- [ ] **S25** Un escaneo con mínimos o máximos mal declarados, o con normales que no miden 1,
      no se rechaza: se corrige al reescribirlo, y la salida pasa el validador sin errores

### Panel — demostración en el PC y en el Android de prueba

- [ ] **P1** La tarjeta «Modelo 3D y realidad aumentada» aparece en la ficha de un plato ya
      guardado, y no en un plato nuevo ni en una promoción
- [ ] **P2** Al subir se ve el porcentaje y se puede cancelar. Después, «En cola»,
      «Optimizando…» y «Listo», sin recargar la página
- [ ] **P3** Con el modelo listo se ven la vista previa 3D con la caja medida y sus cotas,
      «A × F × A cm», los triángulos y el peso
- [ ] **P4** Al escribir la medida real de un eje se ve, antes de aplicar, cómo quedan las
      otras dos. Al aplicar cambian la vista previa y las medidas
- [ ] **P5** «Publicar en AR» solo se puede encender con un archivo vigente; apagarlo se
      permite siempre. Se guarda al tocarlo
- [ ] **P6** Con el interruptor general en No, la tarjeta avisa que ningún cliente ve los
      modelos y enlaza a Configuración
- [ ] **P7** Un error del servidor (formato, peso, proceso) se muestra en palabras, nunca
      como HTML
- [ ] **P8** La guía se abre desde la tarjeta y muestra los 12 pasos numerados en el orden de
      esta spec, cómo exportar en cada app, los errores comunes, la inocuidad, el peso máximo
      vigente y la fecha de revisión. Se lee completa a 320 px sin desborde
- [ ] **P9** Girar el modelo y soltar el dedo o el ratón fuera del formulario no cierra el
      formulario
- [ ] **P10** La fila del plato en la lista muestra su estado 3D: publicado, sin publicar,
      procesando o error
- [ ] **P11** Desde el Android se puede elegir y subir un `.glb` guardado por la app de
      escaneo; desde el iPhone, uno guardado en Archivos
- [ ] **P12** El USDZ propio exige la casilla de confirmación, y reemplazar o reescalar el GLB
      avisa antes que lo va a quitar
- [ ] **P13** Reemplazar un modelo publicado y Quitar piden confirmación. Una medida de menos
      de 5 cm o más de 80 cm, o un ancho y un fondo que difieren más de un 15 %, muestran su
      aviso sin impedir aplicarla
- [ ] **P14** Cerrar el formulario en «Optimizando…» y reabrirlo después muestra el estado al
      día («Listo», si terminó)
- [ ] **P15** Con el procesador detenido, la tarjeta dice «El procesamiento está detenido:
      avisa a quien administra el servidor» en lugar de «Optimizando…»
- [ ] **P16** La tarjeta dice que sus acciones se guardan al instante. Cerrar el formulario a
      mitad de una subida pide confirmación y, al confirmar, no queda ningún modelo pendiente

### Configuración — demostración en el PC, más pruebas en `backend/configuracion/tests.py`

- [ ] **K1** «Realidad aumentada en el menú» aparece en Configuración → Realidad aumentada
      como interruptor, **apagado** al instalar, y se guarda al tocarlo
- [ ] **K2** «Unificar estaciones» y «Los meseros también pueden cobrar» también se ven como
      interruptores, se guardan al tocarlos y conservan su valor
- [ ] **K3** Cambiar un texto de la AR (por ejemplo, «Ver en tu mesa») se ve en el menú del
      cliente al recargarlo, a más tardar 60 segundos después de guardarlo, sin tocar código
- [ ] **K4** Volver a cargar la configuración de demostración (`cargar_configuracion_demo`) no
      apaga el interruptor general si ya estaba encendido

### Cliente: la hoja — PC y teléfonos; recorrido automático en `pruebas/spec-026/`

- [ ] **H1** Tocar la foto o el nombre de cualquier plato, con o sin modelo, abre su hoja:
      desde abajo en el teléfono y como panel centrado desde `sm`
- [ ] **H2** Tocar «+» agrega al pedido sin abrir la hoja
- [ ] **H3** La hoja muestra nombre, precio, foto o inicial, descripción, alérgenos y
      métricas. La de una promo muestra lo que incluye
- [ ] **H4** Escape, la ✕, tocar fuera y el botón atrás cierran la hoja, y el foco vuelve al
      nombre del plato en su tarjeta
- [ ] **H5** Con la hoja abierta, Tab no sale de ella y el menú de fondo no se desplaza
- [ ] **H6** Abrir `/?plato=<id>` o `/m/<codigo>?plato=<id>` abre esa hoja al cargar. Al
      cerrarla, la página queda en la tarjeta del plato y el visitante no sale del sitio
- [ ] **H7** Un enlace a un plato que ya no está en el menú abre el menú con el aviso
      configurado
- [ ] **H8** La hoja de un plato agotado dice «Agotado hoy» y no tiene botón de agregar
- [ ] **H9** Con `prefers-reduced-motion`, la hoja aparece sin desplazarse ni escalar
- [ ] **H10** Sin desborde horizontal, y con la ✕, el ícono de AR, «Ver en tu mesa» y «Agregar
      al pedido» visibles sin desplazarse, a 320 × 568, 375 × 812, 768 × 1024, 812 × 375 y
      1366 × 768 px. Todo lo tocable mide 44 px o más ([[SPEC-022 - Auditoria Responsive]])
- [ ] **H11** Cambiar cada clave de texto de la tabla de parámetros del plan cambia lo que se
      ve en la hoja, el visor o el QR (el recorrido prueba un valor por clave). Excepción: las
      frases del lector de pantalla del visor (pregunta 10)
- [ ] **H12** «Agregar al pedido» en la hoja suma una unidad (suben el contador del «+» y el
      del botón flotante), cierra la hoja quitando `plato` de la dirección, y al reabrirla
      dice «· N en el pedido»
- [ ] **H13** Con la hoja abierta, agotar el plato desde cocina hace que el pie pase a
      «Agotado hoy» en 65 segundos o menos, sin cerrarse
- [ ] **H14** En el Android, un toque del botón atrás con la hoja abierta la cierra y deja la
      página en el menú, sin salir del sitio, también si la hoja se abrió desde un enlace

### Cliente: 3D y AR — en el equipo que dice cada criterio

- [ ] **A1** El ícono de AR aparece arriba en la hoja solo si el plato tiene modelo
      publicado y el interruptor está en Sí
- [ ] **A2** Tocar el ícono reemplaza la foto por el visor. El plato se gira con un dedo, el
      ratón o las flechas, se acerca pellizcando o con la rueda, y la cámara no baja del plano
      de la mesa (PC y los tres teléfonos)
- [ ] **A3** En el Android con Chrome, «Ver en tu mesa» abre la cámara dentro del navegador.
      El modelo queda sobre la superficie de la mesa, sin flotar ni hundirse a la vista (1 cm
      o menos contra la regla), y sigue ahí al rodear la mesa. Al salir, la hoja sigue
      abierta en la vista 3D, la dirección conserva `?plato=<id>` y el pedido tiene las mismas
      unidades
- [ ] **A4** En el iPhone normal y en el iPhone Pro, con Safari y con Chrome para iOS, «Ver en
      tu mesa» abre AR Quick Look con el plato sobre la mesa, en las mismas condiciones de A3.
      Al cerrarlo, la hoja y el pedido siguen igual
- [ ] **A5** El tamaño en AR es el real. Para cada plato de la etapa 0 se prueban dos modelos:
      uno de KIRI sin LiDAR, corregido en el panel con la medida de la regla, y uno de Object
      Capture sin corregir. Con una regla real apoyada en la mesa junto al plato servido y al
      modelo, el ancho del modelo (el lado mayor, si no es redondo), leído en la pantalla
      contra la regla, difiere 1 cm o menos del real (5 % o menos si mide más de 20 cm). En el
      Android y en los dos iPhone; en los iPhone, con el USDZ generado y también con uno
      propio. Las medidas se anotan en la bitácora
- [ ] **A6** En AR, pellizcar no cambia el tamaño del plato (Android y los dos iPhone)
- [ ] **A7** En el PC se ven el visor 3D, el aviso y el QR. Escaneado con cada teléfono, el
      QR abre ese mismo plato ya en 3D. En el Android con AR, el QR no aparece en ningún
      momento, con el modelo en caché y sin caché
- [ ] **A8** En el Android, negar el permiso de cámara al tocar «Ver en tu mesa» muestra el
      aviso de cámara con «Volver a intentar» y el QR; otro plato de la misma visita muestra
      el mismo aviso; «Volver a intentar» reabre el plato en 3D y, si hay algo en el pedido,
      avisa antes. En el iPhone, un modelo que no se puede preparar (un GLB de prueba con
      textura KTX2, cargado a mano) muestra el mismo aviso. Ningún mensaje en inglés
- [ ] **A9** Con USDZ propio, al tocar «Ver en tu mesa» el iPhone pide
      `/media/platos/modelos/<uuid>.usdz` (se ve en el inspector web de Safari o en el registro
      del servidor); sin él, no pide ningún `.usdz`
- [ ] **A10** Mientras carga se ven la foto (o la inicial) y el progreso. Si falla, un mensaje
      y «Reintentar»
- [ ] **A11** El visor tiene texto alternativo en español con el nombre del plato, y todo lo
      que anuncia el lector de pantalla al girarlo (las doce posiciones y la región de
      anuncios) está en español. Con `prefers-reduced-motion` no hay giro ni animación de ayuda
- [ ] **A12** Las tarjetas de los platos con AR publicado muestran la insignia «3D». No se
      toca, y no tapa las etiquetas ni el «+» (a 320 px y en escritorio)
- [ ] **A13** Tocar otra vez el ícono vuelve a la foto, también mientras el modelo carga
- [ ] **A14** Con la hoja de un plato abierta en el Android, reescalar su modelo desde el panel
      hace que el visor cargue el archivo nuevo sin error en 2 minutos o menos, y apagar el
      interruptor general quita la insignia y el ícono en 2 minutos o menos, sin recargar
- [ ] **A15** Abrir `?plato=<id>&vista=3d` de un plato sin modelo publicado, o con el
      interruptor en No, abre la hoja con la foto, sin aviso de error
- [ ] **A16** En un iPhone con iOS anterior a 15.5 y sin USDZ propio no aparece «Ver en tu
      mesa»: se ven el aviso y el QR (se prueba en el recorrido simulando el agente de usuario)
- [ ] **A17** *(Si se acepta la pregunta 24.)* En Firefox para Android y en la app de Google
      en iOS se ven el QR y «Copiar enlace», y el enlace copiado abre el plato en 3D en Chrome o
      Safari

### Rendimiento y recursos — pestaña Red del navegador y `vite build`

- [ ] **R1** Abrir el menú no descarga el visor ni ningún modelo. Abrir una hoja tampoco: solo
      tocar el ícono o entrar con `vista=3d`
- [ ] **R2** El JavaScript inicial del cliente crece 10 KB gzip o menos sobre lo medido en la
      etapa 0 del plan: **72,7 KB gzip** el 2026-10-28 (`index` 2,5 + `cliente` 57,0 +
      `ClienteMenu` 13,2, con `vite build`). Tope: 82,7 KB gzip
- [ ] **R3** Ningún modelo publicado pesa más de 10 MB. El objetivo es 5 MB
- [ ] **R4** Ver un plato en 3D no pide nada a un CDN externo (gstatic, jsDelivr): un GLB de
      prueba con Draco pide su decodificador a la propia instancia, nunca a gstatic
- [ ] **R5** Con el perfil «Fast 4G» de DevTools en el PC, y con datos móviles reales en el
      Android, desde tocar el ícono hasta ver un modelo de 5 MB pasan N segundos o menos (N se
      fija en la etapa 0; propuesta: 8 s). Con «Slow 4G» la barra avanza, y tocar otra vez el
      ícono vuelve a la foto

### Entorno de desarrollo — demostración con el celular de prueba

- [ ] **E1** Desde el celular conectado a Tailscale, `https://fedora.<tailnet>.ts.net` abre el
      menú y el panel, y la API devuelve las direcciones de fotos y modelos con `https://`

## Dependencias

- [[SPEC-003 - Menu del Cliente]] — la página, la tarjeta y las reglas de la ficha. Esta spec
  le agrega la hoja de detalle
- [[SPEC-002 - QR de Pedido]] — el carrito vive solo en memoria: una recarga lo pierde
- [[SPEC-023 - Promociones]] — la hoja de la promo pasa al marco común
- [[SPEC-007 - Administracion y Parametrizacion]] — el panel del menú, Configuración y los textos
- [[SPEC-009 - Portabilidad Multi-restaurante]] — los modelos viven en el `MEDIA_ROOT` de
  cada instancia y viajan con su respaldo
- [[SPEC-001 - QR de Mesa]] — el código de mesa que puede viajar en el QR del plato
- [[SPEC-017 - Agotar un Plato desde Cocina]] — el refresco de 60 s y el agotado
- [[SPEC-022 - Auditoria Responsive]] — los tamaños de prueba y los 44 px
- [[ADR-009 - La promocion es un tipo de plato]] — una sola hoja para plato y promo
- [[ADR-010 - Realidad aumentada en el navegador con model-viewer]] — el visor y la AR
- [[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]] — el procesamiento
- [[Realidad Aumentada de Platos]] — la investigación y las fuentes de la guía
- **Sin spec todavía: el paso a producción.** La AR en los celulares de los clientes exige
  HTTPS real ([[Preguntas Abiertas]], «Donde y como corre en produccion»)

## Plan de implementación

El plan completo vive en una nota aparte, [[SPEC-026 - Plan de implementacion]], por su
tamaño *(propuesta: pregunta abierta 18)*: arquitectura, modelo de datos, API, parámetros,
cada etapa con sus archivos y pruebas, la matriz de dispositivos, lo que la AR le exige a
producción, los riesgos y el esbozo de la Fase 2. En resumen:

| Etapa | Qué deja | Días |
|---|---|---|
| Después | Django 5.2 LTS, como cambio aparte, **fuera de esta tanda** (pregunta 16) | (1,5) |
| 0 | HTTPS con `tailscale serve` y prueba técnica con modelos de muestra | 1 |
| 1 | `Modelo3D`, migración y revisión de archivos | 1,25 |
| 2 | Procesador en segundo plano y optimizador en Node | 3 |
| 3 | API del panel y del cliente | 1,5 |
| 4 | Interruptor general y textos | 1 |
| 5 | Hoja de detalle para todos los platos (puede salir antes, pregunta 17) | 2,5 |
| 6 | Visor 3D y AR | 2,5 |
| 7 | Tarjeta del modelo y guía en el panel | 2,5 |
| 8 | Insignia «3D» y QR | 0,75 |
| 9 | Pruebas de punta a punta y matriz de dispositivos | 3 |
| 10 | Preparación de producción — **con el paso a producción, fuera de esta tanda** | (1,25) |
| — | Documentación | 0,5 |
| | **Total de esta tanda** | **≈ 19 días** (≈ 20,5 con producción, ≈ 22 con Django 5.2) |

Sin prisa (decisión 4), son unas cinco o seis semanas de calendario. La etapa 0 y la 9
*(cambiado el 2026-10-28)*: la etapa 0 ya no pide sesión de cocina; solo la 9 depende de
los platos que escanea el autor (pregunta 25).

## Preguntas abiertas

> [!success] Resueltas por el autor el 2026-10-28
> Aceptó **todas las propuestas**, con un cambio en la 16 (Django 5.2 va *después* de esta
> spec) y otro en la 25 (la etapa 0 se hace con modelos de muestra; los platos reales los
> escanea él en la fase de pruebas). Además sacó de esta tanda la etapa 10 del plan
> (preparación de producción), que se hace con el paso a producción. De la 25 solo quedan
> los datos que aporta el autor.

- [x] **1. ¿Un plato agotado se puede ver en 3D y en la mesa?** Propuesta: sí. El agotado se
      ve en gris en el menú, no se oculta ([[SPEC-003 - Menu del Cliente]]), y la hoja ya
      dice «Agotado hoy» y no deja agregar.
- [x] **2. ¿Las promociones pueden tener modelo 3D?** Propuesta: no en esta fase. La base de
      datos lo permitiría después sin migrar.
- [x] **3. ¿El modelo incluye la vajilla?** Propuesta: sí. Es parte de la presentación, y su
      ancho total es la medida que se toma con la regla.
- [x] **4. ¿Se guarda el archivo original subido?** Propuesta: no. Solo hasta procesarlo: los
      escaneos pesan decenas de MB, inflarían el respaldo, y el reescalado se hace sobre el
      optimizado sin perder calidad ([[ADR-011 - Los modelos 3D se optimizan en el servidor con gltf-transform]]).
- [x] **5. ¿Qué límites?** Propuesta: 100 MB por GLB subido, 30 MB por USDZ, 50.000
      triángulos, texturas de 2048 px, 5 MB de objetivo y 10 MB de máximo por modelo
      optimizado, 5 minutos por trabajo y 10 minutos de gracia para un archivo reemplazado. Van
      en el `.env` de cada instancia, porque deben coincidir con el servidor web. Se arranca
      con estos valores y se recalibran con los primeros escaneos reales del autor (etapa 9
      del plan).
- [x] **6. ¿El interruptor general arranca apagado?** Propuesta: sí, como «Unificar
      estaciones»: encenderlo antes de tener HTTPS y modelos mostraría algo roto.
- [x] **7. ¿Grupo propio en Configuración?** Propuesta: sí, «Realidad aumentada», con el
      interruptor y sus textos. Los textos generales de la hoja (Cerrar, Agregar al pedido)
      van en Identidad visual.
- [x] **8. ¿Los tres sí/no pasan a interruptor que guarda al tocar?** Propuesta: sí. Es lo
      que pide «interruptor» y estaba pendiente ([[Inicio]], «configuraciones como
      interruptores»).
- [x] **9. ¿La guía de captura vive en el código o en Configuración?** Propuesta: en el
      código, como un componente con fecha de revisión y con el contenido que fija la sección
      10 de esta spec. Es una ayuda de uso, no un dato del negocio
      ([[2026-09-07 - Parametrizacion de menu y negocio]]), y cuando cambien las apps se corrige
      una vez para todos los restaurantes.
- [x] **10. ¿Las frases que solo oye el lector de pantalla dentro del visor van en
      Configuración?** Son las doce posiciones al girarlo («vista de frente», «desde arriba»…),
      la invitación a girarlo y el nombre de la región de anuncios. Propuesta: no; en español,
      en el código. Son frases técnicas que nadie personaliza. Los textos visibles y los
      nombres de los botones sí van en Configuración.
- [x] **11. ¿El QR lleva la mesa?** Propuesta: sí, si el visitante entró por el QR de una
      mesa. Lo escanea alguien sentado en la misma mesa, cuyo código ya está impreso ahí.
- [x] **12. ¿Android solo por WebXR, sin Scene Viewer?** Propuesta: sí, mientras Scene
      Viewer siga roto (issue #5210 de model-viewer, abierto el 2026-10-26). Además, no deja
      saber si el teléfono tiene ARCore, y la decisión 8 pide QR en un teléfono sin AR
      ([[ADR-010 - Realidad aumentada en el navegador con model-viewer]]).
- [x] **13. ¿El servidor verifica las medidas del USDZ propio?** Propuesta: no en esta fase.
      El administrador confirma que lo revisó en un iPhone, y el USDZ se quita al cambiar el
      GLB. Medirlo exigiría `usd-core` (unos 29 MB, con licencia propia de Pixar) leyendo
      archivos no confiables.
- [x] **14. ¿Quién escanea, y con qué app?** Propuesta: el restaurante, con KIRI Engine (gratis,
      Android e iPhone). Las fotos se procesan en la nube de KIRI: hay que aceptarlo.
- [x] **15. ¿Pruebas automáticas del frontend?** Propuesta: un recorrido con Playwright en
      `pruebas/spec-026/`, fuera del producto, con su propio `requirements.txt` de versión
      exacta (hoy Playwright no está instalado en el proyecto), sin abrir una suite de
      frontend. Vitest se decide aparte, si un día se abre esa suite.
- [x] **16. ¿Se pasa a Django 5.2 LTS antes de abrir esta subida?** Django 5.0.14 no recibe
      parches de seguridad desde abril de 2025. Propuesta: sí, como un cambio aparte, antes
      de la etapa 1 (1,5 días con la suite completa). Así las restricciones nuevas ya se
      escriben con la forma actual. **Decidido (2026-10-28): sí, pero después de esta spec**,
      como cambio aparte y antes del paso a producción. Mientras tanto, las restricciones
      nuevas usan `check=`, como las de hoy, y se renombran al actualizar.
- [x] **17. ¿La hoja de detalle se puede construir y usar antes que el resto?** No depende de
      la AR ni del HTTPS. Propuesta: sí, con su propia migración de textos.
- [x] **18. ¿El plan de implementación va dentro de esta spec o en una nota aparte?**
      Propuesta: aparte, en [[SPEC-026 - Plan de implementacion]], enlazado desde la sección
      «Plan de implementación». Son unas 1.800 líneas, frente a unas 45 del plan de
      [[SPEC-023 - Promociones]].
- [x] **19. ¿Reescalar un modelo publicado lo deja publicado sin otra revisión?** Propuesta:
      sí. Solo cambia el tamaño, y lo pide el administrador al escribir la medida. Reemplazar
      el archivo sí despublica (decisión 13).
- [x] **20. ¿Reescalar o reemplazar el GLB quita el USDZ propio, aunque fuera uno de Object
      Capture con la escala real?** Propuesta: sí. El servidor no mide el USDZ (pregunta 13),
      así que no puede saber si sigue coincidiendo con el GLB nuevo. Se vuelve a subir después
      de revisarlo.
- [x] **21. ¿Se guarda el carrito en el navegador (`sessionStorage`) para que sobreviva a una
      recarga?** Haría falta al reintentar la cámara en Android, o si el teléfono descarta la
      pestaña al volver de la AR. Enmendaría [[SPEC-002 - QR de Pedido]] y
      [[SPEC-003 - Menu del Cliente]], que lo dejan solo en memoria a propósito. Propuesta: no en
      esta spec. Reintentar la cámara avisa antes de recargar, y si la prueba M24 del plan
      muestra que algún teléfono pierde la pestaña al volver de la AR, se propone la enmienda a
      SPEC-002 por separado.
- [x] **22. ¿Se muestra el peso del modelo junto al ícono (por ejemplo, «3,1 MB») para quien
      usa datos móviles?** Propuesta: no por ahora. El objetivo es 5 MB y tocar el ícono ya es
      pedirlo. El peso ya se guarda, así que mostrarlo después no pide migración.
- [x] **23. ¿Se muestra una nota «La presentación puede variar ligeramente»?** La AR promete
      tamaño real, y el plato servido nunca es idéntico al escaneado. Propuesta: sí, como texto
      configurable bajo «Ver en tu mesa». Si se deja vacío, no se muestra.
- [x] **24. En un teléfono sin AR, ¿qué acompaña al QR?** El QR pide escanearlo «con tu
      celular», pero el visitante ya está en su celular (Firefox en Android, la app de Google
      en iOS, el navegador interno de otra app). Propuesta: se mantiene el QR (decisión 8) y
      se agregan «Copiar enlace» y la nota «Ábrelo en Chrome (Android) o Safari (iPhone) para
      verlo en tu mesa», con textos configurables. Alternativa: mostrar el QR solo con puntero
      fino (ratón) y, en pantallas táctiles, solo el aviso y «Copiar enlace».
- [ ] **25. Datos para la etapa 0 (no son decisiones).** (a) Activar «HTTPS Certificates» en
      la consola de Tailscale. El nombre MagicDNS del PC ya se lee con `tailscale status`
      (`fedora.<tailnet>.ts.net`; el 2026-10-28 MagicDNS estaba activo y los certificados no),
      y quedará en los registros públicos de certificados. (b) El modelo exacto del Android:
      debe estar en la lista de ARCore; si no, se consigue otro antes de la etapa 6, o A3, A5 y
      A6 quedan sin marcar en Android, con la razón. (c) La versión de iOS de los dos iPhone.
      (d) *Cambiado el 2026-10-28:* no hay sesión de cocina antes de construir. La etapa 0
      usa modelos de muestra, y el autor escanea sus platos en la fase de pruebas (etapa 9),
      donde también se miden A5 y los límites de la pregunta 5.
