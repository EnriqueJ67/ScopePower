# editor_fotos.py
#
# Editor de las fotos de la galería: vuelve a procesar el FITS apilado que se
# guarda junto a cada JPG (static/fotos/Objeto_AAAAMMDD_HHMMSS.fits, el cubo RGB
# lineal a campo completo) con los mismos controles que el panel "Procesado de la
# vista previa" del apilado, más:
#
#   - estirado: "multiescala" (el nuevo, sep-2026) o "stf" (el clásico), para
#     comparar los dos sistemas sobre la misma foto;
#   - firma (logo, autor, lugar, fecha, objeto, integración, coordenadas) sí/no;
#   - giro y espejo del encuadre (procesado.girar_campo), a mano o "norte arriba"
#     con el plate solving del FITS;
#   - centro del encuadre: con zoom, el recorte se hace alrededor de un punto
#     elegido (tocando la foto o buscando el objeto por sus coordenadas con el
#     plate solving) en vez del centro del campo;
#   - nombre del objeto: cambia el rótulo de la firma y, si se guarda, el nombre
#     de los tres ficheros (JPG, FITS y JSON), que es de donde la galería saca el
#     nombre y la fecha;
#   - cometa: si la foto tiene hermana (<objeto>_<fecha> y <objeto>_<fecha>_nucleo,
#     los dos apilados de la misma sesión), se puede procesar el apilado por las
#     estrellas, el del núcleo o la composición de los dos (cometa.componer:
#     cometa fijo y estrellas fijas).
#
#   - curvas por puntos de control (como las del Seestar): una para los tres
#     canales y una por canal, que se dibujan en el navegador.
#   - estrellas aparte (oct-2026): con StarNet2 instalado (estrellas_aparte.py),
#     el apilado se separa en objeto y estrellas (una vez por foto, en un hilo,
#     varios minutos; la pareja queda en static/fotos/capas/) y se procesan por
#     separado (procesado.procesar_capas): el objeto sin que las estrellas
#     estorben y las estrellas con su color; un deslizador de tamaño (0 = sin
#     estrellas) las devuelve con una pantalla. En la vista previa el navegador
#     recibe las dos capas y hace la pantalla él.
#
# Vista previa (oct-2026): el servidor procesa a media resolución (como en el
# apilado) solo hasta la BASE de color (procesado.color_base: estirado, contraste
# local, fondo neutralizado, color de las estrellas) y manda un paquete con la
# base en JPEG, las dos máscaras de estrellas en PNG, la firma como capa PNG con
# transparencia y el nivel del cielo; el navegador hace en vivo los ajustes
# rápidos (temperatura, brillo, SCNR, saturación, curvas: static/js/retoque.js)
# sobre esa base, sin volver a pedir nada mientras el mini PC apila. Síncrona,
# con un cerrojo para que solo haya una en marcha. Guardar: a resolución
# completa en un hilo (20-30 s en el mini PC), con los mismos ajustes rápidos en
# coma flotante (procesado.ajustes_rapidos), estado en EDICION. La primera vez
# que se guarda, el JPG y el JSON originales se apartan en
# static/fotos/originales/ para poder volver atrás ("Restaurar original").

import os
import re
import json
import math
import hashlib
import shutil
import logging
import tempfile
import threading
import configparser
from datetime import datetime

import numpy as np
import cv2
from astropy.io import fits
from unidecode import unidecode

import firma
import procesado
import cometa
import cosmetica
import estrellas_aparte
from idioma import _, fmt_num

SUFIJO_NUCLEO = "_nucleo"
COMPOSICIONES = ("estrellas", "cometa", "compuesta")
RADIO_COMETA = (10, 300, 40)      # mínimo, máximo y valor por defecto (px) del radio del cometa al componer

log = logging.getLogger("scopepower.editor")

CARPETA_FOTOS = os.path.abspath(os.path.join("static", "fotos"))
CARPETA_ORIGINALES = os.path.join(CARPETA_FOTOS, "originales")

# Lado mayor de la vista previa que se manda a la tablet (en el campo el wifi del
# SynScan da 0,5-2 Mbit/s: 1200 px a calidad 85 son ~350 KB)
ANCHO_PREVIEW = 1200
# En una pantalla grande (el PC de casa, no la tablet por el wifi del campo) la web pide la
# vista previa a este lado: la media resolución a la que se procesa, sin reducirla más
# (~2000 px en una foto de 4006, 1504 en una de 3008; ~1 MB). Ver lado_vista().
ANCHO_PREVIEW_GRANDE = 2400
CALIDAD_PREVIEW = 85
CALIDAD_GUARDADO = 92
TIFF_COMPRESION = 8         # Deflate (ZIP de Adobe): sin pérdida, la leen Photoshop, GIMP, Siril y PixInsight

# Claves de procesado que acepta el editor (las del panel del apilado + estirado + scnr)
CLAVES_FLOAT = ("fondo_objetivo", "compresion", "ruido", "nitidez", "contraste", "saturacion", "saturacion_estrellas", "scnr", "brillo", "temperatura",
                "tamano_estrellas", "intensidad_estrellas", "compresion_estrellas", "halo_estrellas", "realce")
CLAVES_BOOL = ("gradiente", "aplanar", "scnr_estrellas", "color_estrellas_uniforme", "estrellas_aparte", "halo_saturadas", "freno_saturacion")
ESTIRADOS = ("multiescala", "stf")
ZOOMS = (0, 25, 50, 75)

# Ajustes que no entran en la base de la vista previa: los aplica el navegador sobre ella
# (static/js/retoque.js) o solo cambian la firma, que se pinta aparte. Los demás la cambian y
# piden procesar de nuevo. herramientas/probar_editor_vista.py comprueba que la base no depende
# de ninguno de estos.
CLAVES_NAVEGADOR = ("brillo", "temperatura", "saturacion", "saturacion_estrellas", "scnr", "scnr_estrellas", "freno_saturacion",
                    "tamano_estrellas", "halo_estrellas", "curvas", "curvas_estrellas", "colores", "firma", "realce")
VISTAS_GUARDADAS = 80       # cuántas vistas previas se conservan en disco (hasta dos por foto, ~1 MB cada una)

EDICION = {"en_curso": False, "mensaje": "", "ok": None, "archivo": "", "nombre_nuevo": ""}
# «Resolución completa» del editor: la foto procesada entera como al guardar, sin guardarla,
# para mirarla al 100 % con el zoom. El JPG se queda en memoria (solo el último).
COMPLETA = {"en_curso": False, "mensaje": "", "ok": None, "archivo": "", "id": 0}
_jpg_completa = {"id": 0, "jpg": b""}
# «TIFF de 16 bits» del editor: la misma foto entera, sin firma y sin pasar por 8 bits,
# para retocarla fuera (Photoshop, GIMP...) sin partir de un JPG. Se queda en memoria (solo el último).
TIFF = {"en_curso": False, "mensaje": "", "ok": None, "archivo": "", "id": 0}
_tiff = {"id": 0, "datos": b"", "nombre": ""}
_lock_preview = threading.Lock()
_lock_cubo = threading.Lock()
_cache_cubo = {"ruta": None, "mtime": None, "cubo": None, "n": 0, "exposicion": 0.0, "zona": None, "balance": None,
               "defectos": None}     # lo que encontró cosmetica.analizar_apilado, para tapar lo mismo en las capas
_lock_norte = threading.Lock()
_cache_norte = {}      # (ruta_fits, mtime) -> (giro, espejo) que dejan el norte arriba y el este a la izquierda
_lock_compuesto = threading.Lock()
_cache_compuesto = {"clave": None, "cubo": None}
_lock_capas = threading.Lock()
_cache_capas = {"ruta": None, "mtime": None, "capas": None,     # (objeto, estrellas) de estrellas_aparte.cargar_capas
                "sin_halos": None}      # el objeto sin el halo de las estrellas saturadas (se hace la primera vez que se pide)


class ErrorEditor(Exception):
    pass


# ── Ficheros ────────────────────────────────────────────────────────────────
def rutas(nombre):
    """
    (base, ruta_jpg, ruta_fits, ruta_json) de una foto de la galería, o lanza
    ErrorEditor si el nombre no es un JPG simple dentro de static/fotos.
    """
    nombre = str(nombre or "")
    if nombre != os.path.basename(nombre) or not re.fullmatch(r"[A-Za-z0-9_.\-]+\.jpg", nombre):
        raise ErrorEditor(_("Nombre de imagen no válido"))
    ruta_jpg = os.path.abspath(os.path.join(CARPETA_FOTOS, nombre))
    if os.path.dirname(ruta_jpg) != CARPETA_FOTOS:
        raise ErrorEditor(_("Nombre de imagen no válido"))
    base = os.path.splitext(ruta_jpg)[0]
    return base, ruta_jpg, base + ".fits", base + ".json"


def partes_nombre(nombre):
    """
    'Lagoon_Nebula_20260911_234515.jpg' -> ('Lagoon_Nebula', '20260911_234515'); sin
    fecha -> (base, ''). El sufijo del apilado por el núcleo del cometa
    ('..._nucleo') no forma parte ni del objeto ni de la fecha.
    """
    base = os.path.splitext(os.path.basename(nombre))[0]
    if base.endswith(SUFIJO_NUCLEO):
        base = base[:-len(SUFIJO_NUCLEO)]
    m = re.fullmatch(r"(.+)_(\d{8}_\d{6})", base)
    return (m.group(1), m.group(2)) if m else (base, "")


def nombre_archivo_objeto(objeto):
    """
    Nombre de objeto -> parte del nombre de fichero, como al guardar desde el
    apilado: sin tildes ni eñes (las rutas de la galería solo admiten ASCII) y
    con guiones bajos en vez de espacios y signos.
    """
    limpio = re.sub(r"[^A-Za-z0-9\-]", "_", unidecode(" ".join(str(objeto or "").split())))
    return limpio.strip("_") or "Objeto"


