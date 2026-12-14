"""
Prueba sintética de rastros.detectar_luz (luces parásitas) con una nebulosa brillante en el centro,
como M 42 la noche del 11-dic:

  1. Fotos quietas: nada.
  2. Dither de 25 px: la nebulosa cambia de celda y su mediana sube, pero no es una luz (antes se
     descartaban las dos fotos siguientes a cada dither grande).
  3. La transparencia mejora un 10 %: la nebulosa sube en proporción, no es una luz.
  4. Una linterna que ilumina un lado de la foto (cielo oscuro): sí es una luz.
  5. Un salto general del 40 % del fondo: sí.
  6. Sin nebulosa, una subida pequeña en un rincón sigue saliendo como antes.

Uso: python herramientas/probar_luces.py
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rastros  # noqa: E402

ALTO, ANCHO = 1600, 2400
FONDO, RUIDO = 330.0, 15.0
fallos = []


def comprobar(cond, texto):
    print(("  ok    " if cond else "  FALLO ") + texto)
    if not cond:
        fallos.append(texto)


def foto(rng, dx=0.0, dy=0.0, nebulosa=600.0, transparencia=1.0, luz=None, fondo=FONDO):
    y, x = np.mgrid[0:ALTO, 0:ANCHO].astype(np.float32)
    cx, cy = ANCHO / 2 + dx, ALTO / 2 + dy
    r2 = (x - cx) ** 2 + (y - cy) ** 2
    # Núcleo estrecho y brillante sobre un halo ancho: mucho gradiente dentro de la celda central
    img = fondo + transparencia * (nebulosa * np.exp(-r2 / (2 * 90.0 ** 2))
                                   + 0.3 * nebulosa * np.exp(-r2 / (2 * 350.0 ** 2)))
    if luz is not None:
        img += luz(x, y)
    img += rng.normal(0, RUIDO, img.shape).astype(np.float32)
    return img


def analizar(img, historial):
    peq = rastros.media_resolucion(img)
    rejilla = rastros.rejilla_fondo(peq)
    __, ruido = rastros.mediana_mad(peq)
    luz = rastros.detectar_luz(rejilla, historial, ruido)
    return luz, (historial + [rejilla])[-rastros.FOTOS_HISTORIAL:]


def serie(rng, ultima, **previas):
    historial = []
    for _ in range(rastros.FOTOS_HISTORIAL):
        __, historial = analizar(foto(rng, **previas), historial)
    luz, __ = analizar(ultima, historial)
    return luz


def main():
    rng = np.random.default_rng(11)
    luz = serie(rng, foto(rng))
    comprobar(luz is None, f"fotos quietas con nebulosa: nada ({luz})")

    for dx, dy in ((25, 0), (-22, 0), (18, -18), (0, 25)):
        luz = serie(rng, foto(rng, dx=dx, dy=dy))
        comprobar(luz is None, f"dither de ({dx}, {dy}) px con la nebulosa en el centro: no es una luz ({luz})")

    luz = serie(rng, foto(rng, transparencia=1.1))
    comprobar(luz is None, f"transparencia +10 %: no es una luz ({luz})")

    linterna = lambda x, y: 100.0 * np.clip(1 - x / (ANCHO * 0.4), 0, 1)  # noqa: E731
    luz = serie(rng, foto(rng, dx=25, luz=linterna))
    comprobar(luz is not None and luz["zona"] < 1, f"linterna por la izquierda (y dither): es una luz ({luz})")

    luz = serie(rng, foto(rng, fondo=FONDO * 1.4))
    comprobar(luz is not None and luz["zona"] == 1.0, f"salto general del 40 %: es una luz ({luz})")

    rincon = lambda x, y: 25.0 * ((x > ANCHO * 0.85) & (y > ALTO * 0.85))  # noqa: E731
    luz = serie(rng, foto(rng, nebulosa=0, luz=rincon), nebulosa=0)
    comprobar(luz is not None, f"sin nebulosa, +25 ADU en un rincón: es una luz ({luz})")

    if fallos:
        print(f"\n{len(fallos)} fallo(s)")
        sys.exit(1)
    print("\nTodo bien.")


if __name__ == "__main__":
    main()
