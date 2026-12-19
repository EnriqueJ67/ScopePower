# importar_fits.py
#
# Importar a la galería un apilado hecho fuera de ScopePower (Siril, DeepSkyStacker,
# PixInsight, ASTAP...), por ejemplo el de un amigo con una réflex, para procesarlo en el
# editor de la galería (editor_fotos.py) como los apilados propios (dic-2026).
#
# El editor solo sabe abrir <Objeto>_<AAAAMMDD_HHMMSS>.jpg de static/fotos con su .fits
# hermano: un cubo RGB (3, H, W) lineal en ADU de 0 a 65535, de arriba abajo, con NSTACK
# (número de fotos) y EXPTOT (segundos en total) en la cabecera. Los umbrales de
# procesado.py (estrellas, fondo, halos) están en ADU, así que el cubo tiene que llegar en
# esa escala. Lo que cambia según el programa:
#
#   - escala: Siril y PixInsight guardan en coma flotante de 0 a 1 (se multiplica por
#     65535); los enteros de 16 bits ya van en ADU y los de 8 bits se pasan a 16;
#   - orden de las filas: Siril escribe ROWORDER = 'BOTTOM-UP' (la primera fila del fichero
#     es la de abajo): sin darle la vuelta, el cielo saldría en espejo;
#   - forma: (3, H, W) o (H, W, 3); una imagen en blanco y negro se repite en los tres
#     canales; una foto sin revelar (CFA, con BAYERPAT) no es un apilado y no se admite;
#   - número de fotos: NSTACK, STACKCNT (Siril) o NCOMBINE; exposición total: EXPTOT,
#     el número de fotos por EXPTIME / EXPOSURE (por foto) o LIVETIME (Siril: el tiempo medido);
#   - plate solving: si el FITS lo trae (WCS), se conserva (con la vuelta de las filas
#     aplicada) y se calcula el giro que deja el norte arriba (NORTEGIR / NORTEESP), como
#     en los apilados propios; las distorsiones SIP se quitan, no sobreviven a la vuelta.
#
# Después se revela con los ajustes del procesado de config.ini a resolución completa
# (editor_fotos.procesar_foto, lo mismo que «Guardar» en el editor), se firma y queda en la
# galería, lista para abrirla en el editor. Se hace en un hilo: un apilado de una réflex de
# 24 Mpx son 290 MB y tarda entre medio minuto y unos minutos según el PC. Estado en ESTADO.

import os
import re
import shutil
import logging
import threading
from datetime import datetime, timedelta, timezone

import numpy as np
import cv2
from astropy.io import fits
from unidecode import unidecode

import firma
import procesado
import editor_fotos
from idioma import _

log = logging.getLogger("scopepower.importar")

ESCALA_ADU = 65535.0
# Por encima de este máximo un FITS en coma flotante ya está en ADU (DeepSkyStacker, ASTAP);
# por debajo es de 0 a 1 (Siril, PixInsight). Con algo de margen por los píxeles calientes.
MAXIMO_NORMALIZADO = 2.0
LADO_MAXIMO = 12000             # px por lado: más es un mosaico enorme o un fichero que no es una foto
MARGEN_DISCO = 1.0e9            # bytes libres que se dejan después de importar
EXTENSIONES = (".fits", ".fit", ".fts")
CLAVES_COPIADAS = ("DATE-OBS", "OBJECT", "OBJCTRA", "OBJCTDEC", "INSTRUME", "TELESCOP", "FOCALLEN", "APERTURE",
                   "ISOSPEED", "GAIN", "OFFSET", "XPIXSZ", "YPIXSZ", "XBINNING", "YBINNING", "FILTER", "CCD-TEMP",
                   "SITELAT", "SITELONG", "PROGRAM", "SWCREATE")

ESTADO = {"en_curso": False, "ok": None, "mensaje": "", "archivo": ""}
_lock = threading.Lock()


class ErrorImportar(Exception):
    pass


# ── Lectura y conversión ──────────────────────────────────────────────────────
def _hdu_imagen(hdul):
    """El primer HDU con una imagen de 2 o 3 dimensiones (algunos programas dejan el primario vacío)."""
    for hdu in hdul:
        if getattr(hdu, "data", None) is not None and getattr(hdu.data, "ndim", 0) in (2, 3):
            return hdu
    raise ErrorImportar(_("El FITS no tiene ninguna imagen"))


