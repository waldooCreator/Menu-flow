---
tipo: spec
id: SPEC-028
estado: implementada
actualizado: 2026-12-28
tags: [impresoras, comandas, llamado, mesero, salon, pedido-directo, push]
---

# SPEC-028 — Impresoras, mesero de la mesa, llamado y pedido directo

> [!success] Aprobada por el autor el 2026-12-26
> Respondió las dudas 1 a 3; las demás quedaron con lo sugerido, avisado por escrito.
> Lo marcado **[propuesta]** se construye con esos valores.

## Mapa

```
Lo nuevo
├── A. Impresoras
│   ├── A1 Agregar impresoras (nuevo)
│   ├── A2 Una para cada estación y para caja (nuevo)
│   ├── A3 Papeles que salen solos (nuevo)
│   ├── A4 Recibo de pago (existe a mano; pasa a automático)
│   ├── A5 QR de mesas (existe; no cambia)
│   ├── A6 Programa que imprime en el local (nuevo)
│   └── A7 Fallas y cola [propuesta]
├── B. Llamar al mesero
│   ├── B1 Solo con el QR de la mesa (existe)
│   ├── B2 A quién le suena (cambia: de «cualquiera» a uno)
│   ├── B3 Alerta urgente (cambia)
│   ├── B4 «Voy en camino» (nuevo)
│   ├── B5 «Ya los atendí» (cambia: hoy es el único botón)
│   └── B6 Si no responde, al siguiente [propuesta]
├── C. Pedido directo desde la mesa
│   ├── C1 Interruptor en Ajustes (nuevo)
│   ├── C2 Mesa sin habilitar: ve la carta, no pide (nuevo)
│   ├── C3 Habilitar desde Salón (nuevo)
│   ├── C4 «Enviar a cocina» en vez del QR (nuevo)
│   ├── C5 Aviso «la mesa ya pidió» (nuevo)
│   └── C6 Cuándo se cierra [propuesta]
└── D. Mesero de la mesa (regla común de B y C)
    ├── D1 Cómo queda ligado (nuevo)
    ├── D2 Contador del día (nuevo)
    └── D3 Cambiar de mesero [propuesta]
```

## Qué hay hoy en el código (revisado el 2026-12-26)

- **Impresión:** solo `window.print()` del tiquete en `MeseroVentas.vue` y el QR en
  `AjustesZonas.vue`. No hay impresión en cocina, ni cuenta previa, ni ESC/POS.
- **Estaciones:** `estaciones.Estacion` y `Comanda`; `rutear_pedido()` ya reparte cada pedido.
  Es el punto natural para mandar a imprimir.
- **Llamado (SPEC-027):** `pedidos/llamados.py`. `destino_para(mesa)` devuelve el mesero del
  pedido abierto si tiene turno; si no, `None` = cualquiera. Estados: pendiente, atendido,
  cancelado (sin uso). «Voy para allá» marca atendido de una vez: hay que separarlo en dos.
- **Pedido:** `ConfirmarPedidoView` es el ÚNICO lugar que crea un `Pedido` (ADR-002: solo un
  mesero autenticado). **C4 cambia esa decisión**: hay que revisar el ADR. La garantía pasa
  a ser que un mesero habilitó la mesa. Conviene sacar la creación a una función común para
  las dos puertas.

## A. Impresoras

- `Impresora`: nombre, conexión (red: IP y puerto / USB), ancho (58/80), activa, última señal.
- `Estacion.impresora` (FK, null) y una impresora de caja. Una impresora sirve a varios lugares.
- `TrabajoImpresion` (cola): impresora, tipo, contenido, estado, intentos, creado. Se crea
  después del commit; un fallo de impresión **nunca** tumba un pedido ni un cobro.
- Un navegador no puede imprimir en silencio en una impresora escogida: hace falta un programa
  en el local que lea la cola e imprima (ESC/POS). Si el servidor vive en el local y las
  impresoras son de red, el propio servidor puede hacerlo (duda 2).

