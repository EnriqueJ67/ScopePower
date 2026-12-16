# herramientas/probar_rastros_apilado.py
#
# Prueba de punta a punta del apilado con rastros y con «Aceptar todas las fotos», sin ASTAP:
# fotos sintéticas de un campo de estrellas pasan una a una por el apilador de verdad
# (apilado.ApiladorEnTiempoReal.procesar_imagen_fits) en una copia aislada del programa. El
# alineado de ASTAP se sustituye por la matriz con la que se ha movido cada foto.
#
#   - Dos fotos con un satélite (una de las que forman la referencia y otra después) entran en
#     el apilado sin la franja del rastro: no se descarta ninguna y en el resultado no queda
#     rastro. Sin quitar la franja, de un satélite débil como este quedan 1–3 ADU a lo largo de
#     la recta en el modo incremental (el sigma-clip de una referencia de 6 fotos no lo puede
#     rechazar); en «las mejores», con 13 fotos, el sigma-clip ya lo quita casi entero. Las
#     fotos se guardan en Rastros.
#   - Una foto movida (estrellas mucho más anchas): se descarta por calidad, salvo con
#     [Apilado] aceptar_todas = true.
#   - Con reparar_rastros = false las fotos con satélite se descartan como antes.
#
#   python herramientas\probar_rastros_apilado.py
#
# Sale con código 0 si todo pasa y 1 si no. Tarda alrededor de un minuto.

import configparser
import glob
import os
import shutil
import sys
import tempfile

import cv2
import numpy as np
from astropy.io import fits
from astropy.wcs import WCS

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COPIA = os.path.join(tempfile.gettempdir(), "scopepower_prueba_rastros_apilado")
LADO = 1000
FONDO, RUIDO = 1500.0, 30.0
FOTOS = 14
CON_RASTRO = (3, 10)        # una en la referencia (las 6 primeras) y otra con la referencia ya fijada
MOVIDA = 12
FALLOS = []


def comprobar(cond, texto):
    print(("  ok    " if cond else "  FALLO ") + texto)
    if not cond:
        FALLOS.append(texto)


def preparar_copia():
    """Copia aislada del programa: los .py, datos\\ y lo mínimo de static\\."""
    shutil.rmtree(COPIA, ignore_errors=True)
    for carpeta in ("static", "capturas", "logs"):
        os.makedirs(os.path.join(COPIA, carpeta), exist_ok=True)
    for ruta in glob.glob(os.path.join(RAIZ, "*.py")):
        shutil.copy(ruta, COPIA)
    for carpeta in ("datos", "traducciones"):       # datos\ no está en GitHub (Comprobar)
        if os.path.isdir(os.path.join(RAIZ, carpeta)):
            shutil.copytree(os.path.join(RAIZ, carpeta), os.path.join(COPIA, carpeta), dirs_exist_ok=True)
    for nombre in ("esperando.png", "logo_transparente.png", "logo.png"):
        origen = os.path.join(RAIZ, "static", nombre)
        if os.path.exists(origen):
            shutil.copy(origen, os.path.join(COPIA, "static", nombre))


def escribir_config(modo, reparar=True, aceptar_todas=False):
    cfg = configparser.ConfigParser()
    cfg.read(os.path.join(RAIZ, "config.example.ini"), encoding="utf-8")
    cfg["Dispositivos"]["exposicion_captura"] = "30"
    cfg["Dispositivos"]["numero_maximo_imagenes"] = "40"
    cfg["Dispositivos"]["FOCAL_LEN"] = "420"
    a = cfg["Apilado"]
    a["modo_apilado"] = modo
    a["fotos_referencia"] = "6"
    a["detectar_rastros"] = "true"
    a["detectar_luces"] = "true"
    a["reparar_rastros"] = "true" if reparar else "false"
    a["aceptar_todas"] = "true" if aceptar_todas else "false"
    a["guardar_rastros"] = "true"
    a["umbral_calidad"] = "0.5"
    with open(os.path.join(COPIA, "config.ini"), "w", encoding="utf-8") as f:
        cfg.write(f)


def cielo(rng):
    """Campo de estrellas (verdad, sin ruido) un poco mayor que la foto."""
    img = np.full((LADO, LADO), FONDO, dtype=np.float32)
    for __ in range(700):
        x, y = rng.uniform(0, LADO), rng.uniform(0, LADO)
        flujo = 30 * RUIDO * rng.pareto(1.5) + 8 * RUIDO
        r = 9
        x0, y0 = int(x), int(y)
        ys, xs = np.mgrid[max(0, y0 - r):min(LADO, y0 + r + 1), max(0, x0 - r):min(LADO, x0 + r + 1)]
        img[ys, xs] += flujo * np.exp(-((xs - x) ** 2 + (ys - y) ** 2) / (2 * 1.7 ** 2))
    return img