def _a_cubo(datos, cabecera):
    """Datos del FITS -> cubo (3, H, W) float32, en el orden de filas del fichero."""
    if datos.ndim == 2:
        if cabecera.get("BAYERPAT") or cabecera.get("CFA"):
            raise ErrorImportar(_("Es una foto sin revelar (CFA), no un apilado: apílala antes en Siril o DeepSkyStacker"))
        datos = datos[np.newaxis]
        cubo = np.repeat(datos.astype(np.float32), 3, axis=0)
    elif datos.shape[0] == 3:
        cubo = datos.astype(np.float32)
    elif datos.shape[-1] == 3:
        cubo = np.transpose(datos, (2, 0, 1)).astype(np.float32)
    elif datos.shape[0] == 1:
        cubo = np.repeat(datos.astype(np.float32), 3, axis=0)
    else:
        raise ErrorImportar(_("El FITS no es una imagen en color ni en blanco y negro ({forma})",
                              forma=" × ".join(str(n) for n in datos.shape)))
    if max(cubo.shape[1:]) > LADO_MAXIMO or min(cubo.shape[1:]) < 64:
        raise ErrorImportar(_("Tamaño de imagen no admitido: {ancho} × {alto} px", ancho=cubo.shape[2], alto=cubo.shape[1]))
    return cubo


def _escala(cubo, tipo_original):
    """Factor que lleva el cubo a ADU de 0 a 65535 según el tipo de dato del fichero y su máximo."""
    if np.issubdtype(tipo_original, np.integer):
        return 257.0 if np.dtype(tipo_original).itemsize == 1 else 1.0
    muestra = cubo[:, ::4, ::4]
    maximo = float(np.nanmax(muestra)) if np.isfinite(muestra).any() else 0.0
    return ESCALA_ADU if maximo <= MAXIMO_NORMALIZADO else 1.0


def fotos_y_exposicion(cabecera):
    """(número de fotos, segundos en total) del apilado, con los nombres de cada programa."""
    n = 0
    for clave in ("NSTACK", "STACKCNT", "NCOMBINE"):
        try:
            n = int(float(cabecera.get(clave, 0) or 0))
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            break
    n = max(n, 1)
    def leer(clave):
        try:
            return max(float(cabecera.get(clave, 0) or 0), 0.0)
        except (TypeError, ValueError):
            return 0.0
    if leer("EXPTOT"):
        return n, leer("EXPTOT")
    # Por foto por el número de fotos: Siril pone en LIVETIME el tiempo medido (2418 s en 41 × 59 s),
    # que daría «58,976 s» por foto en la firma. LIVETIME solo si no hay exposición por foto o si
    # la que hay no cuadra con él (un programa que pone en EXPTIME el total).
    por_foto = leer("EXPTIME") or leer("EXPOSURE")
    total, medido = por_foto * n, leer("LIVETIME")
    if medido and (not total or total > 1.5 * medido):
        total = medido
    return n, total


def _wcs_volteado(cabecera, alto, volteado):
    """
    WCS de la cabecera para el cubo ya de arriba abajo (o None si no lo trae). Dar la vuelta
    a las filas cambia y por alto + 1 - y: CRPIX2 se refleja y la segunda columna de la
    matriz (PC o CD) cambia de signo. Sin SIP: no sobrevive a la vuelta y el editor no la usa.
    """
    if not str(cabecera.get("CTYPE1", "")).startswith("RA"):
        return None
    try:
        from astropy.wcs import WCS
        w = WCS(cabecera, naxis=2)
        if not w.has_celestial:
            return None
        w.sip = None
        w.wcs.ctype = [str(t).replace("-SIP", "") for t in w.wcs.ctype]
        if volteado:
            w.wcs.crpix[1] = alto + 1 - w.wcs.crpix[1]
            if w.wcs.has_cd():
                w.wcs.cd[:, 1] *= -1
            else:
                w.wcs.pc[:, 1] *= -1
        w.wcs.set()
        return w
    except Exception as e:
        log.warning("Importar: el WCS del FITS no se puede usar: %s", e)
        return None


