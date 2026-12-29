# El programa que imprime

MenúFlow está en internet y no puede ver las impresoras de su restaurante.
Este programa sí: se deja abierto en **un computador del local** y manda cada
papel a su impresora.

Escoja un computador que esté encendido mientras el restaurante esté abierto y
que esté en la misma red (wifi o cable) que las impresoras. Con uno basta.

## Instalarlo en Windows

1. En ese computador entre a MenúFlow, **Ajustes › Impresoras**, y toque
   **Conectar un computador**.
2. Toque **Descargar para Windows** y dele doble clic al archivo.

Eso es todo: queda conectado y se abre solo cada vez que prenda el computador.
Junto al reloj queda un ícono verde; gris quiere decir que no hay conexión. En
Windows 11 suele quedar guardado en la flechita **^**.

Si Windows muestra un aviso azul, toque «Más información» y «Ejecutar de todas
formas». Si pide un número, es el que sale en esa misma pantalla.

Para quitarlo: clic derecho en el ícono, **Quitar el programa de este
computador**.

### Si no se puede usar ese archivo

Con Python (<https://www.python.org/downloads/>) instalado, descomprima esta
carpeta, haga doble clic en **instalar-windows.bat** y escriba el número.

## Instalarlo en Linux

Abra una terminal en esta carpeta y escriba:

```bash
./instalar-linux.sh
```

Le pide el mismo número de seis cifras.

## En un Mac

Abra una terminal en esta carpeta y escriba:

```bash
python3 puente_impresion.py
```

Deje la ventana abierta mientras el restaurante trabaje.

## Conectar la impresora

| Su impresora | Qué hacer |
|---|---|
| Con cable de red o wifi | Enciéndala. En unos minutos aparece sola en MenúFlow. |
| Por USB | Instálela primero en el computador, como cualquier impresora. Después aparece en MenúFlow. |
| Por Bluetooth | Emparéjela con el computador e instálela. Después, igual que la de USB. |
| De hoja, de oficina | Igual que la de USB. En MenúFlow escoja papel **Hoja**. |

Si la de USB no trae programa de instalación, en Windows agréguela a mano y
escoja el fabricante **Generic** y el modelo **Generic / Text Only**. En Linux
y Mac, agréguela como impresora **Raw**.

## Si algo no sale

- **No imprime nada.** Mire que el computador esté encendido y con internet.
  En Ajustes › Impresoras dice si está conectado.
- **Símbolos raros en vez de letras.** En MenúFlow cambie la impresora a
  «Solo texto», en Más opciones.
- **La impresora de red no aparece.** Escriba su dirección a mano. Para
  saberla, apáguela y préndala con el botón de avanzar papel oprimido: casi
  todas imprimen una hoja donde dice «IP».
- **La de red dejó de imprimir de un día para otro.** Puede que le hayan
  cambiado la dirección. Pida que se la dejen fija en el módem.
- **Sale un papel con símbolos cada vez que imprime.** Su impresora no
  entiende cuando se le pregunta si tiene papel. En `config.json` agregue
  `"preguntar_estado": false` y vuelva a abrir el programa.

Si el papel de una comanda no sale, el pedido **no se pierde**: vuelve a
aparecer en la pantalla de esa estación, y en Ajustes › Impresoras queda en la
lista de papeles que no salieron.

## Dónde queda todo

- Windows: `%APPDATA%\MenuFlow-Impresion`
- Linux y Mac: `~/.config/menuflow-impresion`

Ahí están `registro.txt` (lo que ha pasado) y `config.json`. En ese último
está la clave de este computador: no se lo mande a nadie.

Para ver qué impresoras encuentra:

```bash
python3 puente_impresion.py --ver
```

Para quitar este computador, bórrelo en Ajustes › Impresoras. Deja de servir
al instante.