def satelite(img, x1, y1, x2, y2, pico, ancho=1.4):
    ys, xs = np.mgrid[0:LADO, 0:LADO].astype(np.float32)
    dx, dy = x2 - x1, y2 - y1
    largo = np.hypot(dx, dy)
    d = np.abs((xs - x1) * dy - (ys - y1) * dx) / largo
    img += (pico * np.exp(-d ** 2 / (2 * ancho ** 2))).astype(np.float32)


def serie(rng, base):
    """(foto RGB 3×H×W, matriz A cielo→foto) de cada foto; las de CON_RASTRO llevan un satélite."""
    fotos = []
    for i in range(FOTOS):
        A = cv2.getRotationMatrix2D((LADO / 2, LADO / 2), 0.15 * i, 1.0)
        A[:, 2] += (rng.uniform(-12, 12), rng.uniform(-12, 12))       # dither
        g = cv2.warpAffine(base, A, (LADO, LADO), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        if i == MOVIDA:
            g = cv2.GaussianBlur(g, (0, 0), 3.5)
        if i in CON_RASTRO:
            # Débil: uno brillante lo quita ya el sigma-clip; de uno así quedaban restos
            satelite(g, 0, 180 + 40 * i, LADO - 1, 760 - 30 * i, pico=4 * RUIDO)
        foto = np.stack([g * 0.9, g, g * 0.8]) + rng.normal(0, RUIDO, (3, LADO, LADO)).astype(np.float32)
        fotos.append((foto, A))
    return fotos


def pasar_serie(fotos, wcs_ref):
    """Las fotos por el apilador real; devuelve (estado final, apilado G alineado a la referencia, matriz de la referencia)."""
    for f in glob.glob(os.path.join("capturas", "*")) + glob.glob(os.path.join("static", "fotos", "rastros", "*")):
        os.remove(f)
    import apilado
    matrices = {}

    def transformada(ruta, ref_info, ruta_astap=None, info=None):
        return matrices[os.path.basename(ruta)], "ASTAP"

    apilado.generar_fits_monocromo_para_astap = lambda ruta, mono: None
    apilado.anotaciones.resolver_ini = lambda *a, **k: True
    apilado.rotacion_camara.anotar_ini = lambda *a, **k: None
    apilado.parse_ini_wcs = lambda ini: {"wcs": wcs_ref, "crpix": (LADO / 2, LADO / 2), "angle": 0.0}
    apilado.compute_astap_transform = transformada

    apilador = apilado.ApiladorEnTiempoReal("capturas", os.path.join("static", "resultado_apilado_preview.jpg"))
    apilado.apilador_global = apilador
    A_ref = None
    for i, (foto, A) in enumerate(fotos):
        nombre = f"img_20261207_2300{i:02d}.fits"
        if A_ref is None:
            A_ref = A
        # La referencia es la primera: la matriz lleva esta foto a la primera (foto→cielo→referencia)
        M = cv2.invertAffineTransform(A)
        M3 = np.vstack([M, [0, 0, 1]])
        R3 = np.vstack([A_ref, [0, 0, 1]])
        matrices[nombre] = (R3 @ M3)[:2].astype(np.float32)
        hdr = fits.Header()
        hdr["EXPTIME"] = 30.0
        hdr["DATE-OBS"] = f"2026-12-07T23:00:{i:02d}"
        ruta = os.path.join("capturas", nombre)
        fits.PrimaryHDU(data=np.clip(foto, 0, 65535).astype(np.float32), header=hdr).writeto(ruta, overwrite=True)
        apilador.procesando = True
        try:
            apilador.procesar_imagen_fits(ruta, ObjetosAnotados=False)
        finally:
            apilador.procesando = False
            apilador.terminar_fases()
    with fits.open(os.path.join("static", "resultado_apilado.fits")) as h:
        g = h[0].data[1].astype(np.float32)
    return apilado.obtener_estado_apilado(), g, A_ref


def resto_de_rastro(g, base, A_ref, i):
    """Brillo medio del apilado sobre la recta del satélite de la foto i (en la referencia), menos el cielo sin él."""
    limpio = cv2.warpAffine(base, A_ref, (LADO, LADO), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    linea = np.zeros((LADO, LADO), np.uint8)
    # La recta de la foto i, llevada a la referencia
    _, A = SERIE[i]
    M = cv2.invertAffineTransform(A)
    p = np.array([[0, 180 + 40 * i, 1], [LADO - 1, 760 - 30 * i, 1]], dtype=np.float64)
    q = (np.vstack([A_ref, [0, 0, 1]]) @ np.vstack([M, [0, 0, 1]]) @ p.T).T
    cv2.line(linea, tuple(int(v) for v in q[0, :2]), tuple(int(v) for v in q[1, :2]), 1, 1)
    sobre = linea.astype(bool)
    sobre[:40], sobre[-40:], sobre[:, :40], sobre[:, -40:] = False, False, False, False
    # Fuera de las estrellas (donde el cielo sin ruido está casi en el fondo)
    sobre &= limpio < FONDO + 0.5 * RUIDO
    diferencia = g - limpio
    nivel = float(np.median(diferencia[::4, ::4]))
    return float(np.mean(diferencia[sobre]) - nivel)


SERIE = None


def main():
    global SERIE
    import logging
    logging.disable(logging.WARNING)
    preparar_copia()
    os.chdir(COPIA)
    sys.path.insert(0, COPIA)
    import voz
    import humor
    voz.decir = lambda *a, **k: None
    humor.decir = lambda *a, **k: None

    rng = np.random.default_rng(12)
    base = cielo(rng)
    SERIE = serie(rng, base)
    hdr = fits.Header()
    hdr.update({"CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CRPIX1": LADO / 2 + 1, "CRPIX2": LADO / 2 + 1,
                "CRVAL1": 83.8, "CRVAL2": -5.4, "CD1_1": -2.9 / 3600, "CD1_2": 0.0, "CD2_1": 0.0, "CD2_2": 2.9 / 3600})
    wcs_ref = WCS(hdr)
    ruido_apilado = RUIDO / np.sqrt(FOTOS)

    for modo in ("incremental", "mejores"):
        print(f"\nModo {modo}: rastros quitados, foto movida descartada")
        escribir_config(modo)
        e, g, A_ref = pasar_serie(SERIE, wcs_ref)
        comprobar(e["reparadas_rastros"] == 2 and e["descartadas_rastros"] == 0,
                  f"las dos fotos con satélite entran sin su rastro ({e['reparadas_rastros']} quitados, {e['descartadas_rastros']} descartadas)")
        comprobar(e["total"] == FOTOS - 1 and e["descartadas_calidad"] == 1,
                  f"apiladas {e['total']} de {FOTOS}, {e['descartadas_calidad']} por calidad (la movida)")
        for i in CON_RASTRO:
            resto = resto_de_rastro(g, base, A_ref, i)
            comprobar(abs(resto) < 0.15 * ruido_apilado,
                      f"sin rastro de la foto {i} en el apilado ({resto:+.1f} ADU; ruido del apilado {ruido_apilado:.1f})")
        guardadas = glob.glob(os.path.join("static", "fotos", "rastros", "*.json"))
        comprobar(len(guardadas) == 2, f"las dos fotos con satélite, en Rastros ({len(guardadas)})")

    print("\nAceptar todas las fotos")
    escribir_config("incremental", aceptar_todas=True)
    e, g, A_ref = pasar_serie(SERIE, wcs_ref)
    comprobar(e["total"] == FOTOS and e["descartadas_calidad"] == 0 and e["aceptadas_igualmente"] >= 1,
              f"entran todas ({e['total']} de {FOTOS}; {e['aceptadas_igualmente']} aceptada(s) igualmente)")
    comprobar(e["aceptar_todas"] and e["reparadas_rastros"] == 2, "y los rastros se siguen quitando")

    print("\nSin reparar (reparar_rastros = false): como antes")
    escribir_config("incremental", reparar=False)
    e, g, A_ref = pasar_serie(SERIE, wcs_ref)
    comprobar(e["descartadas_rastros"] == 2 and e["reparadas_rastros"] == 0,
              f"las fotos con satélite se descartan ({e['descartadas_rastros']})")

    os.chdir(RAIZ)
    shutil.rmtree(COPIA, ignore_errors=True)
    print()
    if FALLOS:
        print(f"{len(FALLOS)} comprobaciones fallidas")
        return 1
    print("Todo bien")
    return 0


if __name__ == "__main__":
    sys.exit(main())