def leer_apilado(ruta):
    """
    (cubo (3, H, W) float32 en ADU de arriba abajo, cabecera para el FITS de la galería,
    info) de un apilado de otro programa. info: programa, cámara, escala aplicada, si se le
    dio la vuelta y si trae plate solving.
    """
    try:
        hdul = fits.open(ruta, memmap=False)
    except Exception as e:
        raise ErrorImportar(_("No es un FITS válido: {e}", e=e))
    with hdul:
        hdu = _hdu_imagen(hdul)
        cab = hdu.header
        if hdu is not hdul[0]:
            cab = hdul[0].header.copy()
            cab.update(hdu.header)
        tipo = hdu.data.dtype
        cubo = _a_cubo(hdu.data, cab)
    cubo = np.nan_to_num(cubo, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
    factor = _escala(cubo, tipo)
    if factor != 1.0:
        cubo *= np.float32(factor)
    volteado = str(cab.get("ROWORDER", "")).strip().upper() == "BOTTOM-UP"
    if volteado:
        cubo = cubo[:, ::-1, :]
    cubo = np.ascontiguousarray(cubo, dtype=np.float32)
    alto, ancho = cubo.shape[1:]

    n, total = fotos_y_exposicion(cab)
    nueva = fits.Header()
    for clave in CLAVES_COPIADAS:
        if clave in cab:
            try:
                nueva[clave] = cab[clave]
            except Exception:
                pass
    nueva["NSTACK"] = (n, "Fotos apiladas")
    nueva["EXPTOT"] = (round(total, 3), "Exposicion total en segundos")
    programa = str(cab.get("PROGRAM") or cab.get("SWCREATE") or cab.get("CREATOR") or "").strip()
    nueva["IMPORTAD"] = (True, "Apilado importado de otro programa")
    w = _wcs_volteado(cab, alto, volteado)
    if w is not None:
        nueva.update(w.to_header())
        import anotaciones
        norte = anotaciones.norte_arriba(w, ancho, alto)
        if norte:
            nueva["NORTEGIR"] = (norte[0], "Giro horario (grados) que deja el norte arriba")
            nueva["NORTEESP"] = (bool(norte[1]), "Espejo previo para dejar el este a la izquierda")
    info = {"programa": programa, "camara": str(cab.get("INSTRUME", "") or "").strip(), "escala": factor,
            "volteado": volteado, "plate_solving": w is not None, "n_fotos": n, "exposicion_total": total,
            "ancho": ancho, "alto": alto}
    return cubo, nueva, info


# ── Nombre en la galería ──────────────────────────────────────────────────────
def _fecha_de(cabecera, por_defecto):
    """Fecha y hora locales de DATE-OBS (en UTC en el FITS), o `por_defecto`."""
    texto = str(cabecera.get("DATE-OBS", "") or "").strip()
    for formato in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, formato).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        except ValueError:
            continue
    return por_defecto


def objeto_por_defecto(cabecera, nombre_fichero):
    """OBJECT de la cabecera o, sin él, el nombre del fichero subido (sin extensión)."""
    objeto = str(cabecera.get("OBJECT", "") or "").strip()
    if not objeto:
        objeto = os.path.splitext(os.path.basename(nombre_fichero or ""))[0]
        objeto = re.sub(r"[_\-]+", " ", objeto).strip()
    return objeto or _("Importada")


def nombre_libre(objeto, fecha, carpeta):
    """<Objeto>_<AAAAMMDD_HHMMSS>.jpg que no pise otra foto (se corre un segundo si hace falta)."""
    base = editor_fotos.nombre_archivo_objeto(objeto)
    momento = fecha
    for __ in range(3600):
        nombre = "{}_{}".format(base, momento.strftime("%Y%m%d_%H%M%S"))
        if not any(os.path.exists(os.path.join(carpeta, nombre + ext)) for ext in (".jpg", ".fits", ".json")):
            return nombre + ".jpg"
        momento = momento + timedelta(seconds=1)
    raise ErrorImportar(_("No se encuentra un nombre libre en la galería"))


# ── Importar ─────────────────────────────────────────────────────────────────
def comprobar_espacio(bytes_subida, carpeta=None):
    """Lanza ErrorImportar si no cabe el fichero subido más el FITS convertido (unas dos veces)."""
    carpeta = carpeta or editor_fotos.CARPETA_FOTOS
    os.makedirs(carpeta, exist_ok=True)
    libre = shutil.disk_usage(carpeta).free
    if libre < 2.2 * bytes_subida + MARGEN_DISCO:
        raise ErrorImportar(_("No hay sitio en el disco: hacen falta {gb} GB libres",
                              gb=round((2.2 * bytes_subida + MARGEN_DISCO) / 1e9, 1)))


