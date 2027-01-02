"""
Prueba sintética de rastros.detectar_rastro en un campo denso de estrellas (la Vía Láctea):

  1. Sin rastro: nada.
  2. Un satélite que cruza muchas estrellas brillantes: al borrarlas con su halo el rastro queda
     a trozos separados por huecos de ~20 px (el del 26-nov, de 12 sigmas, no se detectaba).
  3. Una fila de estrellas brillantes alineadas sin luz entre ellas: no es un rastro aunque Hough
     las pueda unir con huecos grandes.
  4. Confirmar: la recta de un satélite tiene luz a lo largo; una recta puesta en cielo vacío (como
     las del borde del resplandor de Orión con la lente empañada, 7-dic) no.
  5. Reparar: la franja del rastro (rastros.poligono_banda, alargada de borde a borde y movida con
     la matriz del alineado) se quita del apilado, en el sigma-clip de «las mejores»
     (apilado.apilar_sigma_clip) y en el incremental (apilado_incremental.Acumulador), y del rastro no
     queda nada; el resto de la foto sí cuenta.
  6. Cielo con degradado (M 78 bajo, 31-dic: el fondo sube 1,5 sigmas abajo): sin rastro, nada; una
     recta pegada al borde sin luz no se confirma; y un satélite, en diagonal o junto al borde, sí.

Uso: python herramientas/probar_rastros.py
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rastros  # noqa: E402
import apilado_incremental  # noqa: E402

LADO = 1600
FONDO, RUIDO = 3000.0, 50.0
fallos = []


def comprobar(cond, texto):
    print(("  ok    " if cond else "  FALLO ") + texto)
    if not cond:
        fallos.append(texto)


def estrella(img, x, y, flujo, sigma=1.6):
    r = int(4 * sigma) + 2
    x0, y0 = int(x), int(y)
    ys, xs = np.mgrid[max(0, y0 - r):min(LADO, y0 + r + 1), max(0, x0 - r):min(LADO, x0 + r + 1)]
    img[ys, xs] += flujo * np.exp(-((xs - x) ** 2 + (ys - y) ** 2) / (2 * sigma ** 2))


def campo(semilla):
    rng = np.random.default_rng(semilla)
    img = rng.normal(FONDO, RUIDO, (LADO, LADO)).astype(np.float32)
    for __ in range(1500):        # ~3300 estrellas en 3008² px el 26-nov (Cygnus a 2,9″/px): aquí algo más denso
        estrella(img, rng.uniform(0, LADO), rng.uniform(0, LADO), 40 * RUIDO * rng.pareto(1.6) + 3 * RUIDO)
    return img, rng


def rastro(img, x1, y1, x2, y2, pico, ancho=1.3):
    """Una línea gaussiana de `pico` ADU entre los dos puntos."""
    ys, xs = np.mgrid[0:LADO, 0:LADO].astype(np.float32)
    dx, dy = x2 - x1, y2 - y1
    largo = np.hypot(dx, dy)
    t = ((xs - x1) * dx + (ys - y1) * dy) / largo
    d = np.abs((xs - x1) * dy - (ys - y1) * dx) / largo
    img += np.where((t >= 0) & (t <= largo), pico * np.exp(-d ** 2 / (2 * ancho ** 2)), 0).astype(np.float32)


def prueba_confirmar_y_reparar():
    import cv2
    from apilado import apilar_sigma_clip
    print()
    print("Confirmar el rastro y quitar su franja")
    img, rng = campo(4)
    x1, y1, x2, y2 = 0.0, 1300.0, 1599.0, 380.0          # de borde a borde, como un satélite bajo
    con = img.copy()
    rastro(con, x1, y1, x2, y2, pico=3 * RUIDO)
    peq = rastros.media_resolucion(con)
    r = rastros.detectar_rastro(con, peq)
    clase = rastros.clasificar_rastro(peq, r) if r else None
    comprobar(r is not None and rastros.confirmar(r, clase),
              f"satélite de 3 sigmas: confirmado ({clase and clase['rasgos'].get('longitud')} px con luz)")

    # Recta de Hough sin rastro debajo: no se confirma
    falso = {"longitud": 900, "angulo": 62.0, "segmento": [700, 300, 1120, 1100]}
    clase_falsa = rastros.clasificar_rastro(rastros.media_resolucion(img), falso)
    comprobar(not rastros.confirmar(falso, clase_falsa), "recta sobre cielo sin rastro: no se confirma")
    if r is None:
        return

    # La franja, en la foto alineada: una traslación y un giro pequeños como los del dither
    ang = np.radians(0.4)
    M = np.array([[np.cos(ang), -np.sin(ang), 7.3], [np.sin(ang), np.cos(ang), -4.6]], dtype=np.float32)
    alineada = cv2.warpAffine(con, M, (LADO, LADO), flags=cv2.INTER_LINEAR)
    limpia = cv2.warpAffine(img, M, (LADO, LADO), flags=cv2.INTER_LINEAR)
    excluir = rastros.rasterizar(rastros.poligono_banda(r, clase, LADO, LADO, M), LADO, LADO)
    dentro = apilado_incremental.mascara_valida(M, LADO, LADO)
    resto = np.abs(alineada - limpia)[dentro & ~excluir]
    comprobar(float(resto.max()) < 0.3 * RUIDO, f"fuera de la franja no queda rastro (máximo {resto.max():.1f} ADU, ruido {RUIDO:.0f})")
    comprobar(excluir.mean() < 0.03, f"la franja es estrecha ({100 * excluir.mean():.1f} % de la foto)")

    # «Las mejores»: 8 fotos sin rastro y la alineada con rastro, con su franja excluida o no
    fotos = [limpia + rng.normal(0, RUIDO, limpia.shape).astype(np.float32) for __ in range(8)]
    con_franja = apilar_sigma_clip(fotos + [alineada], excluir=[None] * 8 + [excluir])
    sin_franja = apilar_sigma_clip(fotos + [alineada])
    sin_rastro = apilar_sigma_clip(fotos)
    zona = dentro.copy()
    zona[:20], zona[-20:], zona[:, :20], zona[:, -20:] = False, False, False, False
    sobre_rastro = excluir & zona
    err_con = float(np.abs(con_franja - sin_rastro)[sobre_rastro].mean())
    err_sin = float(np.abs(sin_franja - sin_rastro)[sobre_rastro].mean())
    comprobar(err_con < 0.5 * err_sin,
              f"sigma-clip: sobre la franja, {err_con:.1f} ADU de diferencia quitándola y {err_sin:.1f} sin quitarla")

    # Incremental: la referencia con las 8 limpias y la foto con rastro sumada después
    acu = apilado_incremental.Acumulador([{"r": f, "g": f, "b": f, "M": None} for f in fotos], k=10.0)
    antes = acu.cuenta["g"].copy()
    acu.anadir(alineada, alineada, alineada, None, excluir=excluir)
    sumados = acu.cuenta["g"] - antes
    comprobar(not sumados[excluir].any() and sumados[~excluir].mean() > 0.99,
              "incremental: la franja no se suma y el resto de la foto sí")
    acu2 = apilado_incremental.Acumulador([{"r": f, "g": f, "b": f, "M": None, "excluir": excluir if i == 0 else None}
                                           for i, f in enumerate(fotos)], k=3.0)
    comprobar(int(acu2.cuenta["g"][excluir].max()) <= 7 and int(acu2.cuenta["g"][~excluir & zona].min()) >= 1,
              "incremental: la franja de una foto de la referencia tampoco cuenta")


def prueba_degradado():
    print()
    print("Cielo con degradado")
    rampa = np.linspace(-1.5, 1.5, LADO, dtype=np.float32)[:, None] * RUIDO
    for semilla in (11, 12, 13, 14):
        img, __ = campo(semilla)
        comprobar(rastros.detectar_rastro(img + rampa) is None, f"degradado sin rastro (campo {semilla}): nada")

    img, __ = campo(11)
    img += rampa
    peq = rastros.media_resolucion(img)
    confirmadas = 0
    for y in range(LADO - 60, LADO - 4, 4):
        falso = {"longitud": 1000, "angulo": 0.0, "segmento": [300, y, 1300, y]}
        confirmadas += rastros.confirmar(falso, rastros.clasificar_rastro(peq, falso))
    comprobar(confirmadas == 0, f"rectas horizontales pegadas al borde sin luz: {confirmadas} confirmadas de 14")

    for nombre, linea in (("en diagonal", (0.0, 1300.0, 1599.0, 380.0)),
                          ("junto al borde de abajo", (0.0, 1560.0, 1599.0, 1575.0))):
        con = img.copy()
        rastro(con, *linea, pico=3 * RUIDO)
        peq = rastros.media_resolucion(con)
        r = rastros.detectar_rastro(con, peq)
        clase = rastros.clasificar_rastro(peq, r) if r else None
        comprobar(r is not None and rastros.confirmar(r, clase) and clase["tipo"] == "satelite",
                  f"satélite {nombre}: {clase and clase['tipo']}, {clase and clase['rasgos'].get('longitud')} px con luz")


def main():
    print("Rastros en un campo denso")
    img, __ = campo(1)
    comprobar(rastros.detectar_rastro(img) is None, "campo denso sin rastro: nada")

    # 2. Satélite con estrellas brillantes encima cada ~100 px (al borrarlas, huecos de ~20 px a media resolución)
    img, rng = campo(2)
    x1, y1, x2, y2 = 300.0, 1550.0, 520.0, 250.0
    rastro(img, x1, y1, x2, y2, pico=4 * RUIDO)
    for f in np.arange(0.03, 1.0, 0.075):
        estrella(img, x1 + f * (x2 - x1) + rng.normal(0, 1.5), y1 + f * (y2 - y1), 400 * RUIDO, sigma=2.2)
    r = rastros.detectar_rastro(img)
    esperado = np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180
    comprobar(r is not None and abs(r["angulo"] - esperado) < 2 and r["longitud"] >= rastros.FRACCION_LONGITUD * LADO,
              f"satélite que cruza {len(np.arange(0.03, 1.0, 0.075))} estrellas brillantes: {r}")

    # 3. Estrellas brillantes en fila, sin rastro entre ellas
    img, rng = campo(3)
    for f in np.arange(0.0, 1.0, 0.035):
        estrella(img, 200 + f * 1200, 400 + f * 900 + rng.normal(0, 1.0), 400 * RUIDO, sigma=2.2)
    comprobar(rastros.detectar_rastro(img) is None, "fila de estrellas brillantes sin luz entre ellas: no es un rastro")

    prueba_confirmar_y_reparar()
    prueba_degradado()

    if fallos:
        print(f"\n{len(fallos)} fallo(s)")
        sys.exit(1)
    print("\nTodo bien.")


if __name__ == "__main__":
    main()