| Papel | Dónde | Cuándo |
|---|---|---|
| Comanda | Cada estación | Al entrar el pedido |
| Cambio / anulado | Misma estación | Al agregar o anular un plato (`Novedad`) |
| Cuenta previa | Caja | Al pedirla, antes de cobrar |
| Recibo de pago | Caja | Al cobrar |
| Domicilio | Caja | Al confirmar: dirección, teléfono, valor |
| Cierre de turno | Caja | Al cerrar |
| Prueba | La escogida | Botón en Ajustes |

Reimpresión: siempre marcada «Copia».

## D. Mesero de la mesa

- `Mesa.mesero` (FK, null). Se liga con lo primero que pase: «Voy en camino», habilitar la
  mesa o tomar el pedido. Se suelta al cobrar o liberar la mesa.
- **Contador:** pedidos no anulados de hoy (fecha local) por mesero. Candidatos: activos, con
  turno abierto y permiso `servicio.llamados`. Empate: quien lleve más tiempo sin ser llamado.
- **[propuesta]** Al cerrar turno se sueltan sus mesas; otro mesero puede tomarla desde Salón.

## B. Llamado

- Destino: `Mesa.mesero` si tiene turno; si no, el menor del contador. El cliente no escoge
  (el autor descartó mostrar la lista de meseros).
- Estados: `pendiente` → `en_camino` → `atendido`. El cliente ve «Avisamos a su mesero» →
  «Ya va en camino».
- Alerta: «Te solicitan en la Mesa X», pantalla completa con sonido y vibración si la app está
  abierta; si está cerrada, push. Un push no puede sonar sin parar: se repite hasta responder.
- **[propuesta]** Sin respuesta en N minutos pasa al siguiente.

## C. Pedido directo

> [!note] Cambió en [[SPEC-029 - Pase de la visita y carrito de la mesa]]: hace falta el pase del QR y se
> envía el carrito de toda la mesa.

- Parámetro en Ajustes › Operación, apagado de fábrica. Apagado, todo sigue igual (QR).
- Sin habilitar: carta completa; al pedir, «Llame al mesero para que le habilite el pedido».
- Salón: «Habilitar mesa para hacer pedido automático», también sin llamado previo. Liga al
  mesero y cierra el llamado pendiente.
- «Enviar a cocina»: endpoint público por código de mesa que valida en el servidor modo
  encendido, mesa habilitada, disponibilidad y precios; protege contra doble toque.
  Crea el pedido a nombre de `Mesa.mesero`, rutea, ocupa la mesa, imprime y le avisa.
- **[propuesta]** Se cierra al cobrar, al liberar o a mano: el QR de la mesa es fijo y una
  foto serviría para pedir desde afuera mientras la mesa siga habilitada.
- Domicilio no cambia.

## Decisiones (2026-12-26)

1. **Todo tipo de impresoras**, fáciles de conectar: red, USB y cualquiera instalada en el
   sistema operativo (incluye Bluetooth e impresoras de hoja).
2. **MenúFlow corre en internet, en un servidor propio del autor**, que lo administra. El
   servidor no ve la red del local: el programa puente es obligatorio. Sigue ADR-003 (una
   base por restaurante).
3. **Cada estación escoge** si usa pantalla, papel o los dos.
4. Sin respuesta en 2 minutos, al siguiente mesero. **Excepción:** si la mesa ya tiene
   mesero, no pasa a otro (el autor pidió «solo» el suyo): se avisa además a caja.
5. Sin meseros con turno abierto, se avisa a caja.
6. Mesa habilitada: varios pedidos hasta pagar. 7. Varios celulares, misma cuenta.
8. Los domicilios no suman al contador.

## Contratos de la API (fijos: backend y frontend se construyen a la vez)

### Mesero, llamado y pedido directo (app `pedidos`)
- `Mesa`: `mesero` (FK null), `pedido_habilitado` (bool). Se limpian al liberar la mesa o al
  cobrar su última cuenta abierta. Al cerrar turno se suelta el mesero de sus mesas.
- `GET /api/mesas/salon/` agrega por mesa `mesero: {id, nombre} | null` y
  `pedido_habilitado`; a la raíz, `pedido_directo` (modo encendido); a `llamado`, `estado`.
- **Meseros candidatos:** activos, turno abierto, permiso `servicio.llamados`, y que no sean
  admin ni cajero. **Caja** = usuarios activos de los roles cajero y admin.