def ruta_original(base):
    return os.path.join(CARPETA_ORIGINALES, os.path.basename(base) + ".jpg")


def pareja_cometa(nombre):
    """
    Si la foto forma pareja con su apilado hermano de la misma sesión
    (<objeto>_<fecha>.fits por las estrellas y <objeto>_<fecha>_nucleo.fits por el
    núcleo del cometa), devuelve {"estrellas": ruta_fits, "cometa": ruta_fits,
    "es_nucleo": bool, "hermano": nombre_jpg, "nucleo": [x, y] o None,
    "desplazamiento": [dx, dy] o None}; si no, None.
    """
    base, __, ruta_fits, __ = rutas(nombre)
    if base.endswith(SUFIJO_NUCLEO):
        base_est, base_com, es_nucleo = base[:-len(SUFIJO_NUCLEO)], base, True
    else:
        base_est, base_com, es_nucleo = base, base + SUFIJO_NUCLEO, False
    f_est, f_com = base_est + ".fits", base_com + ".fits"
    if not (os.path.isfile(f_est) and os.path.isfile(f_com)):
        return None
    hermano = (base_est if es_nucleo else base_com) + ".jpg"
    nucleo = desplazamiento = None
    try:
        h = fits.getheader(f_com)
        if "NUCLEOX" in h and "NUCLEOY" in h:
            nucleo = [float(h["NUCLEOX"]), float(h["NUCLEOY"])]
        if "COMETDX" in h and "COMETDY" in h:
            desplazamiento = [float(h["COMETDX"]), float(h["COMETDY"])]
    except Exception as e:
        log.warning("No se pudo leer la cabecera del apilado del cometa %s: %s", f_com, e)
    return {"estrellas": f_est, "cometa": f_com, "es_nucleo": es_nucleo,
            "hermano": os.path.basename(hermano) if os.path.isfile(hermano) else "",
            "nucleo": nucleo, "desplazamiento": desplazamiento}


def info_foto(nombre):
    """
    Lo que necesita la pantalla del editor: metadatos de la firma (JSON hermano
    o nombre/FITS), si hay FITS, si hay original apartado y los ajustes con que
    se editó la última vez (o los del config si nunca se editó).
    """
    base, ruta_jpg, ruta_fits, ruta_json = rutas(nombre)
    if not os.path.isfile(ruta_jpg):
        raise ErrorEditor(_("Imagen no encontrada"))
    meta = firma.meta_de_archivo(ruta_jpg)
    ajustes = meta.get("ajustes") or {}
    # Sin editar todavía: el procesado del config y el encuadre (zoom, giro, espejo) con que se guardó
    base_cfg = dict(procesado.leer_config(), **(meta.get("encuadre") or {}))
    completos = ajustes_desde(dict(base_cfg, **ajustes)) if ajustes else ajustes_desde(base_cfg)
    if "estirado" not in ajustes:
        # Foto guardada antes del editor: la firma dice si iba firmada; el estirado
        # que se usó no consta (STF hasta el 13-sep-2026), se parte del actual
        completos["firma"] = bool(meta.get("firmada", True))
    hdr = {}
    if os.path.isfile(ruta_fits):
        try:
            h = fits.getheader(ruta_fits)
            hdr = {"n_fotos": firma.fotos_de_cabecera(h)[0], "exp_total": float(h.get("EXPTOT", 0) or 0),
                   "ancho": int(h.get("NAXIS1", 0) or 0), "alto": int(h.get("NAXIS2", 0) or 0)}
        except Exception as e:
            log.warning("No se pudo leer la cabecera de %s: %s", ruta_fits, e)
    pareja = pareja_cometa(nombre)
    if pareja and "composicion" not in ajustes:
        completos["composicion"] = "cometa" if pareja["es_nucleo"] else "estrellas"
    return {
        "nombre": os.path.basename(ruta_jpg),
        # Estrellas aparte: si StarNet2 está instalado y si esta foto ya tiene las capas separadas
        "starnet": {"disponible": estrellas_aparte.disponible(), "producto": estrellas_aparte.NOMBRE_PRODUCTO,
                    "capas": os.path.isfile(ruta_fits) and estrellas_aparte.hay_capas(ruta_fits)},
        "cometa": ({"hermano": pareja["hermano"], "es_nucleo": pareja["es_nucleo"], "nucleo": pareja["nucleo"],
                    "desplazamiento": pareja["desplazamiento"], "hay_nucleo": pareja["nucleo"] is not None}
                   if pareja else None),
        "objeto": meta.get("objeto") or partes_nombre(nombre)[0].replace("_", " "),
        "fecha": meta.get("fecha", ""),
        "n_fotos": meta.get("n_fotos") or hdr.get("n_fotos", 0),
        "exposicion": meta.get("exposicion") or 0,
        "ra": meta.get("ra"), "dec": meta.get("dec"),
        "hay_fits": os.path.isfile(ruta_fits),
        "hay_original": os.path.isfile(ruta_original(base)),
        "editada": bool(meta.get("editada")),
        "ajustes": completos,
        "estilos": procesado.ESTILOS,
        # Rejilla del gradiente de serie, con las estrellas aparte y con ellas en la foto
        "rejilla_serie": {"aparte": procesado.REJILLA_SIN_ESTRELLAS, "juntas": procesado.REJILLA_CON_ESTRELLAS},
        "fits": hdr,
    }


# ── Ajustes ─────────────────────────────────────────────────────────────────
def ajustes_desde(datos):
    """
    Ajustes de procesado completos a partir de lo que manda la web (o de un JSON
    guardado): el estilo aporta los valores base y cada clave explícita manda.
    Devuelve también las claves propias del editor: estirado, zoom, giro, espejo, firma.
    """
    datos = datos or {}
    estilo = str(datos.get("estilo", "seestar")).lower()
    if estilo not in procesado.ESTILOS:
        estilo = "seestar"
    aj = dict(procesado.ESTILOS[estilo])
    aj["estilo"] = estilo
    for k in ("agresividad", "recuperacion", "escala", "escala_aplanado", "curva"):
        if k in datos and str(datos[k]).strip() != "":
            aj[k] = datos[k]
    for k in CLAVES_FLOAT:
        if k in datos and str(datos[k]).strip() != "":
            try:
                aj[k] = float(datos[k])
            except (TypeError, ValueError):
                pass
    for k in CLAVES_BOOL:
        if k in datos:
            v = datos[k]
            aj[k] = (str(v).lower() == "true") if not isinstance(v, bool) else v
    aj.setdefault("halo_saturadas", True)       # una foto o un preset de antes del control: se quita
    aj.setdefault("freno_saturacion", True)     # y con el freno de la saturación (procesado.SATURACION_RODILLA)
    # Avanzado: celdas por lado del modelo del gradiente (0 = la de serie, procesado.rejilla_gradiente)
    try:
        rejilla = int(float(datos.get("rejilla_gradiente", 0) or 0))
    except (TypeError, ValueError):
        rejilla = 0
    aj["rejilla_gradiente"] = min(rejilla, procesado.REJILLAS_GRADIENTE[1]) if rejilla >= procesado.REJILLAS_GRADIENTE[0] else 0
    # y el modelo: automático (el de serie), la rejilla o un polinomio de grado 4
    aj["modelo_gradiente"] = procesado.modelo_gradiente(datos)
    # y ver el fondo que se resta en vez de la foto: solo para la vista previa, no se guarda
    v = datos.get("ver_fondo_gradiente", False)
    aj["ver_fondo_gradiente"] = (str(v).lower() == "true") if not isinstance(v, bool) else v
    estirado = str(datos.get("estirado", "multiescala")).lower()
    aj["estirado"] = estirado if estirado in ESTIRADOS else "multiescala"
    try:
        zoom = int(float(datos.get("zoom", 0) or 0))
    except (TypeError, ValueError):
        zoom = 0
    aj["zoom"] = min(ZOOMS, key=lambda z: abs(z - zoom))
    try:
        aj["bordes"] = int(min(max(float(datos.get("bordes", 0) or 0), 0), 20))   # % recortado por cada lado
    except (TypeError, ValueError):
        aj["bordes"] = 0
    try:
        giro = float(datos.get("giro", 0) or 0)
        aj["giro"] = round((giro + 180.0) % 360.0 - 180.0, 1) if math.isfinite(giro) else 0.0   # horario, -180..180
    except (TypeError, ValueError):
        aj["giro"] = 0.0
    v = datos.get("espejo", False)
    aj["espejo"] = (str(v).lower() == "true") if not isinstance(v, bool) else v
    aj["centro"] = _centro_valido(datos.get("centro"))
    v = datos.get("firma", True)
    aj["firma"] = (str(v).lower() == "true") if not isinstance(v, bool) else v
    # Cometa: qué apilado se procesa (solo cuenta si la foto tiene hermana)
    composicion = str(datos.get("composicion", "") or "").lower()
    aj["composicion"] = composicion if composicion in COMPOSICIONES else ""
    try:
        aj["radio_cometa"] = int(min(max(float(datos.get("radio_cometa", RADIO_COMETA[2]) or RADIO_COMETA[2]), RADIO_COMETA[0]), RADIO_COMETA[1]))
    except (TypeError, ValueError):
        aj["radio_cometa"] = RADIO_COMETA[2]
    aj["curvas"] = procesado.normalizar_curvas(datos.get("curvas"))
    aj["curvas_estrellas"] = procesado.normalizar_curvas(datos.get("curvas_estrellas"))     # solo con las estrellas aparte
    aj["colores"] = procesado.normalizar_colores(datos.get("colores"))     # el cuentagotas: saturación de un color (lista, [] = ninguno)
    # Estrellas aparte: la casilla y el tamaño (0..100 %); una foto de antes no las trae
    aj["estrellas_aparte"] = bool(aj.get("estrellas_aparte", False))
    try:
        aj["tamano_estrellas"] = float(min(max(float(aj.get("tamano_estrellas", procesado.TAMANO_ESTRELLAS)), 0.0), 100.0))
    except (TypeError, ValueError):
        aj["tamano_estrellas"] = procesado.TAMANO_ESTRELLAS
    try:
        aj["halo_estrellas"] = float(min(max(float(aj.get("halo_estrellas", procesado.HALO_ESTRELLAS)), 0.0), 1.0))
    except (TypeError, ValueError):
        aj["halo_estrellas"] = procesado.HALO_ESTRELLAS
    return aj


