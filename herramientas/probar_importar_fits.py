# herramientas/probar_importar_fits.py
#
# Prueba sin equipo de «Importar FITS» de la galería (importar_fits.py): apilados hechos con
# otros programas pasan al formato de los propios y se abren en el editor. Sobre una galería de
# mentira en una carpeta temporal, con apilados sintéticos como los que escriben Siril,
# DeepSkyStacker o una cámara en blanco y negro.
#
#   python herramientas/probar_importar_fits.py
#
# Comprueba:
#   1. Siril (coma flotante de 0 a 1, ROWORDER = BOTTOM-UP, STACKCNT, EXPTIME por foto y
#      LIVETIME): el cubo llega en ADU, de arriba abajo, con NSTACK y EXPTOT;
#   2. su plate solving sigue apuntando a las mismas estrellas después de darle la vuelta a las
#      filas, y lleva el giro que deja el norte arriba;
#   3. DeepSkyStacker (coma flotante ya en ADU, sin ROWORDER) y enteros de 16 bits en (H, W, 3)
#      no se reescalan ni se voltean; los de 8 bits se pasan a 16;
#   4. una imagen en blanco y negro se repite en los tres canales y una foto sin revelar (CFA)
#      se rechaza con un mensaje;
#   5. importar deja en la galería JPG, FITS y JSON con el nombre <Objeto>_<fecha local>, sin
#      pisar otra foto, y el editor la abre con su número de fotos y su exposición;
#   6. un fichero que no es FITS no deja nada a medias en la galería.

import os
import sys
import shutil
import tempfile
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import datos_iers                # noqa: E402
datos_iers.configurar()
from astropy.io import fits      # noqa: E402
from astropy.wcs import WCS      # noqa: E402
import editor_fotos              # noqa: E402
import estrellas_aparte          # noqa: E402
import importar_fits             # noqa: E402
from probar_estrellas_aparte import cielo_sintetico      # noqa: E402

FALLOS = []
RAIZ = tempfile.mkdtemp(prefix="scopepower_importar_")
FOTOS = os.path.join(RAIZ, "fotos")
ENTRADA = os.path.join(RAIZ, "entrada")
os.makedirs(FOTOS)
os.makedirs(ENTRADA)
editor_fotos.CARPETA_FOTOS = FOTOS
editor_fotos.CARPETA_ORIGINALES = os.path.join(FOTOS, "originales")
estrellas_aparte.CARPETA_CAPAS = os.path.join(FOTOS, "capas")

ALTO, ANCHO = 300, 400
# Cielo en ADU, de arriba abajo, con un píxel marcado arriba a la izquierda para ver la orientación
CIELO = cielo_sintetico(ALTO, ANCHO)[0].astype(np.float32)
CIELO[:, 5, 7] = 30000.0
FECHA_UTC = "2026-12-11T23:01:29"


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def wcs_de_prueba(alto):
    """Plate solving de un campo de 400 × 300 px a 10″/px centrado en Orión, en el orden de filas de Siril."""
    w = WCS(naxis=2)
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    w.wcs.crval = [83.8, -5.4]
    w.wcs.crpix = [ANCHO / 2 + 0.5, alto / 2 + 0.5]
    giro = np.radians(25.0)
    escala = 10.0 / 3600.0
    w.wcs.cd = escala * np.array([[-np.cos(giro), np.sin(giro)], [np.sin(giro), np.cos(giro)]])
    return w


def siril(ruta):
    """Como Siril: 0..1, filas de abajo arriba, STACKCNT, EXPTIME por foto y LIVETIME, con WCS."""
    hdr = wcs_de_prueba(ALTO).to_header()
    hdr["ROWORDER"] = "BOTTOM-UP"
    hdr["STACKCNT"] = 41
    hdr["EXPTIME"] = 59.0
    hdr["LIVETIME"] = 2418.0
    hdr["DATE-OBS"] = FECHA_UTC
    hdr["INSTRUME"] = "Canon EOS 1500D"
    hdr["PROGRAM"] = "Siril 1.5.0"
    fits.writeto(ruta, (CIELO / 65535.0)[:, ::-1, :].astype(np.float32), hdr, overwrite=True)


print("1-2. Apilado de Siril")
ruta_siril = os.path.join(ENTRADA, "wide_DSLR.fits")
siril(ruta_siril)
cubo, cab, info = importar_fits.leer_apilado(ruta_siril)
comprobar(cubo.shape == (3, ALTO, ANCHO), "forma (3, H, W)")
comprobar(np.allclose(cubo, CIELO, rtol=1e-4, atol=0.05), "en ADU y de arriba abajo (el píxel marcado sigue arriba a la izquierda)")
comprobar(cab["NSTACK"] == 41 and abs(cab["EXPTOT"] - 41 * 59.0) < 1e-6, "NSTACK = 41 y EXPTOT = 41 × 59 s (no el LIVETIME)")
comprobar(info["volteado"] and info["escala"] == 65535.0 and info["plate_solving"], "info: volteado, ×65535, con plate solving")
w_orig = wcs_de_prueba(ALTO)
w_nuevo = WCS(cab, naxis=2)
# Una estrella en (x, y) de la imagen de arriba abajo está en la fila ALTO-1-y del fichero de Siril
x, y = 37.0, 52.0
cielo_orig = w_orig.all_pix2world([[x, ALTO - 1 - y]], 0)[0]
cielo_nuevo = w_nuevo.all_pix2world([[x, y]], 0)[0]
comprobar(np.allclose(cielo_orig, cielo_nuevo, atol=1e-6), "el plate solving apunta a la misma estrella después de la vuelta")
comprobar("NORTEGIR" in cab and "NORTEESP" in cab, "lleva el giro que deja el norte arriba")