- `Llamado.estado` suma `en_camino`. `POST /api/llamados/<id>/en-camino/` liga la mesa a quien
  responde (si no tenía mesero con turno); `POST /api/llamados/<id>/atender/` cierra. 409 si
  otro ya va o ya cerró.
- `GET /api/llamados/`: los dirigidos a mí, los sin destinatario, y los que yo llevo
  `en_camino`. Cada uno con `estado`, `para_mi`, `mio`.
- `GET /api/mesas/<codigo>/llamado/`: `llamado.estado` = `pendiente|en_camino|atendido`.
- **Escalado sin tareas de fondo:** se evalúa al consultar los dos GET anteriores (el celular
  del cliente ya sondea cada 4 s). Cada 30 s se repite el push; a los 120 s pasa al siguiente.
- `GET /api/mesas/<codigo>/pedido-directo/` (público): `{activo, habilitado}`.
- `POST /api/mesas/<codigo>/habilitar-pedido/ {habilitado: bool}` (`servicio.pedidos`): liga
  la mesa a quien habilita y cierra el llamado pendiente. 409 si el modo está apagado.
- `POST /api/mesas/<codigo>/tomar/` (`servicio.pedidos`): cambia el mesero de la mesa a mí.
- `POST /api/mesas/<codigo>/pedir/` (público)
  `{clave: uuid, nombre_cliente, items: [{plato, cantidad, observacion}]}` → 201
  `{pedido, mesa, total}`; misma `clave` → 200 con el mismo pedido; 403
  `{detalle, codigo: "no_habilitada"}`; 409 `{detalle, codigo: "agotado", platos: [ids]}`.
- Notificación al mesero: `tipo: "pedido_directo"`, mensaje «Mesa 7 ya pidió a cocina», + push.
- Parámetro booleano `pedido-directo-en-mesa` (grupo operación, apagado).

### Impresión (app nueva `impresion`)
- Permiso nuevo `admin.impresoras` (lo recibe el rol admin).
- `/api/impresoras/` CRUD: `{id, nombre, conexion: "red"|"sistema", direccion, puerto, cola,
  ancho: 58|80|0, lenguaje: "escpos"|"texto", copias, activa, puente, estado:
  "lista"|"sin_conexion"|"error"|"sin_probar", ultimo_error}`. USB y Bluetooth = `sistema`
  (se escogen de la lista que ve el puente). `ancho: 0` = hoja carta.
- `POST /api/impresoras/<id>/probar/`.
- `GET /api/impresion/lugares/` → `{estaciones: [{id, nombre, impresora, usa_pantalla}],
  caja: {impresora, papeles: {cuenta, recibo, domicilio, cierre_turno: bool}}}`;
  `PATCH /api/impresion/lugares/estacion/<id>/`, `PATCH /api/impresion/lugares/caja/`.
- `GET /api/impresion/puentes/` → `[{id, nombre, sistema, visto_en, conectado,
  impresoras_vistas: [{cola|direccion, nombre, conexion}]}]`; `DELETE .../<id>/`;
  `POST /api/impresion/puentes/codigo/` → `{codigo: "482913", vence_en}` (10 min).
- `GET /api/impresion/trabajos/?estado=fallido`; `POST .../<id>/reintentar/ {impresora?}`;
  `POST .../<id>/descartar/`.
- `POST /api/impresion/imprimir/ {papel: "comanda"|"cuenta"|"recibo"|"domicilio"|
  "cierre_turno", id}`: a mano; si ya había salido, marcado «COPIA». Permiso según el papel.
- Puente: `POST /api/puente/vincular/ {codigo, nombre, sistema}` → `{token}`;
  `POST /api/puente/latido/ {impresoras_vistas}`; `POST /api/puente/tomar/` →
  `[{id, impresora: {...}, datos: base64}]`; `POST /api/puente/trabajos/<id>/resultado/
  {ok, error}`. Cabecera `Authorization: Puente <token>` (el token se guarda con hash).
- `POST /api/puente/vincular/` acepta `anterior` (el token que ese computador tiene): se renueva el
  mismo en vez de quedar dos veces. `GET /api/impresion/puentes/` agrega `vinculado_en`.