def _centro_valido(valor):
    """
    Centro del encuadre tal como viene de la web o del JSON: [fx, fy], fracciones
    (0..1) del ancho y del alto de la imagen completa del FITS. None = el centro
    del campo (lo de siempre). Se guardan con 4 decimales (0,3 px en 3008 px).
    """
    if valor in (None, "", False):
        return None
    try:
        fx, fy = float(valor[0]), float(valor[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return [round(min(max(fx, 0.0), 1.0), 4), round(min(max(fy, 0.0), 1.0), 4)]


def _ajustes_para_json(aj):
    """Solo lo que tiene sentido guardar en el JSON hermano (sin los valores del estilo que no se tocan)."""
    guardar = {"estilo": aj["estilo"], "estirado": aj["estirado"], "zoom": aj["zoom"], "bordes": aj.get("bordes", 0),
               "giro": aj.get("giro", 0.0), "espejo": bool(aj.get("espejo")), "centro": aj.get("centro"),
               "firma": bool(aj["firma"]), "curva": str(aj.get("curva") or "gamma").lower()}
    if aj.get("composicion"):
        guardar["composicion"] = aj["composicion"]
        guardar["radio_cometa"] = aj.get("radio_cometa", RADIO_COMETA[2])
    for k in CLAVES_FLOAT:
        guardar[k] = aj.get(k)
    for k in CLAVES_BOOL:
        guardar[k] = bool(aj.get(k))
    if aj.get("curvas"):
        guardar["curvas"] = aj["curvas"]
    if aj.get("curvas_estrellas"):
        guardar["curvas_estrellas"] = aj["curvas_estrellas"]
    if aj.get("colores"):
        guardar["colores"] = aj["colores"]
    if aj.get("rejilla_gradiente"):
        guardar["rejilla_gradiente"] = int(aj["rejilla_gradiente"])
    # Siempre, también el automático: el de serie se puede cambiar en el config.ini y la foto
    # editada sigue con el que se eligió
    guardar["modelo_gradiente"] = procesado.modelo_gradiente(aj)
    return guardar


# ── Procesado ───────────────────────────────────────────────────────────────
def _limpieza_activa():
    """[Apilado] correccion_cosmetica: la misma clave que la corrección al apilar."""
    try:
        cfg = configparser.ConfigParser()
        cfg.read("config.ini", encoding="utf-8")
        return cfg.get("Apilado", "correccion_cosmetica", fallback="true").strip().lower() in ("1", "true", "si", "sí", "yes")
    except Exception:
        return True


def _limpiar_apilado(cubo, zona, ruta_fits):
    """
    (cubo limpio, defectos) con cosmetica.analizar_apilado y aplicar_apilado; el cubo
    tal cual y None con la corrección cosmética apagada o si algo falla (un apilado
    con defectos se puede editar; uno que no carga, no).
    """
    if not _limpieza_activa():
        return cubo, None
    try:
        defectos = cosmetica.analizar_apilado(cubo, zona or procesado.zona_automatica(cubo))
        limpio = cosmetica.aplicar_apilado(cubo, defectos)
    except Exception:
        log.exception("No se pudo limpiar el apilado %s", os.path.basename(ruta_fits))
        return cubo, None
    picos, bordes = defectos["picos"], defectos["bordes"]
    if picos or any(bordes):
        log.info("%s: %d picos de un solo canal tapados (R %d, G %d, B %d) y %d bordes de una sola foto",
                 os.path.basename(ruta_fits), len(picos), *[sum(1 for p in picos if p[2] == k) for k in range(3)],
                 sum(bordes))
    return limpio, defectos


def _defectos_de(ruta_fits):
    """Lo que cosmetica.analizar_apilado encontró en el FITS (se carga si no es el que está en memoria); None si nada."""
    try:
        cargar_cubo(ruta_fits)
    except ErrorEditor:
        return None
    with _lock_cubo:
        return _cache_cubo["defectos"] if _cache_cubo["ruta"] == ruta_fits else None


def cargar_cubo(ruta_fits):
    """
    Cubo lineal float32 (3, H, W) del FITS apilado con NSTACK, exposición por foto,
    zona cubierta y balance de color de sus estrellas (procesado.balance_estrellas,
    medido a campo completo). Se guarda el último en memoria (108 MB en 3008×3008):
    mover un deslizador no debe volver a leer el fichero del disco.
    El cubo sale ya sin los picos de un solo canal ni las tiras del borde que
    llevan los apilados antiguos (cosmetica.analizar_apilado); el FITS no se toca.
    """
    with _lock_cubo:
        try:
            mtime = os.path.getmtime(ruta_fits)
        except OSError:
            raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede reprocesar"))
        c = _cache_cubo
        if c["ruta"] != ruta_fits or c["mtime"] != mtime or c["cubo"] is None:
            with fits.open(ruta_fits) as hdul:
                datos = hdul[0].data
                if datos is None or datos.ndim != 3 or 3 not in (datos.shape[0], datos.shape[-1]):
                    raise ErrorEditor(_("El FITS no es un apilado RGB de ScopePower"))
                cubo = datos.astype(np.float32)
                if cubo.shape[0] != 3:
                    cubo = np.transpose(cubo, (2, 0, 1))
                h = hdul[0].header
                n, exposicion = firma.fotos_de_cabecera(h)        # en un mosaico, de todas las teselas
                zona = procesado.leer_zona(h)
                cubo = np.ascontiguousarray(cubo)
                cubo, defectos = _limpiar_apilado(cubo, zona, ruta_fits)
                c.update({"ruta": ruta_fits, "mtime": mtime, "cubo": cubo, "n": n or 1,
                          "exposicion": float(exposicion), "zona": zona, "defectos": defectos,
                          "balance": procesado.balance_estrellas(cubo, zona)})
        return c["cubo"], c["n"], c["exposicion"], c["zona"], c["balance"]


def cargar_cubo_compuesto(pareja, radio, progreso=None):
    """
    Cubo lineal con el cometa fijo y las estrellas fijas (cometa.componer) a partir
    de la pareja de apilados; n, exposición, zona y balance del apilado por las
    estrellas. El último se guarda en memoria (cambiar un deslizador del estirado
    no debe volver a componer: unos segundos en el mini PC).
    """
    if pareja["nucleo"] is None:
        raise ErrorEditor(_("El apilado del cometa no lleva la posición del núcleo; no se puede componer"))
    try:
        clave = (pareja["estrellas"], os.path.getmtime(pareja["estrellas"]),
                 pareja["cometa"], os.path.getmtime(pareja["cometa"]), int(radio))
    except OSError:
        raise ErrorEditor(_("Falta uno de los dos apilados de la pareja"))
    cubo_est, n, exposicion, zona_est, balance = cargar_cubo(pareja["estrellas"])
    with _lock_compuesto:
        if _cache_compuesto["clave"] != clave or _cache_compuesto["cubo"] is None:
            with fits.open(pareja["cometa"]) as hdul:
                datos = hdul[0].data
                if datos is None or datos.ndim != 3:
                    raise ErrorEditor(_("El FITS del cometa no es un apilado RGB de ScopePower"))
                cubo_com = np.ascontiguousarray(datos.astype(np.float32))
                if cubo_com.shape[0] != 3:
                    cubo_com = np.ascontiguousarray(np.transpose(cubo_com, (2, 0, 1)))
                zona_com = procesado.leer_zona(hdul[0].header)
            if cubo_com.shape != cubo_est.shape:
                raise ErrorEditor(_("Los dos apilados no tienen el mismo tamaño"))
            cubo = cometa.componer(cubo_est, cubo_com, pareja["nucleo"], pareja["desplazamiento"], radio, progreso=progreso)
            # Zona cubierta: la común a los dos apilados
            zona = zona_est
            if zona_est and zona_com:
                x0, y0 = max(zona_est[0], zona_com[0]), max(zona_est[1], zona_com[1])
                x1 = min(zona_est[0] + zona_est[2], zona_com[0] + zona_com[2])
                y1 = min(zona_est[1] + zona_est[3], zona_com[1] + zona_com[3])
                zona = (x0, y0, max(x1 - x0, 1), max(y1 - y0, 1))
            elif zona_com:
                zona = zona_com
            _cache_compuesto.update({"clave": clave, "cubo": cubo, "zona": zona})
        return _cache_compuesto["cubo"], n, exposicion, _cache_compuesto["zona"], balance


def cargar_capas(ruta_fits, sin_halos=False):
    """
    (objeto, estrellas) de estrellas_aparte.cargar_capas para el FITS, o None si
    aún no están separadas. La última pareja se queda en memoria (160 MB en
    3008×3008): cambiar un deslizador no debe releerla del disco.
    sin_halos: el objeto sin el halo que las estrellas saturadas dejan en la capa
    sin estrellas (procesado.quitar_halos_saturadas); también se guarda.
    Las capas salen del FITS tal como está en el disco, así que llevan sus mismos
    picos de un solo canal y bordes: se tapan aquí igual que en cargar_cubo.
    """
    with _lock_capas:
        if not estrellas_aparte.hay_capas(ruta_fits):
            return None
        mtime = os.path.getmtime(estrellas_aparte.rutas_capas(ruta_fits)[0])
        c = _cache_capas
        if c["ruta"] != ruta_fits or c["mtime"] != mtime or c["capas"] is None:
            capas = estrellas_aparte.cargar_capas(ruta_fits)
            defectos = _defectos_de(ruta_fits) if capas is not None else None
            if defectos:
                try:
                    capas = tuple(cosmetica.aplicar_apilado(capa, defectos) for capa in capas)
                except Exception:
                    log.exception("No se pudieron limpiar las capas de %s", os.path.basename(ruta_fits))
            c.update({"ruta": ruta_fits, "mtime": mtime, "capas": capas, "sin_halos": None})
        if not sin_halos or c["capas"] is None:
            return c["capas"]
        if c["sin_halos"] is None:
            try:
                c["sin_halos"], n = procesado.quitar_halos_saturadas(c["capas"][0], c["capas"][1])
                if n:
                    log.info("%s: halo de %d estrellas saturadas o brillantes restado de la capa sin estrellas", os.path.basename(ruta_fits), n)
            except Exception:
                log.exception("No se pudieron quitar los halos de las estrellas saturadas de %s", os.path.basename(ruta_fits))
                c["sin_halos"] = c["capas"][0]
        return c["sin_halos"], c["capas"][1]


def separar_estrellas(nombre):
    """Lanza la separación de estrellas de la foto en un hilo (estrellas_aparte.separar_en_hilo). Devuelve su estado."""
    __, __, ruta_fits, __ = rutas(nombre)
    if not os.path.isfile(ruta_fits):
        raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede reprocesar"))
    if estrellas_aparte.hay_capas(ruta_fits):
        return dict(estrellas_aparte.estado(), listas=True)
    try:
        return dict(estrellas_aparte.separar_en_hilo(ruta_fits, nombre), listas=False)
    except estrellas_aparte.ErrorSeparacion as e:
        raise ErrorEditor(str(e))


def estado_separacion(nombre=None):
    """Estado de la separación en curso y, con `nombre`, si esa foto ya tiene sus capas."""
    d = estrellas_aparte.estado()
    if nombre:
        try:
            __, __, ruta_fits, __ = rutas(nombre)
            d["listas"] = estrellas_aparte.hay_capas(ruta_fits)
        except ErrorEditor:
            d["listas"] = False
    return d


def _meta_firma(ruta_jpg, ruta_fits, objeto, n, exposicion):
    meta = firma.meta_de_archivo(ruta_jpg)
    # Autor y lugar: los del config actual, pero sin borrar los que la foto ya
    # tenía si el config no los trae (p. ej. editando en otro PC)
    for k, v in firma.datos_observatorio().items():
        if k == "activa":
            continue
        if v not in ("", 0, 0.0) or k not in meta:
            meta[k] = v
    if objeto != meta.get("objeto") or not meta.get("tipo"):
        # Objeto cambiado a mano (o foto antigua sin tipo): el tipo de la galería se
        # vuelve a deducir del nombre nuevo; si no se reconoce, se conserva el que había
        import catalogo_offline
        meta["tipo"] = catalogo_offline.categoria_objeto("", objeto) or meta.get("tipo", "")
    meta["objeto"] = objeto
    meta["n_fotos"] = n or meta.get("n_fotos", 0)
    meta["exposicion"] = exposicion or meta.get("exposicion", 0)
    if not meta.get("fecha"):
        try:
            meta["fecha"] = datetime.fromtimestamp(os.path.getmtime(ruta_fits))
        except OSError:
            pass
    return meta


def procesar_foto(nombre, opciones, completa=False, progreso=None, solo_base=False, flotante=False):
    """
    Reprocesa el FITS de la foto con `opciones` (ver ajustes_desde) y devuelve
    (imagen BGR uint8, meta de la firma). completa=False: media resolución (o
    completa si el zoom es del 50 % o más, como en el apilado); True: todo.
    solo_base: se para en la base de color (procesado.color_base) y devuelve
    (base RGB float32 [0, 1], estrellas, pequenas, meta, capa), sin firmar: es lo
    que la vista previa manda al navegador para que haga él los ajustes rápidos.
    `capa` es la capa de estrellas estirada (float32 [0, 1]) con las estrellas
    aparte, y None si no; con ella, `pequenas` es el peso del realce del objeto
    (el mapa de dónde hay objeto de procesado.procesar_capas). Con estrellas aparte pedidas y la foto sin separar
    todavía, ErrorEditor (la web lanza antes la separación).
    flotante: devuelve (imagen RGB float32 [0, 1] sin cuantizar, meta), sin firma,
    para el TIFF de 16 bits (la firma se pinta en 8 bits y estorbaría al retocar).
    """
    base, ruta_jpg, ruta_fits, __ = rutas(nombre)
    if not os.path.isfile(ruta_fits):
        raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede reprocesar"))
    aj = ajustes_desde(opciones)
    if not solo_base:
        aj["ver_fondo_gradiente"] = False       # solo se mira en la vista previa: la foto que se guarda es la foto
    objeto = _objeto_pedido(nombre, opciones)
    # Cometa: la pareja de apilados permite procesar el otro o la composición de los dos
    pareja = pareja_cometa(nombre)
    if pareja is None:
        aj["composicion"] = ""
    elif not aj["composicion"]:
        aj["composicion"] = "cometa" if pareja["es_nucleo"] else "estrellas"
    if aj["composicion"] == "compuesta":
        cubo, n, exposicion, zona, balance = cargar_cubo_compuesto(pareja, aj["radio_cometa"], progreso=progreso)
    elif aj["composicion"] == "cometa":
        cubo, n, exposicion, zona, balance = cargar_cubo(pareja["cometa"])
    elif aj["composicion"] == "estrellas":
        cubo, n, exposicion, zona, balance = cargar_cubo(pareja["estrellas"])
    else:
        cubo, n, exposicion, zona, balance = cargar_cubo(ruta_fits)
    fraccion = (100 - aj["zoom"]) / 100.0
    encuadre = dict(margen=aj.get("bordes", 0) / 100.0, espejo=bool(aj.get("espejo")), centro=aj.get("centro"))
    escala = 1.0 if completa or fraccion <= 0.5 else 0.5
    meta = _meta_firma(ruta_jpg, ruta_fits, objeto, n, exposicion)
    # Estrellas aparte: solo sobre el apilado de la propia foto (no sobre la
    # composición del cometa ni el apilado hermano, que no tienen capas)
    capas = None
    apilado_propio = "" if pareja is None else ("cometa" if pareja["es_nucleo"] else "estrellas")
    if aj["estrellas_aparte"] and aj["composicion"] == apilado_propio:
        capas = cargar_capas(ruta_fits, sin_halos=bool(aj.get("halo_saturadas", True)))
        if capas is None:
            raise ErrorEditor(_("Las estrellas de esta foto aún no están separadas"))
    else:
        aj["estrellas_aparte"] = False
    if capas is not None:
        # La misma zona útil para las dos capas: sin ella en la cabecera (apilados de
        # antes de oct-2026) girar_campo la busca en cada imagen, y en la capa de
        # estrellas, negra casi entera, salía otra (M 27: 682 frente a 752 px)
        zona_capas = zona or procesado.zona_automatica(cubo)
        objeto_cubo, __ = procesado.girar_campo(capas[0], fraccion, aj.get("giro", 0.0), zona_capas, **encuadre)
        capa_U, __ = procesado.girar_campo(capas[1], fraccion, aj.get("giro", 0.0), zona_capas, **encuadre)
        if solo_base:
            base, capa, mascara, peso = procesado.procesar_capas(objeto_cubo, capa_U, n, aj, escala=escala, progreso=progreso,
                                                                 balance=balance, solo_base=True)
            meta["ajustes"] = _ajustes_para_json(aj)
            # Con capas las máscaras de estrellas no hacen falta (cada capa lleva lo suyo): en su
            # sitio va el peso del realce del objeto, que el navegador necesita para hacerlo él
            return base, mascara, peso, meta, capa
        rgb8 = procesado.procesar_capas(objeto_cubo, capa_U, n, aj, escala=escala, progreso=progreso, balance=balance,
                                        flotante=flotante)
    else:
        recorte, __ = procesado.girar_campo(cubo, fraccion, aj.get("giro", 0.0), zona, **encuadre)
        if solo_base:
            base, estrellas, pequenas = procesado.procesar(recorte, n, aj, escala=escala, progreso=progreso,
                                                           balance=balance, solo_base=True)
            meta["ajustes"] = _ajustes_para_json(aj)
            return base, estrellas, pequenas, meta, None
        rgb8 = procesado.procesar(recorte, n, aj, escala=escala, progreso=progreso, balance=balance, flotante=flotante)
    if flotante:
        meta["ajustes"] = _ajustes_para_json(aj)
        return rgb8, meta
    imagen = cv2.cvtColor(rgb8, cv2.COLOR_RGB2BGR)
    if aj["firma"]:
        imagen = firma.firmar(imagen, meta)
    meta["firmada"] = bool(aj["firma"])
    meta["ajustes"] = _ajustes_para_json(aj)
    meta["editada"] = True
    if aj["composicion"]:
        meta["composicion"] = aj["composicion"]
        meta["cometa_nucleo"] = aj["composicion"] == "cometa"
    return imagen, meta


def lado_vista(opciones):
    """
    Lado mayor de la vista previa que pide la web en `opciones` ("lado_vista"): ANCHO_PREVIEW
    (la tablet, ligero para el wifi del campo) o ANCHO_PREVIEW_GRANDE (pantalla grande).
    """
    try:
        pedido = int((opciones or {}).get("lado_vista") or 0)
    except (TypeError, ValueError):
        pedido = 0
    return ANCHO_PREVIEW_GRANDE if pedido > ANCHO_PREVIEW else ANCHO_PREVIEW


def _reducir(imagen, lado):
    """La imagen (H, W[, C]) con el lado mayor a `lado` px como mucho (INTER_AREA)."""
    h, w = imagen.shape[:2]
    if max(h, w) <= lado:
        return imagen
    f = lado / float(max(h, w))
    return cv2.resize(imagen, (max(8, int(w * f)), max(8, int(h * f))), interpolation=cv2.INTER_AREA)


def capa_firma(ancho, alto, meta):
    """
    La firma como capa BGRA con transparencia del tamaño de la vista previa,
    para que el navegador la pinte ENCIMA de la imagen ya retocada (si fuera
    parte de la base, las curvas y la saturación teñirían el logo y los textos).
    firma.firmar solo sabe pintar sobre una foto: se firma un negro y un blanco
    y de la diferencia salen la transparencia y el color de cada píxel
    (composición "sobre": negro = a·c, blanco = a·c + (1 - a)·255).
    """
    negro = firma.firmar(np.zeros((alto, ancho, 3), dtype=np.uint8), meta).astype(np.int16)
    blanco = firma.firmar(np.full((alto, ancho, 3), 255, dtype=np.uint8), meta).astype(np.int16)
    alfa = np.clip(255 - (blanco - negro).mean(axis=2), 0, 255)
    with np.errstate(divide="ignore", invalid="ignore"):
        color = np.where(alfa[..., None] > 0, negro * 255.0 / np.maximum(alfa[..., None], 1), 0)
    capa = np.dstack([np.clip(color, 0, 255), alfa]).astype(np.uint8)
    return capa


def empaquetar_catalogo(cat):
    """
    Catálogo de estrellas (procesado.catalogo_estrellas) en 10 bytes por estrella
    para el navegador (static/js/retoque.js lo desempaqueta igual): x·16, y·16 y
    sigma·100 en uint16 little-endian (sigma hasta 655 px), r, g, b ·255 en uint8
    y la sobreexposición como log2(A)·32 en uint8 (A hasta 250). 20 000
    estrellas de un campo denso a 1200 px son 200 KB.
    """
    cat = np.asarray(cat, dtype=np.float32).reshape(-1, 7)
    paquete = np.zeros((len(cat), 10), np.uint8)
    u16 = np.column_stack([np.clip(np.round(cat[:, :2] * 16.0), 0, 65535),
                           np.clip(np.round(cat[:, 2] * 100.0), 0, 65535)]).astype("<u2")
    paquete[:, 0:6] = u16.view(np.uint8).reshape(-1, 6)
    paquete[:, 6:9] = np.clip(np.round(cat[:, 3:6] * 255.0), 0, 255).astype(np.uint8)
    paquete[:, 9] = np.clip(np.round(np.log2(np.maximum(cat[:, 6], 1.0)) * 32.0), 0, 255).astype(np.uint8)
    return paquete.tobytes()


def desempaquetar_catalogo(datos):
    """Lo contrario de empaquetar_catalogo: array float32 (N, 7) con x, y, sigma, r, g, b, A."""
    paquete = np.frombuffer(datos, np.uint8).reshape(-1, 10)
    u16 = paquete[:, 0:6].copy().view("<u2").reshape(-1, 3).astype(np.float32)
    rgb = paquete[:, 6:9].astype(np.float32) / 255.0
    A = np.power(2.0, paquete[:, 9:10].astype(np.float32) / 32.0)
    return np.hstack([u16[:, :2] / 16.0, u16[:, 2:3] / 100.0, rgb, A]).astype(np.float32)


# ── La última vista previa de cada foto, guardada ───────────────────────────
# Abrir el editor pedía siempre una vista previa nueva (17 s o más en el mini PC) aunque la
# foto ya se hubiera editado con esos mismos ajustes. La base de la vista previa se guarda en
# static/fotos/vistas/ y se sirve tal cual mientras no cambie nada de lo que la produce: el
# FITS, las capas de estrellas, los ajustes que procesa el servidor o el código. De cada foto
# se guardan dos: la última que se pidió (.vista) y la de los ajustes con que se guardó en la
# galería (.guardada.vista), para que probar algo y salir sin guardar no cueste un procesado
# la próxima vez. La firma no se guarda: se pinta cada vez con los datos de ese momento.
def _sello_codigo():
    """Huella de los .py de la app (nombre, tamaño y fecha): al actualizarla, las vistas guardadas caducan."""
    carpeta = os.path.dirname(os.path.abspath(__file__))
    sellos = []
    try:
        for n in sorted(os.listdir(carpeta)):
            if n.endswith(".py"):
                e = os.stat(os.path.join(carpeta, n))
                sellos.append((n, e.st_size, e.st_mtime_ns))
    except OSError:
        pass
    return hashlib.sha256(repr(sellos).encode("utf-8")).hexdigest()[:16]


# Al arrancar: el código que procesa es el que se cargó entonces, no el que haya después en el disco
_SELLO_CODIGO = _sello_codigo()


def _sello_fichero(ruta):
    try:
        e = os.stat(ruta)
        return [e.st_size, e.st_mtime_ns]
    except OSError:
        return None


def _ruta_vista(base, guardada=False):
    """Fichero de la vista previa de la foto de base `base` (sin extensión): la última o la de la foto guardada."""
    return os.path.join(CARPETA_FOTOS, "vistas", os.path.basename(base) + (".guardada.vista" if guardada else ".vista"))


def _clave_vista(nombre, aj, lado=ANCHO_PREVIEW):
    """Huella de todo lo que decide la base de la vista previa de la foto con los ajustes `aj` a `lado` px."""
    __, __, ruta_fits, __ = rutas(nombre)
    ficheros = [_sello_fichero(ruta_fits)]
    pareja = pareja_cometa(nombre)
    if pareja:
        ficheros += [_sello_fichero(pareja["estrellas"]), _sello_fichero(pareja["cometa"]), pareja["es_nucleo"]]
    if aj.get("estrellas_aparte"):
        ficheros += [_sello_fichero(r) for r in estrellas_aparte.rutas_capas(ruta_fits)]
    procesa = {k: v for k, v in aj.items() if k not in CLAVES_NAVEGADOR}
    # Igual que al guardarla en el JSON: sin curva del estirado es la gamma (así la clave de unos
    # ajustes y la de esos mismos ajustes leídos del JSON de la foto coinciden)
    procesa["curva"] = str(procesa.get("curva") or "gamma").lower()
    texto = json.dumps([_SELLO_CODIGO, lado, CALIDAD_PREVIEW, ficheros, procesa], sort_keys=True, default=str)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


_PARTES_VISTA = ("base", "mascaras", "estrellas", "catalogo", "realce")


def _clave_de_fichero(ruta):
    """La clave con que se guardó una vista previa, o None si no hay fichero o no se entiende."""
    try:
        with open(ruta, "rb") as f:
            return json.loads(f.readline().decode("utf-8")).get("clave")
    except (OSError, ValueError, AttributeError):
        return None


def _leer_vista_guardada(nombre, clave):
    """El paquete guardado de la foto si alguno es de esta `clave` (sin la firma, con n_fotos y exposicion), o None."""
    base = rutas(nombre)[0]
    for guardada in (False, True):
        paquete = _leer_vista(_ruta_vista(base, guardada), clave)
        if paquete is not None:
            return paquete
    return None


def _leer_vista(ruta, clave):
    try:
        with open(ruta, "rb") as f:
            cab = json.loads(f.readline().decode("utf-8"))
            if cab.get("clave") != clave:
                return None
            paquete = {k: f.read(int(cab[k])) for k in _PARTES_VISTA}
        if any(len(paquete[k]) != int(cab[k]) for k in _PARTES_VISTA):
            return None
        paquete.update(fondo=cab["fondo"], ancho=int(cab["ancho"]), alto=int(cab["alto"]),
                       n_fotos=cab["n_fotos"], exposicion=cab["exposicion"], gradiente=cab.get("gradiente"))
        return paquete
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _guardar_vista(nombre, clave, paquete, meta):
    """Deja en disco el paquete de la vista previa (sin la firma) y quita las más antiguas si sobran."""
    ruta = _ruta_vista(rutas(nombre)[0])
    try:
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        cab = {"clave": clave, "fondo": paquete["fondo"], "ancho": paquete["ancho"], "alto": paquete["alto"],
               "n_fotos": meta.get("n_fotos", 0), "exposicion": meta.get("exposicion", 0), "gradiente": paquete.get("gradiente")}
        cab.update({k: len(paquete[k]) for k in _PARTES_VISTA})
        with open(ruta + ".tmp", "wb") as f:
            f.write(json.dumps(cab).encode("utf-8") + b"\n")
            for k in _PARTES_VISTA:
                f.write(paquete[k])
        os.replace(ruta + ".tmp", ruta)
        carpeta = os.path.dirname(ruta)
        vistas = [os.path.join(carpeta, n) for n in os.listdir(carpeta) if n.endswith(".vista")]
        if len(vistas) > VISTAS_GUARDADAS:
            vistas.sort(key=os.path.getmtime)
            for vieja in vistas[:len(vistas) - VISTAS_GUARDADAS]:
                os.remove(vieja)
    except OSError as e:
        log.warning("No se pudo guardar la vista previa de %s: %s", nombre, e)


def _clave_de_la_guardada(nombre, lado=ANCHO_PREVIEW):
    """
    La clave de la vista previa a `lado` px de la foto tal como está guardada en la galería
    (los ajustes de su JSON), o None si nunca se ha editado.
    """
    ajustes = firma.meta_de_archivo(rutas(nombre)[1]).get("ajustes")
    return _clave_vista(nombre, ajustes_desde(ajustes), lado) if ajustes else None


def _fijar_vista_guardada(nombre, clave):
    """
    Si la última vista previa es la de `clave` (la de los ajustes con que la foto está
    guardada en la galería), se aparta como la de la foto guardada; si no (se guardó antes
    de que llegara), la apartada de antes ya no vale y se quita.
    """
    base = rutas(nombre)[0]
    ultima, fija = _ruta_vista(base), _ruta_vista(base, guardada=True)
    try:
        if clave and _clave_de_fichero(ultima) == clave:
            shutil.copyfile(ultima, fija + ".tmp")
            os.replace(fija + ".tmp", fija)
        elif os.path.isfile(fija):
            os.remove(fija)
    except OSError as e:
        log.warning("No se pudo apartar la vista previa de %s: %s", nombre, e)


def _objeto_pedido(nombre, opciones):
    """El nombre del objeto que manda la web o, si viene vacío, el del nombre del fichero."""
    return " ".join(str((opciones or {}).get("objeto", "")).split())[:60] or partes_nombre(nombre)[0].replace("_", " ")


def vista_previa(nombre, opciones):
    """
    Paquete de la vista previa para el navegador: dict con "base" (JPEG, bytes),
    "mascaras" (PNG gris con las dos máscaras lado a lado, estrellas | pequeñas,
    a la mitad del tamaño de la base, bytes), "firma"
    (PNG BGRA con transparencia, bytes) y "fondo" ([r, g, b] del cielo, 0..1),
    todo con el lado mayor a lado_vista(opciones). Con las estrellas aparte, además
    "estrellas" (JPEG de la capa de estrellas sobre negro, del tamaño de la base)
    y "catalogo" (procesado.catalogo_estrellas de esa capa, para que el navegador
    pinte las estrellas reducidas, empaquetar_catalogo) y "realce" (PNG gris con el
    peso del realce del objeto, procesado.peso_objeto, a la mitad del tamaño de la
    base); b"" los tres si no. Solo una a la vez. "guardada" dice si el paquete es
    el de la última vez, leído del disco sin procesar (ver _clave_vista).
    """
    if not _lock_preview.acquire(blocking=False):
        raise ErrorEditor(_("Hay otra vista previa en marcha; espera a que termine"))
    try:
        lado = lado_vista(opciones)
        clave = _clave_vista(nombre, ajustes_desde(opciones), lado)
        paquete = _leer_vista_guardada(nombre, clave)
        if paquete is not None:
            __, ruta_jpg, ruta_fits, __ = rutas(nombre)
            meta = _meta_firma(ruta_jpg, ruta_fits, _objeto_pedido(nombre, opciones),
                               paquete.pop("n_fotos"), paquete.pop("exposicion"))
            ok, png_f = cv2.imencode(".png", capa_firma(paquete["ancho"], paquete["alto"], meta), [cv2.IMWRITE_PNG_COMPRESSION, 6])
            if ok:
                paquete.update(firma=png_f.tobytes(), guardada=True)
                return paquete
        base, estrellas, pequenas, meta, capa = procesar_foto(nombre, opciones, completa=False, solo_base=True)
        gradiente = procesado.modelo_gradiente_usado()       # el que eligió el automático, para el editor
        # Con las estrellas aparte, `pequenas` es el peso del realce: el cielo es donde no hay objeto
        fondo = procesado.fondo_cielo(base, pequenas if capa is not None else None)
        base = _reducir(base, lado)
        alto, ancho = base.shape[:2]
        jpg_capa = catalogo = png_realce = b""
        if capa is not None:
            # El peso del realce: suave, así que basta la mitad del lado; en 8 bits, no en 16
            # niveles como las máscaras (multiplica la ganancia y se verían los escalones)
            peso8 = np.clip(_reducir(pequenas, lado // 2) * 255.0 + 0.5, 0, 255).astype(np.uint8)
            ok, png_realce = cv2.imencode(".png", peso8, [cv2.IMWRITE_PNG_COMPRESSION, 6])
            png_realce = png_realce.tobytes() if ok else b""
            pequenas = estrellas
            capa = _reducir(capa, lado)
            capa8 = np.clip(capa * 255.0 + 0.5, 0, 255).astype(np.uint8)
            ok, jpg_capa = cv2.imencode(".jpg", cv2.cvtColor(capa8, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_PREVIEW])
            jpg_capa = jpg_capa.tobytes() if ok else b""
            catalogo = empaquetar_catalogo(procesado.catalogo_estrellas(capa))
        # Máscaras: las dos lado a lado en un solo gris (estrellas | pequeñas), a la
        # mitad del lado de la base y en 16 niveles: son pesos de mezcla suaves y
        # así pesan ~100 KB en vez de 650 KB (el wifi del campo da 0,5-2 Mbit/s)
        mascaras = _reducir(np.hstack([estrellas, pequenas]), lado)
        mascaras = (np.clip(mascaras * 15.0 + 0.5, 0, 15).astype(np.uint8)) * 17
        base8 = np.clip(base * 255.0 + 0.5, 0, 255).astype(np.uint8)
        ok1, jpg = cv2.imencode(".jpg", cv2.cvtColor(base8, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_PREVIEW])
        ok2, png_m = cv2.imencode(".png", mascaras, [cv2.IMWRITE_PNG_COMPRESSION, 6])
        ok3, png_f = cv2.imencode(".png", capa_firma(ancho, alto, meta), [cv2.IMWRITE_PNG_COMPRESSION, 6])
        if not (ok1 and ok2 and ok3):
            raise ErrorEditor(_("No se pudo codificar la vista previa"))
        paquete = {"base": jpg.tobytes(), "mascaras": png_m.tobytes(), "firma": png_f.tobytes(), "estrellas": jpg_capa,
                   "catalogo": catalogo, "realce": png_realce, "fondo": [round(float(v), 5) for v in fondo],
                   "ancho": int(ancho), "alto": int(alto), "guardada": False, "gradiente": gradiente}
        _guardar_vista(nombre, clave, paquete, meta)
        # Si es la de los ajustes con que la foto está guardada (la que se pide al abrirla),
        # se aparta también: tras actualizar la app, la primera apertura la rehace una vez
        if clave == _clave_de_la_guardada(nombre, lado):
            _fijar_vista_guardada(nombre, clave)
        return paquete
    finally:
        _lock_preview.release()


def giro_norte(nombre):
    """
    (giro, espejo) que dejan la foto como en los atlas, con el norte arriba y el
    este a la izquierda (anotaciones.norte_arriba). Si el apilador ya los dejó en
    la cabecera del FITS (NORTEGIR, NORTEESP) salen de ahí; si no, se resuelve el
    FITS con ASTAP (en una carpeta temporal, para no dejar el FITS monocromo en la
    galería). El resultado se recuerda mientras el FITS no cambie.
    """
    import anotaciones
    __, __, ruta_fits, __ = rutas(nombre)
    try:
        clave = (ruta_fits, os.path.getmtime(ruta_fits))
    except OSError:
        raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede resolver"))
    if not _lock_norte.acquire(blocking=False):
        raise ErrorEditor(_("Ya se está resolviendo la foto; espera a que termine"))
    try:
        if clave in _cache_norte:
            return _cache_norte[clave]
        h = fits.getheader(ruta_fits)
        norte = procesado.leer_norte(h)
        if norte is None:
            with tempfile.TemporaryDirectory(prefix="scopepower_norte_") as carpeta:
                res = anotaciones.resolver_wcs(ruta_fits, ruta_mono=os.path.join(carpeta, "foto_mono.fits"))
            if res is None:
                raise ErrorEditor(_("ASTAP no ha podido resolver la foto (¿pocas estrellas?)"))
            norte = anotaciones.norte_arriba(res[0], int(h["NAXIS1"]), int(h["NAXIS2"]))
            if norte is None:
                raise ErrorEditor(_("No se pudo calcular la dirección del norte"))
        norte = (round(float(norte[0]), 1), bool(norte[1]))
        _cache_norte[clave] = norte
        log.info("Norte arriba en %s: giro de %.1f°%s", nombre, norte[0], " con espejo" if norte[1] else "")
        return norte
    finally:
        _lock_norte.release()


# ── Centro del encuadre ─────────────────────────────────────────────────────
def _matriz_encuadre(nombre, opciones):
    """
    (M, ancho, alto, W, H): la afín 2×3 del píxel del FITS completo (W × H) al
    recorte de ancho × alto que sale con los ajustes `opciones` (los de la
    vista previa que se está viendo), con la misma zona útil que usa procesar_foto.
    """
    __, __, ruta_fits, __ = rutas(nombre)
    aj = ajustes_desde(opciones)
    cubo, __, __, zona, __ = cargar_cubo(ruta_fits)
    H, W = cubo.shape[1], cubo.shape[2]
    if not zona:
        zona = procesado.zona_automatica(cubo)
    M, ancho, alto = procesado.matriz_campo(W, H, (100 - aj["zoom"]) / 100.0, aj.get("giro", 0.0), zona,
                                            aj.get("bordes", 0) / 100.0, bool(aj.get("espejo")), centro=aj.get("centro"))
    return M, ancho, alto, W, H


def centro_desde_toque(nombre, opciones, u, v):
    """
    Centro del encuadre [fx, fy] que deja en el centro el punto tocado en la vista
    previa hecha con `opciones`: (u, v) son fracciones (0..1) del ancho y del alto
    de la imagen que se ve (el recorte procesado, a la escala que sea). Se deshace
    la geometría del encuadre para saber qué píxel del FITS se tocó.
    """
    try:
        u, v = float(u), float(v)
    except (TypeError, ValueError):
        raise ErrorEditor(_("Toque no válido"))
    if not (math.isfinite(u) and math.isfinite(v)):
        raise ErrorEditor(_("Toque no válido"))
    M, ancho, alto, W, H = _matriz_encuadre(nombre, opciones)
    px, py = min(max(u, 0.0), 1.0) * ancho - 0.5, min(max(v, 0.0), 1.0) * alto - 0.5
    A, b = M[:, :2], M[:, 2]
    try:
        x, y = np.linalg.solve(A, np.array([px, py]) - b)
    except np.linalg.LinAlgError:
        raise ErrorEditor(_("No se pudo deshacer el encuadre"))
    return _centro_valido([(x + 0.5) / W, (y + 0.5) / H])


def _ra_dec_grados(ra, dec):
    """OBJCTRA/OBJCTDEC ('17 17 07.4', '+43 08 09') o números (horas, grados) -> (ra_deg, dec_deg) o None."""
    try:
        if isinstance(ra, (int, float)) and isinstance(dec, (int, float)):
            return float(ra) * 15.0, float(dec)
        nr = re.findall(r"\d+(?:\.\d+)?", str(ra or ""))
        nd = re.findall(r"\d+(?:\.\d+)?", str(dec or ""))
        if not nr or not nd:
            return None
        nr, nd = [float(x) for x in nr[:3]] + [0.0] * (3 - len(nr[:3])), [float(x) for x in nd[:3]] + [0.0] * (3 - len(nd[:3]))
        ra_deg = (nr[0] + nr[1] / 60.0 + nr[2] / 3600.0) * 15.0
        dec_deg = nd[0] + nd[1] / 60.0 + nd[2] / 3600.0
        if str(dec).strip().startswith("-"):
            dec_deg = -dec_deg
        if not (0.0 <= ra_deg < 360.0 and -90.0 <= dec_deg <= 90.0):
            return None
        return ra_deg, dec_deg
    except (TypeError, ValueError):
        return None


def centro_objeto(nombre):
    """
    Centro del encuadre [fx, fy] que deja el objeto de la foto en el centro, con el
    plate solving de la foto (el mismo que usan las anotaciones de la galería; se
    guarda, así que solo la primera vez tarda). Dónde está el objeto:
      1. por su nombre en el catálogo local (coordenadas J2000 exactas);
      2. si no está, las coordenadas de la cabecera (OBJCTRA/OBJCTDEC) son las de
         la montura al hacer la foto, en JNow y con el error de apuntado (a unos
         20' del objeto): se toma el objeto de catálogo del campo más cercano a
         ellas y, si no hay ninguno, esas mismas coordenadas.
    Devuelve (centro, mensaje). ErrorEditor si no hay con qué, no resuelve o cae
    fuera de la foto.
    """
    import galeria_anotada
    import anotaciones
    import catalogo_offline
    __, ruta_jpg, ruta_fits, __ = rutas(nombre)
    meta = firma.meta_de_archivo(ruta_jpg)
    objeto = " ".join(str(meta.get("objeto") or partes_nombre(nombre)[0].replace("_", " ")).split())
    solucion, __ = galeria_anotada.solucion_de(ruta_fits)
    wcs = galeria_anotada._wcs(solucion)
    W, H = int(solucion["ancho"]), int(solucion["alto"])

    def pixel(ra_deg, dec_deg):
        try:
            x, y = (float(v) for v in wcs.all_world2pix([[float(ra_deg), float(dec_deg)]], 0)[0])
        except Exception:
            return None
        return (x, y) if math.isfinite(x) and math.isfinite(y) and 0 <= x < W and 0 <= y < H else None

    def resultado(p, texto):
        log.info("Centro del encuadre de %s: %s, píxel (%.0f, %.0f) de %dx%d", nombre, texto, p[0], p[1], W, H)
        return _centro_valido([(p[0] + 0.5) / W, (p[1] + 0.5) / H]), texto

    # 1. El objeto por su nombre
    ficha = catalogo_offline.buscar(objeto)
    if ficha:
        p = pixel(float(ficha["ra"]) * 15.0, float(ficha["dec"]))
        if p:
            return resultado(p, _("{objeto} centrado", objeto=ficha.get('name') or objeto))
    k = catalogo_offline.clave(objeto)
    candidatos = anotaciones.objetos_catalogo_en_campo(wcs, W, H, margen=0.0)
    for o in candidatos:
        if k and len(k) >= 2 and k in catalogo_offline.clave(o["nombre"]):
            p = pixel(o["ra"], o["dec"])
            if p:
                return resultado(p, _("{objeto} centrado", objeto=o['nombre']))
    # 2. Lo más cercano a las coordenadas de la montura
    coords = _ra_dec_grados(meta.get("ra"), meta.get("dec"))
    if coords is None:
        raise ErrorEditor(_("«{objeto}» no está en el catálogo y la foto no tiene coordenadas; toca la foto para elegir el centro", objeto=objeto))
    if not candidatos:
        candidatos = anotaciones.objetos_ngc_en_campo(wcs, W, H)
    cerca = [(float(anotaciones._separacion_deg(coords[0], coords[1], o["ra"], o["dec"])), o) for o in candidatos]
    cerca = [c for c in cerca if c[0] <= 0.75]
    if cerca:
        __, o = min(cerca, key=lambda c: c[0])
        p = pixel(o["ra"], o["dec"])
        if p:
            return resultado(p, _("{objeto} centrado (lo más cercano a donde apuntaba la montura)", objeto=o['nombre']))
    p = pixel(*coords)
    if p is None:
        raise ErrorEditor(_("Las coordenadas de la foto caen fuera del campo; toca la foto para elegir el centro"))
    return resultado(p, _("centrado donde apuntaba la montura (puede desviarse unos minutos del objeto)"))


# ── Guardar / restaurar ─────────────────────────────────────────────────────
def _apartar_original(base, ruta_jpg, ruta_json):
    """Copia JPG y JSON a originales/ la primera vez (si ya hay copia, se conserva la primera)."""
    destino = ruta_original(base)
    if os.path.isfile(destino):
        return
    os.makedirs(CARPETA_ORIGINALES, exist_ok=True)
    shutil.copy2(ruta_jpg, destino)
    if os.path.isfile(ruta_json):
        shutil.copy2(ruta_json, os.path.splitext(destino)[0] + ".json")


def _renombrar(base, objeto_nuevo):
    """
    Si el nombre del objeto cambia, renombra JPG, FITS, JSON (y el original
    apartado) a Objeto_AAAAMMDD_HHMMSS conservando la fecha. Devuelve el nombre
    nuevo del JPG (o el mismo si no cambia). La pareja del cometa (la foto y su
    '_nucleo') se renombra junta, para que no se pierda la pareja; el rótulo
    "· núcleo" del apilado por el núcleo no cuenta como parte del nombre.
    """
    nombre_actual = os.path.basename(base)
    sufijo = SUFIJO_NUCLEO if nombre_actual.endswith(SUFIJO_NUCLEO) else ""
    base_comun = base[:-len(sufijo)] if sufijo else base
    parte_objeto, fecha = partes_nombre(nombre_actual)
    if sufijo:
        objeto_nuevo = re.sub(r"\s*[·\-–]?\s*n[uú]cleo\s*$", "", str(objeto_nuevo or ""), flags=re.I)
    nuevo_objeto = nombre_archivo_objeto(objeto_nuevo)
    if nuevo_objeto == parte_objeto:
        return nombre_actual + ".jpg"
    if not fecha:
        fecha = datetime.fromtimestamp(os.path.getmtime(base + ".jpg")).strftime("%Y%m%d_%H%M%S")
    nueva_comun = os.path.join(CARPETA_FOTOS, f"{nuevo_objeto}_{fecha}")
    # La foto y, si existe, su pareja del cometa
    def existe(b):
        return any(os.path.isfile(b + ext) for ext in (".jpg", ".fits", ".json"))
    parejas = [(base, nueva_comun + sufijo)]
    otra = base_comun if sufijo else base + SUFIJO_NUCLEO
    if existe(otra):
        parejas.append((otra, nueva_comun if sufijo else nueva_comun + SUFIJO_NUCLEO))
    for __, nueva in parejas:
        if any(os.path.exists(nueva + ext) for ext in (".jpg", ".fits", ".json")):
            raise ErrorEditor(_("Ya existe una foto llamada {nombre}", nombre=os.path.basename(nueva)))
    for vieja, nueva in parejas:
        for ext in (".jpg", ".fits", ".json"):
            if os.path.isfile(vieja + ext):
                os.replace(vieja + ext, nueva + ext)
        estrellas_aparte.renombrar_capas(vieja, nueva)
        for guardada in (False, True):
            if os.path.isfile(_ruta_vista(vieja, guardada)):
                os.replace(_ruta_vista(vieja, guardada), _ruta_vista(nueva, guardada))
        orig = ruta_original(vieja)
        if os.path.isfile(orig):
            os.replace(orig, ruta_original(nueva))
            orig_json = os.path.splitext(orig)[0] + ".json"
            if os.path.isfile(orig_json):
                os.replace(orig_json, os.path.splitext(ruta_original(nueva))[0] + ".json")
        log.info("Foto renombrada: %s -> %s", os.path.basename(vieja), os.path.basename(nueva))
    return os.path.basename(nueva_comun + sufijo) + ".jpg"


def guardar(nombre, opciones):
    """
    Lanza el guardado en un hilo: procesado a resolución completa, firma, JPG y
    JSON (con los ajustes usados) y renombrado si cambia el objeto. Estado en EDICION.
    """
    _ocupado()
    base, ruta_jpg, ruta_fits, ruta_json = rutas(nombre)
    if not os.path.isfile(ruta_fits):
        raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede reprocesar"))
    EDICION.update({"en_curso": True, "ok": None, "archivo": nombre, "nombre_nuevo": "",
                    "mensaje": _("Procesando a resolución completa...")})

    def _trabajo():
        try:
            def progreso(subfase, fraccion):
                EDICION["mensaje"] = _("Procesando a resolución completa ({p} %)...", p=int(fraccion * 100))
            imagen, meta = procesar_foto(nombre, opciones, completa=True, progreso=progreso)
            EDICION["mensaje"] = _("Guardando...")
            _apartar_original(base, ruta_jpg, ruta_json)
            cv2.imwrite(ruta_jpg, imagen, [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_GUARDADO])
            firma.guardar_meta(ruta_jpg, meta)
            _fijar_vista_guardada(nombre, _clave_vista(nombre, ajustes_desde(opciones), lado_vista(opciones)))
            nuevo = _renombrar(base, meta["objeto"])
            EDICION.update({"ok": True, "nombre_nuevo": nuevo,
                            "mensaje": _("Foto guardada como {nombre}", nombre=nuevo) if nuevo != nombre else _("Foto guardada")})
            log.info("Foto %s reprocesada desde el editor (%s)", nuevo, meta["ajustes"])
        except Exception as e:
            log.exception("Error guardando la foto editada")
            EDICION.update({"ok": False, "mensaje": _("Error al guardar: {e}", e=e)})
        finally:
            EDICION["en_curso"] = False

    threading.Thread(target=_trabajo, name="editor-guardar", daemon=True).start()
    return dict(EDICION)


def resolucion_completa(nombre, opciones):
    """
    Lanza en un hilo el procesado de la foto entera a resolución completa con `opciones`,
    igual que al guardar (con firma), pero sin tocar la galería: el JPG se queda en memoria
    (jpg_completa) para que el editor lo enseñe y se mire al 100 % con el zoom. Estado en
    COMPLETA; su "id" cambia con cada una, para que la web no enseñe una vieja.
    """
    _ocupado()
    __, __, ruta_fits, __ = rutas(nombre)
    if not os.path.isfile(ruta_fits):
        raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede reprocesar"))
    COMPLETA.update({"en_curso": True, "ok": None, "archivo": nombre, "id": COMPLETA["id"] + 1,
                     "mensaje": _("Procesando a resolución completa...")})
    ident = COMPLETA["id"]

    def _trabajo():
        try:
            def progreso(subfase, fraccion):
                COMPLETA["mensaje"] = _("Procesando a resolución completa ({p} %)...", p=int(fraccion * 100))
            imagen, __ = procesar_foto(nombre, opciones, completa=True, progreso=progreso)
            ok, jpg = cv2.imencode(".jpg", imagen, [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_GUARDADO])
            if not ok:
                raise ErrorEditor(_("No se pudo codificar la imagen"))
            alto, ancho = imagen.shape[:2]
            _jpg_completa.update(id=ident, jpg=jpg.tobytes())
            COMPLETA.update({"ok": True, "mensaje": _("Resolución completa lista ({ancho}×{alto})", ancho=ancho, alto=alto)})
        except Exception as e:
            log.exception("Error procesando la foto a resolución completa")
            COMPLETA.update({"ok": False, "mensaje": _("No se pudo procesar: {e}", e=e)})
        finally:
            COMPLETA["en_curso"] = False

    threading.Thread(target=_trabajo, name="editor-completa", daemon=True).start()
    return dict(COMPLETA)


def _ocupado():
    """ErrorEditor si ya hay un procesado a resolución completa en marcha (guardar, completa o TIFF)."""
    if EDICION["en_curso"]:
        raise ErrorEditor(_("Ya hay un guardado en curso"))
    if COMPLETA["en_curso"]:
        raise ErrorEditor(_("Espera a que termine la foto a resolución completa"))
    if TIFF["en_curso"]:
        raise ErrorEditor(_("Espera a que termine el TIFF de 16 bits"))


def codificar_tiff16(rgbf):
    """RGB float [0, 1] -> bytes de un TIFF RGB de 16 bits por canal con compresión sin pérdida."""
    imagen = cv2.cvtColor(procesado.a_16bits(rgbf), cv2.COLOR_RGB2BGR)
    # Con el predictor horizontal (cada píxel menos el anterior) el Deflate comprime mucho más el cielo
    ok, datos = cv2.imencode(".tif", imagen, [cv2.IMWRITE_TIFF_COMPRESSION, TIFF_COMPRESION, cv2.IMWRITE_TIFF_PREDICTOR, 2])
    if not ok:
        raise ErrorEditor(_("No se pudo codificar la imagen"))
    return datos.tobytes()


def exportar_tiff(nombre, opciones):
    """
    Lanza en un hilo el procesado de la foto entera a resolución completa con `opciones`,
    como al guardar pero en coma flotante hasta el final y sin firma, y la deja en memoria
    como TIFF de 16 bits (tiff_exportado) para que el navegador la descargue. No toca la
    galería. Estado en TIFF; su "id" cambia con cada uno.
    """
    _ocupado()
    __, __, ruta_fits, __ = rutas(nombre)
    if not os.path.isfile(ruta_fits):
        raise ErrorEditor(_("Esta foto no tiene FITS guardado; no se puede reprocesar"))
    TIFF.update({"en_curso": True, "ok": None, "archivo": nombre, "id": TIFF["id"] + 1,
                 "mensaje": _("Procesando a resolución completa...")})
    ident = TIFF["id"]

    def _trabajo():
        try:
            def progreso(subfase, fraccion):
                TIFF["mensaje"] = _("Procesando a resolución completa ({p} %)...", p=int(fraccion * 100))
            rgbf, meta = procesar_foto(nombre, opciones, completa=True, progreso=progreso, flotante=True)
            TIFF["mensaje"] = _("Preparando el TIFF de 16 bits...")
            datos = codificar_tiff16(rgbf)
            alto, ancho = rgbf.shape[:2]
            nombre_tiff = os.path.splitext(nombre)[0] + ".tif"
            _tiff.update(id=ident, datos=datos, nombre=nombre_tiff)
            TIFF.update({"ok": True, "nombre": nombre_tiff,
                         "mensaje": _("TIFF de 16 bits listo ({ancho}×{alto}, {mb} MB)", ancho=ancho, alto=alto,
                                      mb=fmt_num(len(datos) / 1e6, 1))})
            log.info("TIFF de 16 bits de %s exportado desde el editor (%d bytes)", nombre, len(datos))
        except Exception as e:
            log.exception("Error exportando el TIFF de 16 bits")
            TIFF.update({"ok": False, "mensaje": _("No se pudo procesar: {e}", e=e)})
        finally:
            TIFF["en_curso"] = False

    threading.Thread(target=_trabajo, name="editor-tiff", daemon=True).start()
    return dict(TIFF)


def tiff_exportado(ident):
    """(bytes, nombre de archivo) del último TIFF de 16 bits si es el `ident`, o None."""
    return (_tiff["datos"], _tiff["nombre"]) if _tiff["datos"] and _tiff["id"] == ident else None


def jpg_completa(ident):
    """El JPG de la última «Resolución completa» si es la `ident`, o None."""
    return _jpg_completa["jpg"] if _jpg_completa["jpg"] and _jpg_completa["id"] == ident else None


def restaurar(nombre):
    """Vuelve a poner el JPG y el JSON originales (los apartados la primera vez que se guardó)."""
    base, ruta_jpg, __, ruta_json = rutas(nombre)
    orig = ruta_original(base)
    if not os.path.isfile(orig):
        raise ErrorEditor(_("Esta foto no tiene original apartado"))
    os.replace(orig, ruta_jpg)
    orig_json = os.path.splitext(orig)[0] + ".json"
    if os.path.isfile(orig_json):
        os.replace(orig_json, ruta_json)
    elif os.path.isfile(ruta_json):
        os.remove(ruta_json)
    log.info("Foto %s restaurada a su original", nombre)


def borrar_original(base):
    """Al eliminar una foto de la galería, quitar también su original apartado, sus capas de estrellas y su vista previa guardada."""
    for ext in (".jpg", ".json"):
        ruta = os.path.splitext(ruta_original(base))[0] + ext
        if os.path.isfile(ruta):
            os.remove(ruta)
    for guardada in (False, True):
        if os.path.isfile(_ruta_vista(base, guardada)):
            os.remove(_ruta_vista(base, guardada))
    estrellas_aparte.borrar_capas(base)


def jpg_guardado(nombre, lado=ANCHO_PREVIEW):
    """
    La foto tal como está ahora en la galería (la última versión guardada), en JPEG y
    con el lado mayor a `lado` (ANCHO_PREVIEW, ligero para el wifi del campo, o
    ANCHO_PREVIEW_GRANDE en una pantalla grande): lo primero que enseña el editor al abrir.
    """
    __, ruta_jpg, __, __ = rutas(nombre)
    imagen = cv2.imread(ruta_jpg, cv2.IMREAD_COLOR) if os.path.isfile(ruta_jpg) else None
    if imagen is None:
        raise ErrorEditor(_("Imagen no encontrada"))
    ok, jpg = cv2.imencode(".jpg", _reducir(imagen, lado), [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_PREVIEW])
    if not ok:
        raise ErrorEditor(_("No se pudo codificar la vista previa"))
    return jpg.tobytes()


def jpg_original(nombre):
    """Ruta del JPG que se muestra como 'original' en el editor: el apartado si lo hay, si no el actual."""
    base, ruta_jpg, __, __ = rutas(nombre)
    orig = ruta_original(base)
    return orig if os.path.isfile(orig) else ruta_jpg