print("3. DeepSkyStacker y enteros")
ruta_dss = os.path.join(ENTRADA, "Autosave.fits")
hdr = fits.Header()
hdr["NCOMBINE"] = 20
hdr["EXPTIME"] = 120.0
fits.writeto(ruta_dss, CIELO, hdr, overwrite=True)
cubo, cab, info = importar_fits.leer_apilado(ruta_dss)
comprobar(np.allclose(cubo, CIELO) and not info["volteado"] and info["escala"] == 1.0, "coma flotante en ADU: tal cual")
comprobar(cab["NSTACK"] == 20 and cab["EXPTOT"] == 2400.0, "NCOMBINE y EXPTIME por foto: 20 fotos, 2400 s")
ruta_u16 = os.path.join(ENTRADA, "u16.fits")
fits.writeto(ruta_u16, np.transpose(np.clip(CIELO, 0, 65535).astype(np.uint16), (1, 2, 0)), overwrite=True)
cubo, cab, info = importar_fits.leer_apilado(ruta_u16)
comprobar(cubo.shape == (3, ALTO, ANCHO) and np.allclose(cubo, np.clip(CIELO, 0, 65535).astype(np.uint16)),
          "16 bits en (H, W, 3): a (3, H, W) sin reescalar")
comprobar(cab["NSTACK"] == 1 and cab["EXPTOT"] == 0, "sin datos de fotos: 1 foto y exposición desconocida")
ruta_u8 = os.path.join(ENTRADA, "u8.fits")
fits.writeto(ruta_u8, (CIELO / 257.0).clip(0, 255).astype(np.uint8), overwrite=True)
cubo, __, info = importar_fits.leer_apilado(ruta_u8)
comprobar(info["escala"] == 257.0 and cubo.max() <= 65535.0, "8 bits: ×257")

print("4. Blanco y negro y CFA")
ruta_mono = os.path.join(ENTRADA, "mono.fits")
fits.writeto(ruta_mono, CIELO[1], overwrite=True)
cubo, __, __ = importar_fits.leer_apilado(ruta_mono)
comprobar(cubo.shape == (3, ALTO, ANCHO) and np.array_equal(cubo[0], cubo[2]) and np.allclose(cubo[1], CIELO[1]),
          "blanco y negro: el mismo plano en los tres canales")
ruta_cfa = os.path.join(ENTRADA, "cfa.fits")
hdr = fits.Header()
hdr["BAYERPAT"] = "RGGB"
fits.writeto(ruta_cfa, CIELO[1].astype(np.uint16), hdr, overwrite=True)
try:
    importar_fits.leer_apilado(ruta_cfa)
    comprobar(False, "una foto sin revelar (CFA) se rechaza")
except importar_fits.ErrorImportar as e:
    comprobar("CFA" in str(e), "una foto sin revelar (CFA) se rechaza: " + str(e))

print("5. Importar a la galería")
nombre = importar_fits.importar(ruta_siril, "wide_DSLR.fits", objeto="Vía Láctea en Perseo")
local = datetime.strptime(FECHA_UTC, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
esperado = "Via_Lactea_en_Perseo_" + local.strftime("%Y%m%d_%H%M%S") + ".jpg"
comprobar(nombre == esperado, "nombre {} (esperado {})".format(nombre, esperado))
base = os.path.join(FOTOS, os.path.splitext(nombre)[0])
comprobar(all(os.path.isfile(base + ext) for ext in (".jpg", ".fits", ".json")), "JPG, FITS y JSON en la galería")
info_editor = editor_fotos.info_foto(nombre)
comprobar(info_editor["hay_fits"] and info_editor["n_fotos"] == 41 and info_editor["objeto"] == "Vía Láctea en Perseo",
          "el editor la abre: 41 fotos, objeto con tildes")
comprobar(abs(float(info_editor["exposicion"]) - 59.0) < 0.01, "exposición por foto {:.3f} s".format(float(info_editor["exposicion"])))
segundo = importar_fits.importar(ruta_siril, "wide_DSLR.fits", objeto="Vía Láctea en Perseo")
comprobar(segundo != nombre and os.path.isfile(os.path.join(FOTOS, nombre)), "la segunda importación no pisa la primera: " + segundo)
sin_nombre = importar_fits.importar(ruta_dss, "Autosave.fits")
comprobar(sin_nombre.startswith("Autosave_"), "sin objeto ni OBJECT: el nombre del fichero ({})".format(sin_nombre))

print("6. Un fichero que no es FITS")
ruta_mala = os.path.join(ENTRADA, "malo.fits")
with open(ruta_mala, "wb") as f:
    f.write(b"esto no es un FITS" * 200)
antes = set(os.listdir(FOTOS))
try:
    importar_fits.importar(ruta_mala, "malo.fits")
    comprobar(False, "un fichero que no es FITS da error")
except importar_fits.ErrorImportar as e:
    comprobar(True, "un fichero que no es FITS da error: " + str(e))
comprobar(set(os.listdir(FOTOS)) == antes, "y no deja nada en la galería")

shutil.rmtree(RAIZ, ignore_errors=True)
print()
if FALLOS:
    print("❌ {} comprobaciones fallidas".format(len(FALLOS)))
    sys.exit(1)
print("✅ Importar FITS: todo bien")
