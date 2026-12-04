"""
Prueba sintética de la corrección cosmética (cosmetica.py) y del borde del apilado
incremental (apilado_incremental.mascara_valida).

  1. Un mosaico RGGB con fondo, ruido y estrellas de FWHM 2 a 5 px, más píxeles calientes
     (normales y saturados) y fríos (restados de más por un dark más caliente): se
     corrigen todos y ninguna estrella cambia.
  2. Sin defectos no se toca nada.
  3. El borde del sensor en una foto alineada con un desplazamiento: la primera y la
     última columna tienen dato (antes la erosión las quitaba y solo quedaba la foto
     de referencia: una tira con cinco veces el ruido, Nebulosa del Mago del 26-nov).
  4. Un apilado ya hecho, como los que abre el editor de la galería: estrellas de todos
     los colores (también muy rojas y muy azules), nebulosas que solo dan rojo, picos
     de un solo canal con sus copias por dither y dos bordes de una sola foto. Se
     tapan los picos y los bordes y nada más; lo mismo en las capas de estrellas aparte.

Uso: python herramientas/probar_cosmetica.py
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import apilado_incremental  # noqa: E402
import cosmetica  # noqa: E402

LADO = 600
fallos = []


def comprobar(cond, texto):
    print(("  ok    " if cond else "  FALLO ") + texto)
    if not cond:
        fallos.append(texto)


def mosaico(semilla):
    """RGGB con fondo distinto por color, ruido y 120 estrellas (FWHM 2–5 px); devuelve (cfa, picos de estrella)."""
    rng = np.random.default_rng(semilla)
    fondo = np.zeros((LADO, LADO), np.float32)
    fondo[0::2, 0::2], fondo[0::2, 1::2], fondo[1::2, 0::2], fondo[1::2, 1::2] = 1800, 3400, 3400, 2200
    ys, xs = np.mgrid[0:LADO, 0:LADO].astype(np.float32)
    cielo = np.zeros((LADO, LADO), np.float32)
    picos = []
    for __ in range(120):
        x, y = rng.uniform(20, LADO - 20, 2)
        fwhm = rng.uniform(2.0, 5.0)
        s = fwhm / 2.355
        flujo = rng.uniform(800, 40000)
        cielo += flujo * np.exp(-((xs - x) ** 2 + (ys - y) ** 2) / (2 * s * s))
        picos.append((int(round(y)), int(round(x))))
    cfa = fondo + cielo * np.where(fondo == 3400, 1.0, 0.6) + rng.normal(0, 60, (LADO, LADO)).astype(np.float32)
    return np.clip(cfa, 0, 65535).astype(np.float32), picos


SIGMA_APILADO = 12.0
CIELO_APILADO = (1800.0, 3400.0, 2200.0)
BLANCO = (0.62, 1.0, 0.66)          # una estrella blanca en ADU sin calibrar: el verde manda


def _mancha(cubo, x, y, fwhm, pico, color):
    s = fwhm / 2.355
    r = int(4 * s) + 2
    x0, y0 = int(round(x)), int(round(y))
    ys, xs = np.mgrid[y0 - r:y0 + r + 1, x0 - r:x0 + r + 1].astype(np.float32)
    g = pico * np.exp(-((xs - x) ** 2 + (ys - y) ** 2) / (2 * s * s))
    for c in range(3):
        cubo[c, y0 - r:y0 + r + 1, x0 - r:x0 + r + 1] += color[c] * g


def apilado_sintetico(semilla, lado=640):
    """
    Cubo (3, lado, lado) como un apilado sin calibrar: cielo, ruido, 260 estrellas de
    FWHM 3,5–4,5 px (una de cada seis muy roja y otra muy azul) y 6 nebulosas de 9 px
    que solo dan rojo. Devuelve (cubo, lista de (x, y) de las estrellas y nebulosas).
    """
    rng = np.random.default_rng(semilla)
    cubo = np.empty((3, lado, lado), np.float32)
    for c in range(3):
        cubo[c] = CIELO_APILADO[c] + rng.normal(0, SIGMA_APILADO, (lado, lado))
    sitios = []
    for k in range(260):
        x, y = rng.uniform(30, lado - 30, 2)
        color = BLANCO
        if k % 6 == 0:
            color = (1.0, 0.45, 0.10)            # muy roja: el verde aún sube casi la mitad
        elif k % 6 == 1:
            color = (0.30, 0.80, 1.0)            # muy azul
        _mancha(cubo, x, y, rng.uniform(3.5, 4.5), float(np.exp(rng.uniform(np.log(150), np.log(20000)))), color)
        sitios.append((x, y))
    for __ in range(6):
        x, y = rng.uniform(40, lado - 40, 2)
        _mancha(cubo, x, y, 9.0, rng.uniform(300, 900), (1.0, 0.0, 0.0))
        sitios.append((x, y))
    return cubo, sitios


def _sitios_libres(sitios, lado, n, rng, distancia=26, margen=60):
    libres = []
    while len(libres) < n:
        x, y = rng.uniform(margen, lado - margen, 2)
        if all(np.hypot(x - a, y - b) > distancia for a, b in list(sitios) + libres):
            libres.append((float(x), float(y)))
    return libres


def probar_apilado_hecho():
    print("Apilado ya hecho (el editor de la galería)")
    lado = 640
    limpio, sitios = apilado_sintetico(5, lado)
    a = cosmetica.analizar_apilado(limpio)
    comprobar(a["picos"] == [] and not any(a["bordes"]),
              f"sin defectos no se encuentra nada ({len(a['picos'])} picos, bordes {a['bordes']})")
    comprobar(cosmetica.aplicar_apilado(limpio, a) is limpio, "...y el cubo se devuelve tal cual, sin copiarlo")

    rng = np.random.default_rng(6)
    sucio = limpio.copy()
    defectos = []                               # (x, y, canal)
    libres = _sitios_libres(sitios, lado, 9, rng)
    for k, (x, y) in enumerate(libres[:6]):     # seis píxeles calientes, cada uno con sus copias por dither
        c = k % 3
        for dx, pico in ((0.0, rng.uniform(300, 900)), (13.0, rng.uniform(200, 500)), (-13.0, rng.uniform(120, 250))):
            color = [0.0, 0.0, 0.0]
            color[c] = 1.0
            _mancha(sucio, x + dx, y, 2.6, pico, color)
            defectos.append((x + dx, y, c))
    # Una copia cae sobre una estrella débil: ya no es de un solo canal pura
    x, y, c = defectos[1]
    _mancha(sucio, x + 0.5, y + 0.5, 4.0, 70.0, BLANCO)
    _mancha(limpio, x + 0.5, y + 0.5, 4.0, 70.0, BLANCO)
    # Un rayo cósmico suelto, de una sola foto: fino y débil (M 33 del 13-nov: 64 ADU)
    for (x, y), c in zip(libres[6:9], (0, 1, 2)):
        color = [0.0, 0.0, 0.0]
        color[c] = 1.0
        _mancha(sucio, x, y, 2.0, 220.0, color)
        defectos.append((x, y, c))
    # Bordes de una sola foto: la primera columna y la última fila, con cinco veces el ruido
    for c in range(3):
        sucio[c, :, 0] += rng.normal(0, 5 * SIGMA_APILADO, lado)
        sucio[c, -1, :] += rng.normal(0, 5 * SIGMA_APILADO, lado)

    a = cosmetica.analizar_apilado(sucio)
    hallados = {p[:3] for p in a["picos"]}
    sin_hallar = [d for d in defectos if not any(abs(px - d[0]) <= 1.5 and abs(py - d[1]) <= 1.5 and pc == d[2]
                                                 for px, py, pc in hallados)]
    de_mas = [p for p in hallados if not any(abs(p[0] - d[0]) <= 1.5 and abs(p[1] - d[1]) <= 1.5 and p[2] == d[2]
                                             for d in defectos)]
    comprobar(not sin_hallar, f"los {len(defectos)} picos de un solo canal se encuentran (faltan {len(sin_hallar)})")
    comprobar(not de_mas, f"ninguna estrella (ni las muy rojas o azules) ni nebulosa roja se toma por pico: {de_mas}")
    comprobar(a["bordes"] == (False, True, True, False), f"bordes de una sola foto: abajo e izquierda ({a['bordes']})")

    copia = sucio.copy()
    arreglado = cosmetica.aplicar_apilado(sucio, a)
    comprobar(arreglado is not sucio and np.array_equal(sucio, copia), "el cubo de entrada no cambia")
    peor = 0.0
    for x, y, c in defectos:
        xi, yi = int(round(x)), int(round(y))
        resto = arreglado[c, yi - 3:yi + 4, xi - 3:xi + 4] - limpio[c, yi - 3:yi + 4, xi - 3:xi + 4]
        peor = max(peor, float(np.abs(resto).max()))
    # El canal tapado se rehace con los otros dos, así que lleva su ruido: el resto es ruido, no pico (120 a 900 ADU)
    comprobar(peor < 8 * SIGMA_APILADO, f"cada pico vuelve a su fondo: como mucho {peor:.0f} ADU de diferencia (ruido {SIGMA_APILADO:.0f}, picos de 120 a 900)")
    tocado = np.zeros((lado, lado), bool)
    for x, y, c in defectos:
        xi, yi = int(round(x)), int(round(y))
        tocado[yi - 9:yi + 10, xi - 9:xi + 10] = True
    tocado[:, 0] = tocado[-1, :] = True
    cambio = float(np.abs(arreglado - sucio)[:, ~tocado].max())
    comprobar(cambio == 0.0, f"fuera de los picos y de los bordes no cambia nada ({cambio:.0f} ADU)")
    comprobar(np.array_equal(arreglado[:, :-1, 0], sucio[:, :-1, 1]) and np.array_equal(arreglado[:, -1, 1:], sucio[:, -2, 1:]),
              "la columna y la fila del borde se copian de las de al lado")

    # Las capas de estrellas aparte del mismo apilado: la de estrellas es una fracción 0..1
    capa = np.clip((sucio - np.array(CIELO_APILADO, np.float32)[:, None, None]) / 65535.0, 0, 1)
    capa_limpia = cosmetica.aplicar_apilado(capa, a)
    x, y, c = defectos[0]
    xi, yi = int(round(x)), int(round(y))
    antes, despues = float(capa[c, yi, xi]), float(capa_limpia[c, yi, xi])
    comprobar(despues < 0.15 * antes, f"en la capa de estrellas el pico también se tapa (de {antes * 65535:.0f} a {despues * 65535:.0f} ADU)")

    # Fuera de la zona cubierta por todas las fotos no se buscan picos
    a = cosmetica.analizar_apilado(sucio, zona=(0, 0, lado, int(min(d[1] for d in defectos)) - 20))
    comprobar(a["picos"] == [], f"fuera de la zona cubierta no se busca ({len(a['picos'])} picos)")


def main():
    probar_apilado_hecho()
    print("Corrección cosmética")
    cfa, picos = mosaico(1)
    limpio, nc, nf = cosmetica.corregir(cfa)
    comprobar(nc == 0 and nf == 0 and np.array_equal(limpio, cfa), f"sin defectos no se toca nada ({nc} calientes, {nf} fríos)")

    rng = np.random.default_rng(2)
    estrella = np.zeros_like(cfa, bool)
    for y, x in picos:
        estrella[max(0, y - 6):y + 7, max(0, x - 6):x + 7] = True
    libres = np.argwhere(~estrella[4:-4, 4:-4]) + 4
    elegidos = libres[rng.choice(len(libres), 90, replace=False)]
    sucia = cfa.copy()
    calientes, frios = elegidos[:60], elegidos[60:]
    for k, (y, x) in enumerate(calientes):
        sucia[y, x] = 65535 if k % 4 == 0 else cfa[y, x] + rng.uniform(1500, 20000)    # saturados y normales
    for y, x in frios:
        sucia[y, x] = 0.0                                                                # restados de más
    corregida, nc, nf = cosmetica.corregir(sucia)
    resto = max(float(np.abs(corregida[y, x] - cfa[y, x])) for y, x in elegidos)
    comprobar(nc == len(calientes) and nf == len(frios),
              f"{len(calientes)} calientes (un cuarto saturados) y {len(frios)} fríos: corregidos {nc} y {nf}")
    comprobar(resto < 400, f"cada defecto vuelve a su fondo (como mucho {resto:.0f} ADU de diferencia, ruido 60)")
    cambio_estrellas = float(np.abs(corregida - sucia)[estrella].max())
    comprobar(cambio_estrellas == 0.0, f"ninguna estrella (FWHM 2–5 px, hasta 40 000 ADU) cambia: {cambio_estrellas:.0f} ADU")

    print("Borde del apilado incremental")
    M = np.array([[1.0, 0.0, -7.3], [0.0, 1.0, 2.6]])            # la foto se corre 7,3 px a la izquierda y 2,6 abajo
    valida = apilado_incremental.mascara_valida(M, 200, 150)
    comprobar(valida[50:100, 0].all() and not valida[50:100, -8:].any(),
              "la primera columna tiene dato; las últimas 8, que quedan fuera, no")
    comprobar(not valida[:3, 60].any() and valida[3:, 60].all() and valida[-1, 60],
              "arriba faltan las 3 filas que entran de fuera; la última fila del sensor sí tiene dato")
    comprobar(apilado_incremental.mascara_valida(None, 20, 10).all(), "la foto de referencia vale entera")

    if fallos:
        print(f"\n{len(fallos)} fallo(s)")
        sys.exit(1)
    print("\nTodo bien.")


if __name__ == "__main__":
    main()