def importar(ruta_subida, nombre_fichero, objeto="", progreso=None):
    """
    Convierte el apilado de `ruta_subida`, lo deja en la galería como FITS de ScopePower y
    lo revela (JPG firmado y JSON). Devuelve el nombre del JPG. `ruta_subida` no se borra.
    """
    carpeta = editor_fotos.CARPETA_FOTOS
    os.makedirs(carpeta, exist_ok=True)
    if progreso:
        progreso(_("Leyendo el FITS..."))
    cubo, cabecera, info = leer_apilado(ruta_subida)
    objeto = (" ".join(str(objeto or "").split()) or objeto_por_defecto(cabecera, nombre_fichero))[:60]
    cabecera["OBJECT"] = unidecode(objeto)          # la cabecera FITS solo admite ASCII
    fecha = _fecha_de(cabecera, datetime.now().replace(microsecond=0))
    nombre = nombre_libre(objeto, fecha, carpeta)
    base, ruta_jpg, ruta_fits, ruta_json = editor_fotos.rutas(nombre)
    log.info("Importando %s como %s: %d × %d px, %s fotos, %.0f s, escala ×%g%s%s (%s, %s)", nombre_fichero, nombre,
             info["ancho"], info["alto"], info["n_fotos"], info["exposicion_total"], info["escala"],
             ", filas al revés" if info["volteado"] else "", ", con plate solving" if info["plate_solving"] else "",
             info["programa"] or "programa desconocido", info["camara"] or "cámara desconocida")
    try:
        fits.PrimaryHDU(cubo, cabecera).writeto(ruta_fits, overwrite=False)
        del cubo
        if progreso:
            progreso(_("Revelando a resolución completa..."))

        def _avance(subfase, fraccion):
            if progreso:
                progreso(_("Revelando a resolución completa ({p} %)...", p=int(fraccion * 100)))
        imagen, meta = editor_fotos.procesar_foto(nombre, dict(procesado.leer_config(), objeto=objeto), completa=True,
                                                   progreso=_avance)
        meta["editada"] = False
        meta["fecha"] = fecha
        meta["importada"] = {"fichero": os.path.basename(nombre_fichero or ""), "programa": info["programa"],
                             "camara": info["camara"]}
        cv2.imwrite(ruta_jpg, imagen, [cv2.IMWRITE_JPEG_QUALITY, editor_fotos.CALIDAD_GUARDADO])
        firma.guardar_meta(ruta_jpg, meta)
    except Exception:
        for ruta in (ruta_jpg, ruta_fits, ruta_json):
            try:
                if os.path.isfile(ruta):
                    os.remove(ruta)
            except OSError:
                pass
        raise
    log.info("Apilado importado en la galería: %s", nombre)
    return nombre


def importar_en_hilo(ruta_subida, nombre_fichero, objeto=""):
    """Lanza importar() en un hilo; estado en ESTADO. Borra `ruta_subida` al acabar."""
    with _lock:
        if ESTADO["en_curso"]:
            raise ErrorImportar(_("Ya se está importando otra foto"))
        ESTADO.update({"en_curso": True, "ok": None, "archivo": "", "mensaje": _("Leyendo el FITS...")})

    def _trabajo():
        try:
            nombre = importar(ruta_subida, nombre_fichero, objeto,
                              progreso=lambda texto: ESTADO.update({"mensaje": texto}))
            ESTADO.update({"ok": True, "archivo": nombre, "mensaje": _("Foto importada: {nombre}", nombre=nombre)})
        except ErrorImportar as e:
            ESTADO.update({"ok": False, "mensaje": str(e)})
        except Exception as e:
            log.exception("Error importando %s", nombre_fichero)
            ESTADO.update({"ok": False, "mensaje": _("No se pudo importar: {e}", e=e)})
        finally:
            try:
                os.remove(ruta_subida)
            except OSError:
                pass
            ESTADO["en_curso"] = False

    threading.Thread(target=_trabajo, name="importar-fits", daemon=True).start()
    return dict(ESTADO)


def ocupado():
    return bool(ESTADO["en_curso"])