- `GET /api/impresion/programa/?sistema=windows&codigo=482913` → el `.exe`; sin esos datos, el `.zip`.
- Estación solo papel (`usa_pantalla: false`): su comanda no sale en el tablero ni bloquea
  entregar el pedido. **Si su impresión falla o no hay puente, vuelve a salir en pantalla.**

## El programa de Windows en un solo archivo (2026-12-28)

El autor pidió que en el restaurante baste con un doble clic, sin instalar Python.

- Un `.exe` de 32 bits (sirve en Windows 10 y 11, también en cajas viejas). El archivo descargado lleva
  en el **nombre** la dirección y el número: al abrirlo se conecta sin preguntar nada.
- Se copia a la carpeta del usuario y se abre al iniciar sesión. No pide permiso de administrador.
- Ícono junto al reloj: verde conectado, gris sin conexión. Desde ahí se abre MenúFlow o se quita.
- Si el número venció sale una ventana que lo pide. Descargarlo otra vez actualiza el que había, sin
  duplicar el computador ni perder sus impresoras.
- Lo arma y lo prueba GitHub en un Windows de verdad (`.github/workflows/programa-windows.yml`), con
  impresoras falsas y una impresora instalada en Windows. **Al desplegar hay que copiar el `.exe` a
  `puente-impresion/`**; si falta, se entrega el `.zip` de siempre.
- **Pendiente:** firma digital (paga). Sin ella Windows muestra un aviso la primera vez y algún antivirus
  puede desconfiar. Falta probarlo con una impresora real.

## Sonido en cocina (2026-12-26)

- El tablero suena cuando llega una comanda nueva o cambia una ya enviada. Lo que ya estaba al
  abrir la pantalla, o al cambiar de estación, no suena.
- Si nadie toca la pantalla, repite a los 30 s y a los 60 s, y se calla. También se calla si la
  comanda se empieza desde otro aparato.
- Se enciende y apaga con el botón del parlante, por aparato. Encendido de fábrica.
- El navegador no deja sonar hasta el primer toque: mientras falte, el tablero lo pide.
- Requiere la pantalla de cocina abierta y encendida. Una estación solo papel no suena.

## Pedidos listos: alerta al mesero (2026-12-28)

- Cuando una estación marca «Listo», al mesero le sale una alerta verde con sonido en cualquier
  pantalla de MenúFlow. Es una tarjeta, no pantalla completa: la roja completa es solo del
  cliente que llama, y mientras esa suena la verde se calla.
- **Una sola alerta para todos**, de un renglón: «2 pedidos listos · Mesa 1 y Mesa 3». «Ver» la
  despliega encima, con cada mesa, la estación donde se recoge y si le falta otra parte. Con uno
  solo se responde ahí mismo.
- Se responde por mesa («Voy») o de una vez («Voy por los 2»). Responder marca la notificación
  como leída; entregar sigue siendo aparte, en la campana. Sin respuesta, suena cada 30 s. Abrir
  la campana no es responder. Tras cada cambio, la alerta ignora los toques medio segundo.
- Al teléfono va un solo push que se reemplaza (etiqueta `listos`), con todos los que siguen sin
  recoger. No se repite solo.
- Le llega al dueño del pedido (SPEC-006). Si ya no tiene turno, a quien atiende la mesa ahora.
  Si la comanda vuelve a salir, el aviso anterior se cierra.
- Solo cuenta lo que de verdad espera en la estación: si una novedad reabre la comanda, o el
  pedido se entrega o anula, sale de la alerta. Tampoco cuenta lo de hace más de 3 horas.
- `GET /api/pedidos/notificaciones/` agrega `destino`, `zona`, `grupo`, `estacion` y `por_recoger`, y devuelve las
  100 más recientes: se consulta cada 3 s y crecía sin límite.

## Orden

D, B y C en un mismo paquete; A en paralelo, en su propia app.

## Dependencias

[[SPEC-005]] · [[SPEC-012]] · [[SPEC-013 - La Cuenta]] · [[SPEC-014 - Turno de Caja y Cajas de Fondos]] ·
[[SPEC-027 - Salon por zonas, roles a la medida y llamado al mesero]] · ADR-002 (por revisar)
