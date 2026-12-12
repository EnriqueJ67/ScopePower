# teselas_dss.py
#
# «Cielo real» del planetario: las teselas HiPS del Digitized Sky Survey (DSS2 en color, las
# mismas que usan Celestia Atlas y Touch-N-Stars) pasan por el PC y se quedan guardadas en
# datos/dss/. Así el móvil no necesita Internet: lo que el PC ya descargó (al mirar el cielo en
# casa o con «Guardar para el campo») se ve también en el campo, donde el mini PC no tiene red.
#
# El navegador no puede guardarlas él: la caché del motor (Cache API) solo funciona en páginas
# https o en localhost, y el móvil abre ScopePower por http://IP.
#
# Sin Flask (se prueba en seco): obtener(ruta) devuelve los bytes del JPG o None.

import os
import re
import time
import logging
import threading
import configparser

import requests

log = logging.getLogger(__name__)

# Origen de las teselas: DSS2 color de STScI/CDS (el DEFAULT_DSS_SKY_SURVEY_SOURCE del motor)
URL_BASE = "https://stpubdata.s3.us-east-1.amazonaws.com/mast/skybackgrounds/DSSColor"
CARPETA = os.path.join("datos", "dss")
ORDEN_MAXIMO = 9
# Solo rutas HiPS de imagen: Norder3/Allsky.jpg o NorderK/DirD/NpixN.jpg (nada de ../ ni otras extensiones)
_RUTA = re.compile(r"^Norder(\d)/(?:Allsky|Dir(\d{1,7})/Npix(\d{1,10}))\.jpg$")

SEGUNDOS_SIN_RED = 30      # tras un fallo de red no se vuelve a intentar hasta pasado este rato
TIEMPO_ESPERA = 8          # segundos por descarga

_cerrojo = threading.Lock()
_sin_red_hasta = 0.0
_bytes_cache = None        # tamaño de la carpeta, calculado una vez y luego sumado al guardar
_descargadas = 0


def limite_mb(cfg=None):
    """[Planetario] dss_cache_mb de config.ini (0 = no guardar nada)."""
    if cfg is None:
        cfg = configparser.ConfigParser(strict=False)
        cfg.read("config.ini", encoding="utf-8")
    try:
        v = float(str(cfg.get("Planetario", "dss_cache_mb", fallback="2000")).replace(",", "."))
    except (ValueError, configparser.Error):
        v = 2000.0
    return max(0.0, min(100000.0, v))


def ruta_valida(ruta):
    """True si `ruta` es una tesela HiPS de imagen del DSS (y no sale de la carpeta)."""
    m = _RUTA.match(ruta or "")
    if not m:
        return False
    orden = int(m.group(1))
    if orden > ORDEN_MAXIMO:
        return False
    if m.group(2) is None:                    # Allsky solo existe en el orden 3
        return orden == 3
    directorio, pixel = int(m.group(2)), int(m.group(3))
    return pixel < 12 * 4 ** orden and directorio == (pixel // 10000) * 10000


def _fichero(ruta):
    return os.path.join(CARPETA, *ruta.split("/"))


def _tamano_carpeta():
    total, n = 0, 0
    for raiz, _d, ficheros in os.walk(CARPETA):
        for f in ficheros:
            try:
                total += os.path.getsize(os.path.join(raiz, f))
                n += 1
            except OSError:
                pass
    return total, n


def estado():
    """{"mb", "teselas", "limite_mb", "sin_red"} para la web."""
    total, n = _tamano_carpeta()
    return {"mb": round(total / 1e6, 1), "teselas": n, "limite_mb": limite_mb(),
            "sin_red": time.time() < _sin_red_hasta}


def _recortar(limite_bytes):
    """Borra las teselas menos usadas (fecha de acceso/modificación más antigua) hasta el 90 % del límite."""
    global _bytes_cache
    ficheros = []
    for raiz, _d, nombres in os.walk(CARPETA):
        for f in nombres:
            ruta = os.path.join(raiz, f)
            try:
                st = os.stat(ruta)
            except OSError:
                continue
            # El Allsky (todo el cielo en baja resolución) no se borra nunca
            ficheros.append((f.startswith("Allsky"), max(st.st_atime, st.st_mtime), st.st_size, ruta))
    total = sum(f[2] for f in ficheros)
    ficheros.sort()
    objetivo = limite_bytes * 0.9
    borradas = 0
    for protegida, _t, tam, ruta in ficheros:
        if total <= objetivo or protegida:
            break
        try:
            os.remove(ruta)
            total -= tam
            borradas += 1
        except OSError:
            pass
    _bytes_cache = total
    if borradas:
        log.info("Cielo real: %d teselas DSS borradas para no pasar de %.0f MB", borradas, limite_bytes / 1e6)


def _guardar(ruta, datos):
    global _bytes_cache, _descargadas
    limite = limite_mb() * 1e6
    if limite <= 0:
        return
    destino = _fichero(ruta)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporal = destino + ".tmp"
    with open(temporal, "wb") as f:
        f.write(datos)
    os.replace(temporal, destino)
    with _cerrojo:
        if _bytes_cache is None:
            _bytes_cache = _tamano_carpeta()[0]
        else:
            _bytes_cache += len(datos)
        _descargadas += 1
        if _bytes_cache > limite:
            _recortar(limite)


def en_cache(ruta):
    return ruta_valida(ruta) and os.path.exists(_fichero(ruta))


def obtener(ruta, descargar=None):
    """
    Bytes del JPG de la tesela `ruta` (p. ej. "Norder5/Dir0/Npix1234.jpg") o None si no es
    válida, no está guardada y no hay red. `descargar(url) -> bytes|None` es para las pruebas.
    """
    global _sin_red_hasta
    if not ruta_valida(ruta):
        return None
    fichero = _fichero(ruta)
    try:
        with open(fichero, "rb") as f:
            datos = f.read()
        try:
            os.utime(fichero)          # marca de uso para recortar primero lo que no se mira
        except OSError:
            pass
        return datos
    except FileNotFoundError:
        pass
    except OSError as e:
        log.debug("Cielo real: no se pudo leer %s (%s)", fichero, e)
    if time.time() < _sin_red_hasta:
        return None
    url = f"{URL_BASE}/{ruta}"
    try:
        if descargar is not None:
            datos = descargar(url)
        else:
            r = requests.get(url, timeout=TIEMPO_ESPERA)
            datos = r.content if r.status_code == 200 and r.content[:2] == b"\xff\xd8" else None
            if r.status_code != 200 and r.status_code != 404:
                log.debug("Cielo real: %s respondió %s", url, r.status_code)
    except requests.RequestException as e:
        _sin_red_hasta = time.time() + SEGUNDOS_SIN_RED
        log.info("Cielo real: sin conexión con el DSS (%s); solo se verán las teselas guardadas", type(e).__name__)
        return None
    if not datos:
        return None
    try:
        _guardar(ruta, datos)
    except OSError as e:
        log.warning("Cielo real: no se pudo guardar %s (%s)", ruta, e)
    return datos
