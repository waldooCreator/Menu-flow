# El programa que imprime

MenúFlow está en internet y no puede ver las impresoras de su restaurante.
Este programa sí: se deja abierto en **un computador del local** y manda cada
papel a su impresora.

Escoja un computador que esté encendido mientras el restaurante esté abierto y
que esté en la misma red (wifi o cable) que las impresoras. Con uno basta.

## Instalarlo en Windows

1. Instale **Python** desde <https://www.python.org/downloads/>. Siguiente,
   siguiente, listo.
2. Descomprima esta carpeta y haga doble clic en **instalar-windows.bat**.
   Si Windows pregunta, toque «Más información» y «Ejecutar de todas formas».
3. En MenúFlow entre a **Ajustes › Impresoras** y toque **Conectar un
   computador**. Sale un número de seis cifras.
4. Escriba ese número en la ventana negra.

Queda listo y se abre solo cada vez que prenda el computador.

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
