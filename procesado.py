# procesado.py
#
# Procesado "estilo Seestar" del apilado, en este orden:
#   1. Gradiente: se ajusta una superficie polinómica de 2º orden al fondo
#      (con estrellas y objeto enmascarados) y se resta. Espacio lineal.
#      Después, calibración de color: a cada canal se le resta su cielo y se
#      equilibran con las estrellas del campo (la estrella mediana, blanca).
#   2. Reducción de ruido, todavía en lineal (donde el ruido es uniforme y
#      simétrico): por escalas de 1 a 16 px, cada una atenuada según lo que
#      destaca sobre el ruido medido en ella; más fuerte en color que en
#      luminancia. Estrellas, bordes y gradientes suaves pasan intactos.
#   3. Neutralización de fondo + estirado adaptativo multiescala: se estira la luminancia con una
#      ganancia LOCAL (alta en el fondo, baja en estrellas y núcleos) y el color
#      se escala en proporción, así lo brillante no se quema ni pierde el color.
#   4. Contraste local (CLAHE en luminancia) + curva en S suave.
#   5. Color, en dos partes:
#      - base (color_base): reneutralizar el fondo y un solo color por estrella;
#        necesita el vecindario y las máscaras de estrellas.
#      - ajustes rápidos (ajustes_rapidos): temperatura de color, brillo general,
#        SCNR (quitar dominante verde), saturación (la general y la de los colores
#        elegidos con el cuentagotas) y curvas por puntos de control.
#        Son píxel a píxel (o por tabla), así que el editor de la galería los
#        repite en el navegador sobre la base en 8 bits para verlos al instante
#        (static/js/retoque.js); al guardar se hacen aquí en coma flotante a
#        resolución completa. Las dos versiones han de dar lo mismo: cualquier
#        cambio en una va también en la otra.
#
# Tres estilos: natural, seestar (por defecto) y agresivo, con ajustes finos
# (ruido, contraste, saturación) en la sección [Procesado] de config.ini.

import logging
import math
import configparser
import config_ini
import json
import threading

import numpy as np
import cv2

from idioma import _

log = logging.getLogger("scopepower.procesado")

ESTILOS = {
    #            gradiente ruido  contraste saturacion scnr  + estirado (fondo_objetivo, agresividad, compresion, recuperacion)
    "natural":  {"gradiente": True, "aplanar": False, "ruido": 0.30, "contraste": 0.25, "saturacion": 1.3, "scnr": 0.5, "scnr_estrellas": True,
                 "saturacion_estrellas": 1.0, "color_estrellas_uniforme": True, "fondo_objetivo": 0.10, "agresividad": 0.6, "compresion": 0.3, "recuperacion": 1.0, "nitidez": 0.0},
    "seestar":  {"gradiente": True, "aplanar": False, "ruido": 0.55, "contraste": 0.50, "saturacion": 1.7, "scnr": 0.8, "scnr_estrellas": True,
                 "saturacion_estrellas": 1.2, "color_estrellas_uniforme": True, "fondo_objetivo": 0.13, "agresividad": 0.7, "compresion": 0.3, "recuperacion": 1.0, "nitidez": 0.0},
    "agresivo": {"gradiente": True, "aplanar": False, "ruido": 0.80, "contraste": 0.80, "saturacion": 2.1, "scnr": 1.0, "scnr_estrellas": True,
                 "saturacion_estrellas": 1.2, "color_estrellas_uniforme": True, "fondo_objetivo": 0.16, "agresividad": 0.8, "compresion": 0.2, "recuperacion": 1.1, "nitidez": 0.0},
    # saturacion_estrellas: la saturación general multiplica también los halos de las
    # estrellas, y en un doblete con cámara de color el halo es rojo + azul (los dos
    # enfocan fuera del verde; medido en la Pacman: halo R/G 1,04 y B/G 1,89 frente a
    # 0,71 y 1,21 en el núcleo), así que las estrellas azules salen violeta. Con su
    # propia saturación (sobre la máscara de estrellas) quedan blancas, azules o
    # naranjas según su color real y la nebulosa conserva la general.
    # scnr_estrellas: el SCNR se aplica también a las estrellas. Se excluían por
    # miedo a teñirlas de magenta, pero el método «average neutral» solo baja el
    # verde hasta la media de rojo y azul, nunca por debajo: una estrella azul o
    # naranja no cambia y una con el halo verdoso (M 13, 8-oct-2026: a 4-10 px
    # del núcleo el verde dominaba, B/G 0,5-0,85, por el foco de esa noche) queda
    # neutra. Con false, el comportamiento anterior.
    # color_estrellas_uniforme: cada estrella con un solo color, el promedio de sus
    # píxeles ponderado por la luz. Con el refractor y la cámara de color el azul y
    # el verde enfocan en el núcleo y el rojo desenfocado forma el halo: la misma
    # estrella sale con un punto azul dentro de una mancha naranja (M 92, 8-oct-2026:
    # núcleo B/G 1,11 y halo 0,86 en lineal). Una estrella no tiene dos colores.
    # "aplanar" (fondo local a gran escala) queda como opción manual: no elimina
    # las sombras de polvo del sensor, que tienen el tamaño de una galaxia
    # (eso solo lo arreglan los flats), y puede comerse nebulosas extensas.
}


def leer_config():
    """Estilo y ajustes. Un valor explícito en [Procesado] manda sobre el del estilo."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    p = cfg["Procesado"] if "Procesado" in cfg else {}
    estilo = str(p.get("estilo", "seestar")).lower()
    if estilo not in ESTILOS:
        estilo = "seestar"
    ajustes = dict(ESTILOS[estilo])
    ajustes["estilo"] = estilo
    for clave in ("ruido", "contraste", "saturacion", "saturacion_estrellas", "scnr", "brillo", "temperatura",
                  "fondo_objetivo", "agresividad", "compresion", "recuperacion", "escala", "realce"):
        v = p.get(clave, "")
        if str(v).strip() != "":
            ajustes[clave] = float(v)
    for clave in ("gradiente", "aplanar", "croma_fondo", "scnr_estrellas", "color_estrellas_uniforme", "halo_saturadas", "freno_saturacion"):
        if str(p.get(clave, "")).strip() != "":
            ajustes[clave] = str(p.get(clave)).lower() == "true"
    if str(p.get("escala_aplanado", "")).strip() != "":
        ajustes["escala_aplanado"] = float(p.get("escala_aplanado"))
    if str(p.get("curva", "")).strip() != "":
        ajustes["curva"] = str(p.get("curva")).strip().lower()
    if str(p.get("modelo_gradiente", "")).strip() != "":
        ajustes["modelo_gradiente"] = modelo_gradiente({"modelo_gradiente": p.get("modelo_gradiente")})
    # Curvas por puntos de control del editor, guardadas como JSON (ver normalizar_curvas)
    if str(p.get("curvas", "")).strip() != "":
        try:
            ajustes["curvas"] = normalizar_curvas(json.loads(p.get("curvas")))
        except ValueError:
            log.warning("[Procesado] curvas no es un JSON válido; se ignora")
    return ajustes


# Presets: conjuntos de ajustes con nombre, guardados en presets_procesado.json
# (propio de cada PC; copiar_a_campo.bat no lo copia). Se crean desde el editor
# de la galería o desde el apilado y se cargan en cualquiera de los dos.
PRESETS_RUTA = "presets_procesado.json"
CLAVES_PRESET = ("estilo", "estirado", "curva", "fondo_objetivo", "compresion", "brillo", "temperatura",
                 "ruido", "contraste", "saturacion", "saturacion_estrellas", "scnr", "scnr_estrellas", "color_estrellas_uniforme",
                 "gradiente", "aplanar", "croma_fondo", "nitidez", "curvas", "realce", "freno_saturacion")
_lock_presets = threading.Lock()


def leer_presets():
    """{nombre: ajustes} ordenado por nombre; {} si no hay fichero o está roto."""
    try:
        with open(PRESETS_RUTA, "r", encoding="utf-8") as f:
            datos = json.load(f)
        if not isinstance(datos, dict):
            return {}
        return {str(k): v for k, v in sorted(datos.items(), key=lambda kv: kv[0].lower()) if isinstance(v, dict)}
    except (OSError, ValueError):
        return {}


def _filtrar_preset(ajustes):
    limpio = {}
    for k in CLAVES_PRESET:
        if k not in ajustes or ajustes[k] is None or (not isinstance(ajustes[k], dict) and str(ajustes[k]).strip() == ""):
            continue
        v = ajustes[k]
        if k in ("gradiente", "aplanar", "croma_fondo", "scnr_estrellas", "color_estrellas_uniforme", "freno_saturacion"):
            limpio[k] = (str(v).lower() == "true") if not isinstance(v, bool) else v
        elif k in ("estilo", "estirado", "curva"):
            limpio[k] = str(v).lower()
        elif k == "curvas":
            # Siempre presente (aunque vacío): al cargar el preset borra las curvas anteriores
            limpio[k] = normalizar_curvas(v if isinstance(v, dict) else {})
        else:
            try:
                limpio[k] = float(v)
            except (TypeError, ValueError):
                pass
    return limpio


def guardar_preset(nombre, ajustes):
    """Crea o sustituye un preset. Devuelve el diccionario completo de presets."""
    nombre = " ".join(str(nombre or "").split())[:40]
    if not nombre:
        raise ValueError(_("El preset necesita un nombre"))
    with _lock_presets:
        presets = leer_presets()
        presets[nombre] = _filtrar_preset(ajustes or {})
        with open(PRESETS_RUTA, "w", encoding="utf-8") as f:
            json.dump(presets, f, ensure_ascii=False, indent=1)
    return leer_presets()


# ── Preset automático por tipo de objeto ─────────────────────────────────────
# Al apuntar a un objeto (GoTo, planetario, Esta noche, plan de la noche) el
# apilado en tiempo real carga el preset que corresponde a su familia, si existe
# uno con ese nombre: «Galaxias» para las galaxias, «Nebulosas» para nebulosas,
# nebulosas planetarias y restos de supernova, «Cúmulos» (o «Cúmulos abiertos» /
# «Cúmulos globulares») para los cúmulos. Sin preset para esa familia no se toca
# nada. Se desactiva con [Procesado] preset_automatico = false.
PRESETS_POR_TIPO = {
    "Galaxia": ("galaxias", "galaxia"),
    "Nebulosa": ("nebulosas", "nebulosa"),
    "Nebulosa planetaria": ("nebulosas planetarias", "nebulosas", "nebulosa"),
    "Resto de supernova": ("restos de supernova", "nebulosas", "nebulosa"),
    "Cúmulo abierto": ("cumulos abiertos", "cumulos", "cumulo"),
    "Cúmulo globular": ("cumulos globulares", "cumulos", "cumulo"),
    "Cometa": ("cometas", "cometa"),
    "Planeta": ("planetas", "planeta"),
    "Luna": ("luna",),
    "Sol": ("sol",),
}
# Último preset cargado automáticamente, para que la pantalla de Apilado lo refleje
PRESET_AUTOMATICO = {"contador": 0, "nombre": "", "tipo": "", "hora": ""}


def _normalizar(texto):
    try:
        from unidecode import unidecode
        texto = unidecode(str(texto or ""))
    except Exception:
        texto = str(texto or "")
    return " ".join(texto.lower().split())


def preset_para_tipo(tipo, presets=None):
    """Nombre del preset que corresponde a la familia `tipo` (categoría de la galería), o None."""
    candidatos = PRESETS_POR_TIPO.get(str(tipo or ""), ())
    if not candidatos:
        return None
    presets = leer_presets() if presets is None else presets
    por_nombre = {_normalizar(n): n for n in presets}
    for c in candidatos:
        if c in por_nombre:
            return por_nombre[c]
    return None


def preset_automatico_activo():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    try:
        return str(cfg.get("Procesado", "preset_automatico", fallback="true")).strip().lower() not in ("false", "0", "no", "off")
    except Exception:
        return True


def aplicar_preset_por_tipo(tipo):
    """
    Carga en config.ini el preset de la familia `tipo` (el apilado lee los ajustes
    del config en cada foto). Devuelve el nombre cargado o None si no procede.
    """
    if not preset_automatico_activo():
        return None
    presets = leer_presets()
    nombre = preset_para_tipo(tipo, presets)
    if not nombre:
        return None
    # Un preset sin curva o sin saturación de estrellas es de antes de esos controles
    ajustes = dict({"curva": "gamma"}, **presets[nombre])
    guardar_config(ajustes)
    from datetime import datetime
    PRESET_AUTOMATICO.update({"contador": PRESET_AUTOMATICO["contador"] + 1, "nombre": nombre,
                              "tipo": str(tipo or ""), "hora": datetime.now().strftime("%H:%M:%S")})
    log.info("Preset «%s» cargado por el tipo de objeto (%s)", nombre, tipo)
    return nombre


def borrar_preset(nombre):
    with _lock_presets:
        presets = leer_presets()
        presets.pop(str(nombre), None)
        with open(PRESETS_RUTA, "w", encoding="utf-8") as f:
            json.dump(presets, f, ensure_ascii=False, indent=1)
    return leer_presets()


def guardar_config(cambios):
    with config_ini.editar() as cfg:
        _poner_procesado(cfg, cambios)


def _poner_procesado(cfg, cambios):
    if "Procesado" not in cfg:
        cfg["Procesado"] = {}
    for k, v in cambios.items():
        if k in ("estilo", "ruido", "contraste", "saturacion", "saturacion_estrellas", "scnr", "scnr_estrellas", "color_estrellas_uniforme",
                 "gradiente", "aplanar", "croma_fondo", "escala_aplanado",
                 "fondo_objetivo", "agresividad", "compresion", "recuperacion", "escala", "curva",
                 "brillo", "temperatura", "realce", "halo_saturadas", "freno_saturacion"):
            cfg["Procesado"][k] = str(v).lower() if isinstance(v, bool) else str(v)
        elif k == "curvas":
            # Puede venir como dict (de la web) o como el JSON ya hecho (de un preset); vacío = sin curvas
            if isinstance(v, str):
                try:
                    v = json.loads(v) if v.strip() else {}
                except ValueError:
                    v = {}
            curvas = normalizar_curvas(v)
            cfg["Procesado"]["curvas"] = json.dumps(curvas, separators=(",", ":")) if curvas else ""


# ─────────────────────────────────────────────────────────────────────────────
#  0. Recorte de zoom (campo visible)
# ─────────────────────────────────────────────────────────────────────────────
# Con un sensor grande y focal corta los objetos pequeños (globulares,
# planetarias, galaxias) salen diminutos. zoom_preview ([Dispositivos] de
# config.ini) es el porcentaje que se quita por los bordes: 0 = campo completo,
# 50 = se ve el 50 % del lado, 75 = el 25 %. El recorte se hace sobre el cubo
# lineal, ANTES de procesar: el plate solve, el alineado y el FITS apilado
# siguen a campo completo (cuantas más estrellas, mejor resuelve).

def fraccion_campo(config=None):
    """Fracción del lado del campo que se muestra (1.0 = todo), según zoom_preview."""
    try:
        if config is None:
            config = configparser.ConfigParser(strict=False)
            config.read("config.ini")
        zoom = int(float(config["Dispositivos"].get("zoom_preview", 0)))
    except Exception:
        zoom = 0
    zoom = min(90, max(0, zoom))
    return (100 - zoom) / 100.0


def recortar_centro(cubo, fraccion):
    """
    Recorte central de un cubo (3, H, W) o imagen (H, W, 3) conservando
    `fraccion` del ancho y del alto. Devuelve (recorte, x0, y0): el
    desplazamiento en píxeles de la esquina superior izquierda respecto a la
    imagen completa, que necesitan las anotaciones.
    """
    if fraccion >= 0.999:
        return cubo, 0, 0
    canales_primero = cubo.ndim == 3 and cubo.shape[0] == 3 and cubo.shape[-1] != 3
    h, w = (cubo.shape[1], cubo.shape[2]) if canales_primero else cubo.shape[:2]
    nh, nw = max(8, int(round(h * fraccion))), max(8, int(round(w * fraccion)))
    y0, x0 = (h - nh) // 2, (w - nw) // 2
    if canales_primero:
        rec = cubo[:, y0:y0 + nh, x0:x0 + nw]
    else:
        rec = cubo[y0:y0 + nh, x0:x0 + nw]
    return np.ascontiguousarray(rec), x0, y0


def recortar_campo(cubo, fraccion, zona=None, margen=0.0):
    """
    Recorte completo del campo: primero la `zona` (x0, y0, ancho, alto) cubierta
    por todas las fotos del apilado (con montura altacimutal la rotación de campo
    deja los bordes con menos fotos; si no viene, se detecta en la imagen),
    después un `margen` extra por cada lado (fracción del lado, 0..0.3; el
    "Recorte de bordes" del editor) y, dentro, el recorte central de zoom.
    Devuelve (recorte, x0, y0) con el desplazamiento respecto a la imagen
    completa, como recortar_centro.
    """
    zx, zy = 0, 0
    canales_primero = cubo.ndim == 3 and cubo.shape[0] == 3 and cubo.shape[-1] != 3
    if not zona:
        zona = zona_automatica(cubo)
    if zona:
        x0, y0, ancho, alto = [int(v) for v in zona]
        cubo = cubo[:, y0:y0 + alto, x0:x0 + ancho] if canales_primero else cubo[y0:y0 + alto, x0:x0 + ancho]
        zx, zy = x0, y0
    margen = float(min(max(margen, 0.0), 0.3))
    if margen > 0:
        h, w = (cubo.shape[1], cubo.shape[2]) if canales_primero else cubo.shape[:2]
        mx, my = int(w * margen), int(h * margen)
        cubo = cubo[:, my:h - my, mx:w - mx] if canales_primero else cubo[my:h - my, mx:w - mx]
        zx, zy = zx + mx, zy + my
    rec, x1, y1 = recortar_centro(cubo, fraccion)
    return np.ascontiguousarray(rec), zx + x1, zy + y1


def fraccion_con_giro(ancho, alto, giro):
    """
    Mayor fracción del lado que cabe entera dentro de un campo de ancho × alto
    cuando el encuadre se gira `giro` grados sin cambiar de proporción: 1.0 en
    los múltiplos de 180° (y de 90° si el campo es cuadrado), 0,71 a 45° en un
    campo cuadrado.
    """
    c, s = abs(math.cos(math.radians(giro))), abs(math.sin(math.radians(giro)))
    return min(1.0, ancho / (ancho * c + alto * s), alto / (ancho * s + alto * c))


def _traslacion(dx, dy):
    return np.array([[1.0, 0.0, dx], [0.0, 1.0, dy], [0.0, 0.0, 1.0]])


def geometria_giro(ancho, alto, fraccion, giro, espejo=False, centro=None):
    """
    Geometría del encuadre de girar_campo sobre una zona útil de ancho × alto, sin
    tocar la imagen (la usa también «Apunta aquí» para deshacer el giro de un
    toque). `centro`: (x, y) en píxeles de la zona alrededor del cual se recorta
    el zoom (None = el centro de la zona); si el recorte no cabe, se arrima lo
    justo para no salirse del campo. Devuelve un dict:
      T        matriz 3×3 que lleva un píxel (x, y) de la zona al recorte
      ancho, alto   tamaño del recorte
      cuartos  cuartos de vuelta en horario (0..3), tras el espejo
      M        matriz 2×3 del warpAffine si hay que interpolar; None si no
      recorte  (x, y): sin interpolar, la esquina del recorte
      ventana  con M, (x0, y0, x1, y1): el trozo de la zona (ya volteada y con los
               cuartos dados) que pisa el encuadre girado, lo único que se interpola
    """
    w, h = int(ancho), int(alto)
    T = np.eye(3)
    if espejo:
        T = np.array([[-1.0, 0.0, w - 1.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]) @ T
    giro = (float(giro) + 180.0) % 360.0 - 180.0
    cuartos = int(round(giro / 90.0))
    resto = giro - 90.0 * cuartos
    cuartos %= 4
    for __ in range(cuartos):                         # un cuarto en horario: (x, y) -> (alto - 1 - y, x)
        T = np.array([[0.0, -1.0, h - 1.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]) @ T
        w, h = h, w
    # Centro del encuadre, llevado al espacio ya volteado y girado en cuartos; por
    # defecto el centro de la zona (dx = dy = 0: el mismo recorte central de siempre)
    dx = dy = 0.0
    if centro is not None:
        try:
            cx, cy, __ = T @ np.array([float(centro[0]), float(centro[1]), 1.0])
            if math.isfinite(cx) and math.isfinite(cy):
                dx, dy = cx - (w - 1) / 2.0, cy - (h - 1) / 2.0
        except (TypeError, ValueError, IndexError):
            pass
    if abs(resto) < 0.05:
        if fraccion >= 0.999:
            return {"T": T, "ancho": w, "alto": h, "cuartos": cuartos, "M": None, "recorte": (0, 0)}
        nh, nw = max(8, int(round(h * fraccion))), max(8, int(round(w * fraccion)))      # como recortar_centro
        y1, x1 = (h - nh) // 2, (w - nw) // 2
        x1 = min(max(x1 + int(round(dx)), 0), w - nw)
        y1 = min(max(y1 + int(round(dy)), 0), h - nh)
        return {"T": _traslacion(-x1, -y1) @ T, "ancho": nw, "alto": nh, "cuartos": cuartos, "M": None, "recorte": (x1, y1)}
    f = min(fraccion, fraccion_con_giro(w, h, resto))
    nw, nh = max(8, int(w * f)), max(8, int(h * f))
    # Solo hace falta el trozo que pisa el encuadre girado (más 3 px para la bicúbica):
    # medio ancho y medio alto del rectángulo girado, y el centro arrimado para que quepa
    c, s = abs(math.cos(math.radians(resto))), abs(math.sin(math.radians(resto)))
    hx, hy = (nw * c + nh * s) / 2.0, (nw * s + nh * c) / 2.0
    cx = (w - 1) / 2.0 + (min(max(dx, hx - (w - 1) / 2.0), (w - 1) / 2.0 - hx) if (w - 1) / 2.0 > hx else 0.0)
    cy = (h - 1) / 2.0 + (min(max(dy, hy - (h - 1) / 2.0), (h - 1) / 2.0 - hy) if (h - 1) / 2.0 > hy else 0.0)
    x0, y0 = max(0, int(cx - hx) - 3), max(0, int(cy - hy) - 3)
    x1, y1 = min(w, int(cx + hx) + 4), min(h, int(cy + hy) + 4)
    M = cv2.getRotationMatrix2D((cx - x0, cy - y0), -resto, 1.0)
    M[0, 2] += (nw - 1) / 2.0 - (cx - x0)
    M[1, 2] += (nh - 1) / 2.0 - (cy - y0)
    T = np.vstack([M, [0.0, 0.0, 1.0]]) @ _traslacion(-x0, -y0) @ T
    return {"T": T, "ancho": nw, "alto": nh, "cuartos": cuartos, "M": M, "recorte": (x0, y0), "ventana": (x0, y0, x1, y1)}


def _centro_en_zona(centro, ancho, alto, zx, zy):
    """
    El centro del encuadre, dado como fracciones (fx, fy) de la imagen completa
    de ancho × alto (0..1, lo que guarda el editor en los ajustes), en píxeles de
    la zona útil que empieza en (zx, zy). None si no viene o no vale.
    """
    if centro is None:
        return None
    try:
        fx, fy = float(centro[0]), float(centro[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return fx * ancho - zx, fy * alto - zy


def girar_campo(cubo, fraccion, giro, zona=None, margen=0.0, espejo=False, centro=None):
    """
    Como recortar_campo, pero con el encuadre girado `giro` grados alrededor del
    centro de la zona útil (positivo = la imagen gira en sentido horario) y, con
    `espejo`, volteado antes de izquierda a derecha. `centro`: (fx, fy),
    fracciones de la imagen completa alrededor de las cuales se recorta el zoom
    (None = el centro de la zona; ver geometria_giro). Devuelve (recorte, M): M es
    la matriz afín 2×3 que lleva un píxel (x, y) de la imagen completa al
    recorte, que necesitan las anotaciones. Sin giro ni espejo el recorte es el
    mismo de recortar_campo. Vale para un cubo (3, H, W), una imagen (H, W, 3) o
    un plano (H, W), y conserva el tipo (float32, uint16, uint8).

    Los cuartos de vuelta se hacen cambiando filas por columnas, sin interpolar
    ni perder campo. El resto (entre -45° y 45°) se interpola (bicúbica, acotada
    a los valores vecinos para que las estrellas no dejen anillos oscuros), y
    como las esquinas se salen del campo el recorte se encoge lo justo: con
    `fraccion` por debajo de fraccion_con_giro() no se pierde nada más.
    """
    canales_primero = cubo.ndim == 3 and cubo.shape[0] == 3 and cubo.shape[-1] != 3
    ejes = (1, 2) if canales_primero else (0, 1)
    rec, zx, zy = recortar_campo(cubo, 1.0, zona, margen)
    g = geometria_giro(rec.shape[ejes[1]], rec.shape[ejes[0]], fraccion, giro, espejo,
                       centro=_centro_en_zona(centro, cubo.shape[ejes[1]], cubo.shape[ejes[0]], zx, zy))
    T = (g["T"] @ _traslacion(-zx, -zy))[:2]
    if espejo:
        rec = np.flip(rec, axis=ejes[1])
    if g["cuartos"]:
        rec = np.rot90(rec, -g["cuartos"], axes=ejes)     # np.rot90 gira en antihorario
    x1, y1 = g["recorte"]
    nw, nh = g["ancho"], g["alto"]
    M = g["M"]
    if M is None:
        rec = rec[:, y1:y1 + nh, x1:x1 + nw] if canales_primero else rec[y1:y1 + nh, x1:x1 + nw]
        return np.ascontiguousarray(rec), T
    x0, y0, x1, y1 = g["ventana"]
    rec = rec[:, y0:y1, x0:x1] if canales_primero else rec[y0:y1, x0:x1]
    nucleo = np.ones((3, 3), np.uint8)

    def _girar(img):
        img = np.ascontiguousarray(img if img.dtype in (np.uint8, np.uint16, np.float32) else img.astype(np.float32))
        sal = cv2.warpAffine(img, M, (nw, nh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        bajo = cv2.warpAffine(cv2.erode(img, nucleo), M, (nw, nh), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_REFLECT)
        alto_ = cv2.warpAffine(cv2.dilate(img, nucleo), M, (nw, nh), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_REFLECT)
        return np.clip(sal, bajo, alto_)

    if canales_primero:
        return np.stack([_girar(rec[i]) for i in range(3)]), T
    return _girar(rec), T


def matriz_campo(ancho, alto, fraccion, giro, zona=None, margen=0.0, espejo=False, centro=None):
    """
    La geometría de girar_campo sin la imagen: (M, ancho_recorte, alto_recorte),
    con M la afín 2×3 que lleva un píxel de una imagen completa de ancho × alto
    a su recorte. `zona` ya resuelta: None es la imagen entera (girar_campo, si
    no se le da, la detecta con zona_automatica); `centro` como en girar_campo.
    La usan las anotaciones de la galería, que colocan los objetos sobre un JPG
    ya guardado, y el editor para saber qué píxel del FITS se ha tocado.
    """
    w, h = int(ancho), int(alto)
    zx, zy = 0, 0
    if zona:
        x0, y0, zw, zh = [int(v) for v in zona]
        w, h = min(zw, w - x0), min(zh, h - y0)
        zx, zy = x0, y0
    margen = float(min(max(margen, 0.0), 0.3))
    if margen > 0:
        mx, my = int(w * margen), int(h * margen)
        w, h = w - 2 * mx, h - 2 * my
        zx, zy = zx + mx, zy + my
    g = geometria_giro(w, h, fraccion, giro, espejo, centro=_centro_en_zona(centro, int(ancho), int(alto), zx, zy))
    return (g["T"] @ _traslacion(-zx, -zy))[:2], g["ancho"], g["alto"]


def encuadre_con_arriba(ux, uy, rx, ry):
    """
    (giro, espejo) de girar_campo que dejan hacia arriba la dirección (ux, uy) de
    la imagen (píxeles, y hacia abajo) y hacia la derecha la (rx, ry), que va a
    90° de la primera: el norte y el oeste para "norte arriba", la altura y el
    acimut para "cénit arriba". `espejo` sale True si la segunda cae al otro
    lado (hay que voltear la imagen antes de girar); giro en grados, horario,
    -180..180. None si las direcciones no valen.
    """
    if not all(math.isfinite(v) for v in (ux, uy, rx, ry)) or (ux == 0 and uy == 0):
        return None
    espejo = ux * ry - uy * rx < 0
    if espejo:
        ux = -ux
    # (ux, uy) cae a atan2(ux, -uy) en horario desde arriba: se deshace
    return round((-math.degrees(math.atan2(ux, -uy)) + 180.0) % 360.0 - 180.0, 1), espejo


# Encuadre de la vista previa del apilado y del JPG de la galería ([Dispositivos]
# de config.ini), además del zoom: giro_preview (grados en horario) y
# espejo_preview son el encuadre a mano; con norte_arriba = true mandan el giro
# y el espejo que dejan el norte arriba y el este a la izquierda, que el
# apilador calcula con el plate solving de la referencia y guarda en la
# cabecera del FITS apilado (NORTEGIR, NORTEESP).

def leer_norte(header):
    """(giro, espejo) que dejan el norte arriba, de la cabecera del FITS apilado; None si no los lleva."""
    try:
        if header is None or "NORTEGIR" not in header:
            return None
        return float(header["NORTEGIR"]), bool(header.get("NORTEESP", False))
    except Exception:
        return None


def encuadre_vista(config=None, header=None):
    """
    Encuadre de la vista previa según config.ini: dict con fraccion, giro,
    espejo y norte ("auto" si se ha aplicado el norte arriba de la cabecera,
    "pendiente" si está pedido pero el FITS aún no lo lleva, "" si es a mano).
    """
    if config is None:
        config = configparser.ConfigParser(strict=False)
        config.read("config.ini")
    d = config["Dispositivos"] if "Dispositivos" in config else {}
    try:
        giro = float(d.get("giro_preview", 0) or 0) % 360.0
    except ValueError:
        giro = 0.0
    espejo = str(d.get("espejo_preview", "false")).strip().lower() == "true"
    norte = ""
    if str(d.get("norte_arriba", "false")).strip().lower() == "true":
        n = leer_norte(header)
        norte = "auto" if n else "pendiente"
        if n:
            giro, espejo = n
    return {"fraccion": fraccion_campo(config), "giro": giro, "espejo": espejo, "norte": norte}


def zona_automatica(cubo, margen=12):
    """
    Zona útil de un apilado que no trae ZONA* en la cabecera (guardado antes de
    que existiera): el mayor rectángulo sin bordes negros de la alineación. La
    rotación de campo deja cuñas diagonales en las esquinas, así que no basta
    con quitar filas y columnas enteras: se parte de una máscara de "hay
    imagen" (a 1/8 de resolución, > 0.8 del cielo) y se encoge el rectángulo por
    el lado menos cubierto hasta que queda entero dentro, como zona_comun del
    apilado. Devuelve (x0, y0, ancho, alto) o None si no hay nada que recortar.
    """
    canales_primero = cubo.ndim == 3 and cubo.shape[0] == 3 and cubo.shape[-1] != 3
    lum = cubo.mean(axis=0) if canales_primero else (cubo.mean(axis=2) if cubo.ndim == 3 else cubo)
    h, w = lum.shape
    f = max(1, min(h, w) // 376)
    peq = cv2.resize(np.asarray(lum, dtype=np.float32), (max(8, w // f), max(8, h // f)), interpolation=cv2.INTER_AREA)
    peq = cv2.medianBlur(peq, 5)                      # sin estrellas ni ruido
    valido = peq > 0.8 * float(np.median(peq))
    if valido.all():
        return None
    fil, col = np.nonzero(valido)
    if len(fil) == 0:
        return None
    y0, y1, x0, x1 = int(fil.min()), int(fil.max()) + 1, int(col.min()), int(col.max()) + 1
    while y1 - y0 > 2 and x1 - x0 > 2:
        sub = valido[y0:y1, x0:x1]
        if sub.all():
            break
        bordes = {"arriba": sub[0].mean(), "abajo": sub[-1].mean(), "izq": sub[:, 0].mean(), "der": sub[:, -1].mean()}
        peor = min(bordes, key=bordes.get)
        if peor == "arriba": y0 += 1
        elif peor == "abajo": y1 -= 1
        elif peor == "izq": x0 += 1
        else: x1 -= 1
    X0, Y0 = x0 * f, y0 * f
    X1, Y1 = min(w, x1 * f), min(h, y1 * f)
    if X0 > 0: X0 += margen
    if Y0 > 0: Y0 += margen
    if X1 < w: X1 -= margen
    if Y1 < h: Y1 -= margen
    if X1 - X0 < w // 2 or Y1 - Y0 < h // 2:
        return None
    if (X0, Y0, X1, Y1) == (0, 0, w, h):
        return None
    return (int(X0), int(Y0), int(X1 - X0), int(Y1 - Y0))


def leer_zona(header):
    """Zona cubierta por todas las fotos, guardada en la cabecera del FITS apilado
    (ZONAX0, ZONAY0, ZONAW, ZONAH); None si el FITS no la lleva."""
    try:
        if header is None or "ZONAW" not in header:
            return None
        return (int(header["ZONAX0"]), int(header["ZONAY0"]), int(header["ZONAW"]), int(header["ZONAH"]))
    except Exception:
        return None


# ─────────────────────────────────────────────────────────────────────────────
#  1. Gradiente de fondo (espacio lineal)
# ─────────────────────────────────────────────────────────────────────────────

def _rellenar_huecos(malla):
    """Rellena los NaN de una malla (n, m, 3) con la media de sus vecinos válidos, por oleadas."""
    malla = malla.copy()
    for __ in range(malla.shape[0] + malla.shape[1]):
        nan = np.isnan(malla[..., 0])
        if not nan.any():
            break
        ok = (~nan).astype(np.float32)
        suma = cv2.blur(np.where(nan[..., None], 0, malla).astype(np.float32), (3, 3), borderType=cv2.BORDER_CONSTANT)
        cuenta = cv2.blur(ok, (3, 3), borderType=cv2.BORDER_CONSTANT)
        nuevos = nan & (cuenta > 0)
        malla[nuevos] = (suma / np.maximum(cuenta, 1e-6)[..., None])[nuevos]
    if np.isnan(malla).any():
        malla[np.isnan(malla)] = np.nanmean(malla)
    return malla


GRADIENTE_K_OBJETO = 2.5        # sigmas (medidos por debajo) sobre la superficie global desde los que una celda es objeto
GRADIENTE_K_SOMBRA = 5.0        # sigmas por debajo desde los que una celda (sombra de polvo) no entra en la superficie global
GRADIENTE_SIGMA_MIN = 0.15      # el sigma de las celdas no baja de esta fracción del ruido de un píxel de la imagen reducida
GRADIENTE_MARGEN = 0.10         # fracción del lado, junto al borde de la foto, que cuenta como margen
GRADIENTE_K_BRILLANTE = 10.0    # sigmas del ruido de un píxel sobre el fondo local desde los que un píxel es núcleo brillante
GRADIENTE_REJILLAS_OBJETO = (8, 12, 16)     # celdas por lado con las que se busca el objeto, sea cual sea la rejilla del modelo
# Escala mínima, en fracción del lado, de lo que el modelo sigue por encima de la superficie global:
# con rejillas finas lo que las muestras se apartan de ella se suaviza hasta este tamaño. Hasta el
# 3-dic se suavizaba a una celda, y en un campo lleno de nebulosa débil la parte que no llega a
# tomarse por objeto entraba en el modelo: en la Norteamérica y el Pelícano del 19-nov (mosaico
# 2 × 2 con contaminación lumínica en cuenco, 100 ADU más en los bordes que en el centro) el
# Pelícano salía más oscuro que el lago oscuro de al lado, como si fuera gradiente. Con 1/8 del
# lado vuelve a verse y los bordes quedan igual de limpios. Solo con la rejilla automática: quien
# elige a mano una rejilla fina (ajuste avanzado del editor) quiere que siga lo pequeño, como el
# resplandor de un borde o una sombra de polvo. Las rejillas de 8 o menos no cambian
GRADIENTE_ESCALA_RESTO = 0.125


def _malla_gradiente(rgb, n):
    """
    Muestras del fondo para quitar_gradiente: la mediana por canal de cada celda de una
    rejilla n x n, calculada sobre una versión reducida (rápido, 16 x 16 píxeles por celda)
    y sin los píxeles brillantes. Devuelve (malla (n, n, 3) con NaN en las celdas que apenas
    tienen fondo, valida (n, n) bool, ruido de un píxel de la imagen reducida, brillante
    (n, n) bool: las celdas sin mediana porque más de la mitad brilla muy por encima del
    ruido, GRADIENTE_K_BRILLANTE sigmas: el núcleo de un objeto. Con el umbral de las
    estrellas, 2,5 sigmas, caían también las celdas del borde alto de un gradiente fuerte).
    """
    ch = 16
    peq = cv2.resize(rgb, (n * ch, n * ch), interpolation=cv2.INTER_AREA)
    lum = peq.mean(axis=2)
    med = float(np.median(lum))
    # Excluir estrellas, y también los bordes negros que deja el alineado. El
    # umbral va sobre el fondo LOCAL (la luminancia menos su media a dos celdas), no
    # sobre la mediana de toda la foto: con un gradiente marcado y poco ruido (la capa
    # sin estrellas de StarNet, mosaico del 1-nov-2026: +16 ADU arriba con un umbral de
    # 2,5 MAD = 10 ADU) las celdas del borde alto se descartaban enteras, se rellenaban
    # planas con sus vecinas y el modelo se quedaba corto: franja clara al estirar.
    grueso = cv2.GaussianBlur(lum, (0, 0), 2.0 * ch, borderType=cv2.BORDER_REFLECT_101)
    plano = lum - grueso
    med_plano = float(np.median(plano))
    mad = float(np.median(np.abs(plano - med_plano))) * 1.4826 + 1e-6
    negro = lum <= 0.3 * med
    fondo_ok = (plano < med_plano + 2.5 * mad) & ~negro
    nucleo = plano > med_plano + GRADIENTE_K_BRILLANTE * mad
    malla = np.full((n, n, 3), np.nan, dtype=np.float32)
    brillante = np.zeros((n, n), dtype=bool)
    for j in range(n):
        for i in range(n):
            celda = peq[j * ch:(j + 1) * ch, i * ch:(i + 1) * ch]
            mask = fondo_ok[j * ch:(j + 1) * ch, i * ch:(i + 1) * ch]
            if mask.sum() < 0.3 * mask.size:
                # Celda dominada por estrellas, por un núcleo brillante o por el borde negro del apilado
                brillante[j, i] = nucleo[j * ch:(j + 1) * ch, i * ch:(i + 1) * ch].mean() > 0.5
                continue
            malla[j, i] = np.median(celda[mask], axis=0)
    return malla, ~np.isnan(malla[..., 0]), mad, brillante


def _base_superficie(n):
    """Términos (n, n, 6) de una superficie de 2º grado sobre una malla n x n, en coordenadas -1..1."""
    c = (np.arange(n, dtype=np.float64) + 0.5) / n * 2.0 - 1.0
    xx, yy = np.meshgrid(c, c)
    return np.stack([np.ones_like(xx), xx, yy, xx * xx, xx * yy, yy * yy], axis=-1)


def _superficie_2(malla_c, usar, base):
    """Superficie de 2º grado ajustada por mínimos cuadrados a las celdas `usar` de la malla (n, n)."""
    coef = np.linalg.lstsq(base[usar], malla_c[usar], rcond=None)[0]
    return base @ coef


def _objeto_gradiente(malla, valida, ruido):
    """
    Las celdas de la malla (n, n, 3) de quitar_gradiente que son objeto y no cielo.
    valida: las celdas con mediana; ruido: el de un píxel de la imagen reducida.
    Devuelve (objeto, cielo, base): dos mapas (n, n) bool y la base de la superficie
    de 2º grado, (n, n, 6). `cielo` son las celdas con las que se ajustó la superficie.
    """
    rejilla = malla.shape[0]
    base = _base_superficie(rejilla)
    Lm = np.where(valida, malla.mean(axis=2), 0.0).astype(np.float64)
    cielo = valida.copy()
    encima = np.zeros_like(valida)
    for __ in range(8):
        resid = Lm - _superficie_2(Lm, cielo, base)          # + = más brillante que el cielo
        negativos = np.abs(resid[cielo & (resid < 0)])
        sigma = (np.median(negativos) * 1.4826 if negativos.size >= 5
                 else np.median(np.abs(resid[cielo])) * 1.4826)
        # La mediana de una celda es tan fina (256 píxeles) que, con un cielo muy liso, cualquier
        # sesgo de décimas de ADU pasaría por objeto: nada por debajo de una fracción del ruido lo es
        sigma = max(float(sigma), GRADIENTE_SIGMA_MIN * ruido) + 1e-6
        encima = valida & (resid > GRADIENTE_K_OBJETO * sigma)
        # Lo que queda muy por debajo (una sombra de polvo, un borde oscuro) tampoco entra en el
        # ajuste, o tira de la superficie hacia abajo y sus vecinas parecen objeto; sí es muestra
        nuevo = valida & ~encima & (resid >= -GRADIENTE_K_SOMBRA * sigma)
        if nuevo.sum() < 10 or np.array_equal(nuevo, cielo):
            break
        cielo = nuevo
    objeto = encima
    # En el margen de la foto, una celda solo es objeto si el objeto sigue hacia dentro (la
    # primera celda fuera del margen, en su fila o su columna, también lo es): lo que sobresale
    # solo pegado al borde es el resplandor del borde del apilado o una farola, y eso es fondo
    m = max(1, int(round(GRADIENTE_MARGEN * rejilla)))
    if rejilla > 2 * m + 1:
        dentro = objeto.copy()
        objeto[:m, :] &= dentro[m, :][None, :]
        objeto[-m:, :] &= dentro[-m - 1, :][None, :]
        objeto[:, :m] &= dentro[:, m][:, None]
        objeto[:, -m:] &= dentro[:, -m - 1][:, None]
    # Una celda suelta que pasa el umbral por poco es azar (con 2,5 sigmas, una de cada 160), no
    # objeto; si lo dobla, sí lo es (una planetaria o una galaxia pequeña caben en una celda)
    vecinas = cv2.filter2D(objeto.astype(np.float32), -1, np.ones((3, 3), np.float32), borderType=cv2.BORDER_CONSTANT)
    objeto &= (vecinas >= 2) | (resid > 2.0 * GRADIENTE_K_OBJETO * sigma)
    # El borde del objeto, que ya no llega al umbral, tampoco es muestra de fondo: una celda más
    objeto = cv2.dilate(objeto.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & valida
    return objeto, cielo, base


def _zona_objeto(rgb, mallas):
    """
    Dónde hay objeto en la foto, en un mapa bool de 48 celdas por lado (el múltiplo común de
    GRADIENTE_REJILLAS_OBJETO), o None si no se pudo medir. Se busca con rejillas fijas, no
    con la del modelo: la gruesa ve la bruma grande y débil (cada celda tiene menos ruido y
    la celda de más que se deja alrededor es ancha) y las finas, el objeto pequeño que una
    celda grande diluye. Son tres porque cerca del umbral cada una ve cosas distintas (el
    halo de una estrella brillante pegada al borde, Hélice del 13-nov-2026: con 12 celdas
    sí y con 8 y 16 no, por el margen), y lo que cualquiera tome por objeto se protege.
    Así la zona protegida es la misma con cualquier rejilla del modelo; buscándola con las
    celdas del modelo se encogía al afinarlo y la bruma de fuera se restaba (la del Mago
    recortada al 75 %: el 28 % de la foto con 8 celdas, el 16 % con 16 y el 12 % con 32), y
    con 6 celdas era casi toda la foto. mallas: {rejilla: _malla_gradiente()} ya calculadas.
    """
    lado = int(np.lcm.reduce(GRADIENTE_REJILLAS_OBJETO))
    zona = None
    for n in GRADIENTE_REJILLAS_OBJETO:
        malla, valida, ruido, brillante = mallas[n] if n in mallas else _malla_gradiente(rgb, n)
        if np.count_nonzero(valida) < 10:
            continue
        objeto = _objeto_gradiente(malla, valida, ruido)[0]
        # Un núcleo tan brillante que su celda no tiene mediana de fondo es objeto, con una celda
        # más alrededor como las demás: la Hélice (13-nov-2026) cabe en dos celdas de 16, las dos
        # sin mediana, y su halo entraba de muestra de cielo. Y lo es la celda sin mediana pegada
        # al objeto, sea por brillo o por borde
        objeto |= cv2.dilate(brillante.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        objeto |= ~valida & cv2.dilate(objeto.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        objeto = cv2.resize(objeto.astype(np.uint8), (lado, lado), interpolation=cv2.INTER_NEAREST).astype(bool)
        zona = objeto if zona is None else zona | objeto
    return zona


def quitar_gradiente(rgb, rejilla=12, devolver_objeto=False, escala_resto=0.0):
    """
    rgb: (H, W, 3) float lineal. Devuelve la imagen con el gradiente de fondo
    restado (se conserva el nivel medio del fondo para no dejar negativos). Con
    devolver_objeto, (imagen, mapa (rejilla, rejilla) bool de las celdas tomadas por
    objeto, o None si no se pudo hacer el modelo).

    Modelo de fondo: la mediana de cada celda de una rejilla (sin estrellas ni
    bordes negros) suavizada e interpolada, no un polinomio: un polinomio de 2º
    grado no puede seguir un cielo plano por arriba que baja por abajo (viñeteo
    o gradiente asimétrico) y "rebota" dejando una franja clara en un borde. En
    los bordes la malla se extrapola linealmente para que la rampa llegue entera
    hasta el píxel 0.

    Las muestras del modelo tienen que ser de cielo de verdad. Hasta el 2-dic-2026
    una celda se descartaba por objeto solo si sobresalía de su propio entorno (la
    malla suavizada a una celda), y una nebulosa débil mayor que un par de celdas
    no sobresale de sí misma: entraba en el fondo y se restaba, más cuanto más fina
    la rejilla. En la Nebulosa del Mago del 26-nov el modelo llevaba dentro la
    nebulosa con rejillas de 32, 16 y hasta 8 celdas, y la foto salía mejor sin
    quitar el gradiente. Ahora el objeto se busca contra una superficie GLOBAL del
    cielo, de 2º grado y ajustada por debajo (envolvente inferior: en cada vuelta se
    quitan las celdas que quedan más de GRADIENTE_K_OBJETO sigmas por encima, con el
    sigma medido solo en las que quedan por debajo): contra el cielo de toda la foto
    una nebulosa sobresale por grande y débil que sea. Esas celdas, y una más
    alrededor, no son muestras; el modelo ahí sale de las de alrededor. Se
    busca con rejillas fijas (_zona_objeto), no con la del modelo, para que la
    zona protegida no dependa de ella. La
    superficie de 2º grado solo sirve para eso y para cruzar el hueco del objeto: el
    modelo sigue siendo la malla suavizada. Lo que sobresale solo pegado al borde
    de la foto (el resplandor del borde del apilado, una farola) no cuenta como objeto.
    Un falso objeto en un cielo liso sale barato (el modelo ahí lo ponen sus vecinas);
    un objeto tomado por cielo, caro: por eso el umbral es bajo.
    Medido con la del Mago sin estrellas, bruma de su derecha (rojo en ADU a 80,
    160 y 240 px): rejilla de 32, de 8,0/5,0/1,8 a 13,7/11,1/7,9; de 16, de
    12,1/9,2/5,8 a 15,7/13,1/9,7; el cielo de lejos, igual de plano.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    malla, valida, mad, brillante = _malla_gradiente(rgb, rejilla)
    if np.count_nonzero(valida) < 10:
        return (rgb, None) if devolver_objeto else rgb

    base = _base_superficie(rejilla)
    zona = _zona_objeto(rgb, {rejilla: (malla, valida, mad, brillante)})
    muestras = None
    if zona is not None:
        # Una celda del modelo es objeto si lo es la mitad de ella o más
        objeto = cv2.resize(zona.astype(np.float32), (rejilla, rejilla), interpolation=cv2.INTER_AREA) >= 0.5
        muestras = valida & ~objeto
    if muestras is None or muestras.sum() < 10:
        # El objeto llena la foto y casi no queda cielo: se busca con las celdas del modelo
        # y, si tampoco, valen de muestra las celdas con las que se ajustó la superficie
        objeto, cielo, __ = _objeto_gradiente(malla, valida, mad)
        muestras = valida & ~objeto
        if muestras.sum() < 10:
            muestras, objeto = cielo, valida & ~cielo

    def extrapolar(m):
        """Un anillo de celdas extrapoladas linealmente alrededor de la malla (n+2, n+2, 3)."""
        p = np.pad(m, ((1, 1), (1, 1), (0, 0)), mode="edge")
        p[0, 1:-1] = 2 * m[0] - m[1]
        p[-1, 1:-1] = 2 * m[-1] - m[-2]
        p[1:-1, 0] = 2 * m[:, 0] - m[:, 1]
        p[1:-1, -1] = 2 * m[:, -1] - m[:, -2]
        p[0, 0], p[0, -1] = 2 * p[1, 0] - p[2, 0], 2 * p[1, -1] - p[2, -1]
        p[-1, 0], p[-1, -1] = 2 * p[-2, 0] - p[-3, 0], 2 * p[-2, -1] - p[-3, -1]
        return p

    # El modelo, por canal: la superficie global más lo que las muestras se apartan de ella
    # (los huecos del objeto, con lo que se apartan sus vecinas), todo suavizado a una celda.
    # El suavizado se hace con un anillo de celdas extrapoladas linealmente y borde reflejado:
    # con el borde replicado la rampa se aplanaba en las dos celdas exteriores y en el
    # mosaico del 1-nov-2026 quedaba una franja clara de 5 ADU en el 20 % superior (medida
    # en el FITS lineal), que sin estrellas se veía.
    resto = np.full((rejilla, rejilla, 3), np.nan, dtype=np.float32)
    global_ = np.empty((rejilla, rejilla, 3), dtype=np.float32)
    for k in range(3):
        mc = np.where(valida, malla[..., k], 0.0).astype(np.float64)
        global_[..., k] = _superficie_2(mc, muestras, base)
        resto[..., k] = np.where(muestras, mc - global_[..., k], np.nan)
    resto = _rellenar_huecos(resto)
    # Después se suaviza todo a una celda; aquí se añade lo que falta hasta escala_resto (fracción
    # del lado; GRADIENTE_ESCALA_RESTO con la rejilla automática, 0 = solo esa celda)
    extra = float(np.sqrt(max(0.0, (float(escala_resto or 0.0) * rejilla) ** 2 - 1.0)))
    if extra > 0.3:
        resto = cv2.GaussianBlur(resto, (0, 0), extra, borderType=cv2.BORDER_REFLECT_101)
    modelo = global_ + resto
    modelo = cv2.GaussianBlur(extrapolar(modelo), (0, 0), 1.0, borderType=cv2.BORDER_REFLECT_101)[1:-1, 1:-1]

    # Superficie a resolución completa: se reescala la malla CON el anillo extrapolado y se
    # recorta, así fuera de los centros de las celdas exteriores la rampa sigue (cv2.resize
    # a secas la dejaba plana en el último medio tramo de cada borde)
    hp, wp = int(round(h * (rejilla + 2) / rejilla)), int(round(w * (rejilla + 2) / rejilla))
    superficie = cv2.resize(extrapolar(modelo), (wp, hp), interpolation=cv2.INTER_CUBIC)
    oy, ox = int(round(h / rejilla)), int(round(w / rejilla))
    superficie = np.ascontiguousarray(superficie[oy:oy + h, ox:ox + w])
    nivel = superficie.reshape(-1, 3).mean(axis=0)   # nivel medio que se conserva
    salida = rgb - superficie + nivel
    return (salida, objeto) if devolver_objeto else salida


# Segundo modelo del gradiente (ajuste avanzado «modelo_gradiente» del editor): un polinomio de
# grado 4 por canal. En la Norteamérica y el Pelícano del 19-nov la rejilla, que sigue lo de tamaño
# medio, se llevaba la Hα difusa que llena el campo (su fondo, 10-20 ADU más alto que un polinomio
# de grado 4 fuera de la Norteamérica, sobre todo en rojo) y lo que quedaba tiraba a azul: con el
# realce, manchas moradas. Un polinomio de grado 4 no puede seguir nada menor que un cuarto de la
# foto y deja esa nebulosa en su sitio (con grado 3 el gradiente de aquella foto se queda corto en
# 15-20 ADU). Se ajusta a las medianas de una rejilla de 64 × 64 celdas sin estrellas quitando solo
# lo muy desviado: con un rechazo fuerte (0,8 sigmas) quedaban muy pocas celdas y el fondo se
# desviaba 14-25 ADU en las zonas sin muestras.
#
# «automatico» (el de serie, también en [Procesado] modelo_gradiente) quita primero el gradiente con
# la rejilla y usa el polinomio si las dos cosas dicen que es un campo lleno de nebulosa:
#   - lo que queda se abre por debajo de su mediana (la medida del realce, campo_lleno: de la mediana
#     al percentil REALCE_LLENO_PCT del fondo suavizado, en ruidos de un píxel medidos también tras
#     quitar el gradiente, que si no lo infla; en lineal y con las estrellas quitadas por una
#     mediana) al menos GRADIENTE_AUTO_LLENO;
#   - y la rejilla apenas encuentra objeto, menos de GRADIENTE_AUTO_ZONA de las celdas: con la nebulosa
#     por todas partes la toma por fondo, que es justo por lo que se la lleva.
# Medido el 3-dic-2026, sin estrellas: Norteamérica 0,38 y 11 % de objeto, Trompa 0,76 y 0 %, Mago
# 0,20 y 31 %, Alma 0,17 y 44 %. Un objeto pequeño en un cielo vacío también puede pasar al polinomio,
# y le va bien; lo que no le va es un objeto grande con cielo alrededor, que tuerce la superficie, y
# eso lo separa la zona de objeto. Solo con las estrellas aparte: con ellas en la foto la zona de
# objeto sale en el 18-21 % en las cuatro (Mago y Norteamérica, 18 %) y no las distingue; ahí el
# automático es la rejilla, como antes.
#
# «sin_muestras» no elige trozos de cielo: ajusta el fondo a toda la foto reducida y, vuelta a vuelta,
# aparta lo que no es fondo (ver quitar_gradiente_sin_muestras). Se elige a mano; el automático no lo usa.
MODELOS_GRADIENTE = ("automatico", "rejilla", "polinomio", "sin_muestras")
SM_REDUCCION = 4            # se trabaja a 1/4 de lado: sobra para un fondo de gran escala
SM_ESCALA = 0.08            # tamaño de lo que el fondo puede seguir, en fracción del lado menor
SM_GRADO = 2                # la superficie suave de la primera capa
SM_K = (2.0, 4.0)           # sigmas por encima y por debajo del fondo que todavía cuentan como fondo
SM_VUELTAS = 15
SM_MARGEN = 0.5             # lo que se agranda lo protegido, en fracciones de la escala
SM_PROTEGER = 3.0           # sigmas del residuo suavizado desde los que algo destaca (objeto o halo)
GRADIENTE_POLI_GRADO = 4
GRADIENTE_POLI_REJILLA = 64
GRADIENTE_POLI_K = (3.0, 5.4)       # sigmas (MAD de las celdas) por encima y por debajo de la mediana que se aceptan
GRADIENTE_AUTO_LLENO = 0.28
GRADIENTE_AUTO_ZONA = 0.20
_ULTIMO = threading.local()         # el modelo que se usó en este hilo (modelo_gradiente_usado)


def modelo_gradiente(ajustes):
    """
    «automatico» (el de serie), «rejilla» (quitar_gradiente) o «polinomio»
    (quitar_gradiente_polinomio). Ver MODELOS_GRADIENTE.
    """
    m = str((ajustes or {}).get("modelo_gradiente") or "automatico").lower().replace("á", "a")
    return m if m in MODELOS_GRADIENTE else "automatico"


def modelo_gradiente_usado():
    """«rejilla», «polinomio» o «sin_muestras»: el que usó el último procesado de este hilo (None si no quitó el gradiente)."""
    return getattr(_ULTIMO, "gradiente", None)


def lleno_de_nebulosa(rgb, escala, ruido):
    """
    Cuánto se abre el fondo por debajo de su mediana, en ruidos de un píxel: la medida de
    campo_lleno, pero en lineal y sobre la imagen con estrellas (una mediana de 5 px a un cuarto
    de resolución las quita). rgb: lineal en ADU, ya sin gradiente; ruido: el de un píxel, en
    ADU. Ver MODELOS_GRADIENTE.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    f = 4
    if min(h, w) < 32 * f or not ruido:
        return 0.0
    peq = cv2.resize(rgb, (w // f, h // f), interpolation=cv2.INTER_AREA)
    lum = peq.mean(axis=2)
    negro = lum <= 0.3 * float(np.median(lum))         # el borde que deja el alineado
    if np.count_nonzero(~negro) < 100:
        return 0.0
    exceso = (peq - np.median(peq[~negro], axis=0)).max(axis=2).astype(np.float32)
    suave = cv2.GaussianBlur(cv2.medianBlur(exceso, 5), (0, 0), max(1.5, REALCE_SIGMA_PX * float(escala) / f))
    n = int(REALCE_MARGEN_LLENO * min(suave.shape))
    dentro = np.zeros(suave.shape, dtype=bool)
    dentro[n:suave.shape[0] - n, n:suave.shape[1] - n] = True
    muestra = suave[dentro & ~negro]
    if muestra.size < 100:
        return 0.0
    centro = float(np.median(muestra))
    return (centro - float(np.percentile(muestra, REALCE_LLENO_PCT))) / float(ruido)


def quitar_gradiente_polinomio(rgb, devolver_objeto=False):
    """
    Quita el gradiente con un polinomio de grado GRADIENTE_POLI_GRADO por canal (ver
    MODELOS_GRADIENTE): medianas sin estrellas de una rejilla de
    GRADIENTE_POLI_REJILLA celdas por lado, sin las que se desvían mucho de la mediana
    (GRADIENTE_POLI_K), y mínimos cuadrados. No protege el objeto: lo que no puede seguir un
    polinomio así se queda en la foto. Se conserva el nivel medio del fondo. Con devolver_objeto,
    (imagen, None), como quitar_gradiente.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    n, g = GRADIENTE_POLI_REJILLA, GRADIENTE_POLI_GRADO
    malla, valida, __, __ = _malla_gradiente(rgb, n)
    terminos = [(i, j) for i in range(g + 1) for j in range(g + 1 - i)]
    if np.count_nonzero(valida) < 3 * len(terminos):
        return (rgb, None) if devolver_objeto else rgb
    L = malla.mean(axis=2)
    m = float(np.median(L[valida]))
    s = 1.4826 * float(np.median(np.abs(L[valida] - m))) + 1e-6
    usar = valida & (L <= m + GRADIENTE_POLI_K[0] * s) & (L >= m - GRADIENTE_POLI_K[1] * s)
    if np.count_nonzero(usar) < 3 * len(terminos):
        usar = valida
    c = (np.arange(n, dtype=np.float64) + 0.5) / n * 2.0 - 1.0
    U, V = np.meshgrid(c, c)
    base = np.stack([U ** i * V ** j for i, j in terminos], axis=-1)[usar]
    coef = np.linalg.lstsq(base, malla[usar].astype(np.float64), rcond=None)[0]     # (términos, 3)
    # A resolución completa término a término (u^i · v^j es un producto exterior): sin la matriz
    # de todos los términos para cada píxel, que con 15 términos ocuparía varios GB
    u = ((np.arange(w, dtype=np.float64) + 0.5) / w * 2.0 - 1.0)
    v = ((np.arange(h, dtype=np.float64) + 0.5) / h * 2.0 - 1.0)
    modelo = np.zeros((h, w, 3), dtype=np.float32)
    for t, (i, j) in enumerate(terminos):
        modelo += np.outer(v ** j, u ** i).astype(np.float32)[..., None] * coef[t].astype(np.float32)
    nivel = modelo.reshape(-1, 3).mean(axis=0)
    salida = rgb - modelo + nivel
    return (salida, None) if devolver_objeto else salida


def _sm_ajustar_poli(img, fondo, grado):
    """Superficie de grado `grado` ajustada por mínimos cuadrados a los píxeles de fondo, por canal."""
    h, w = img.shape[:2]
    terminos = [(i, j) for i in range(grado + 1) for j in range(grado + 1 - i)]
    u = (np.arange(w, dtype=np.float64) + 0.5) / w * 2.0 - 1.0
    v = (np.arange(h, dtype=np.float64) + 0.5) / h * 2.0 - 1.0
    U, V = np.meshgrid(u, v)
    base = np.stack([U ** i * V ** j for i, j in terminos], axis=-1)
    coef = np.linalg.lstsq(base[fondo], img[fondo].astype(np.float64), rcond=None)[0]
    return (base.reshape(-1, len(terminos)) @ coef).reshape(h, w, -1).astype(np.float32)


def _sm_rellenar(img, fondo, sigma):
    """
    Lo que no es fondo, rellenado desde el fondo de alrededor y todo suavizado a `sigma` px:
    convolución normalizada (media gaussiana de solo los píxeles de fondo). Donde no llega
    ningún fondo cercano se repite con un sigma mayor.
    """
    peso = fondo.astype(np.float32)
    salida = None
    for s_ in (sigma, 2 * sigma, 4 * sigma, 8 * sigma):
        num = cv2.GaussianBlur(img * peso[..., None], (0, 0), s_)
        den = cv2.GaussianBlur(peso, (0, 0), s_)[..., None]
        este = num / np.maximum(den, 1e-6)
        if salida is None:
            salida, cubierto = este, den > 1e-3
        else:
            salida = np.where(cubierto, salida, este)
            cubierto = cubierto | (den > 1e-3)
        if cubierto.all():
            break
    return salida.astype(np.float32)


def _sm_vueltas(img, valido, ajustar, radio, ya_protegido=None):
    """
    Ajusta el fondo con `ajustar(fondo)` y, vuelta a vuelta, deja fuera lo que se aparta de él:
    más de SM_K[0] sigmas por encima o SM_K[1] por debajo píxel a píxel, y lo que destaca más de
    SM_PROTEGER sigmas en el residuo suavizado a la escala del objeto, agrandado con un margen
    para que su halo débil tampoco cuente como cielo. ya_protegido: lo que se aparta desde el
    principio y en todas las vueltas (lo que protegió la etapa anterior: empezando de cero, el
    primer ajuste ya sigue la nebulosa y el residuo no la deja ver). Devuelve (modelo, protegido).
    """
    previo = np.zeros(valido.shape, dtype=bool) if ya_protegido is None else ya_protegido
    fondo = valido & ~previo
    modelo = ajustar(fondo)
    protegido = previo
    minimo = max(64, int(0.05 * np.count_nonzero(valido)))
    m_ = max(1, int(round(SM_MARGEN * radio)))
    margen = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * m_ + 1, 2 * m_ + 1))
    anterior = np.count_nonzero(fondo)
    for __ in range(SM_VUELTAS):
        res = (img - modelo).mean(axis=2)
        r = res[fondo]
        m = float(np.median(r))
        s_ = 1.4826 * float(np.median(np.abs(r - m))) + 1e-6
        # La dispersión del residuo suavizado se mide solo por debajo de su mediana: la nebulosa
        # solo suma, así que no la infla, y lo que queda de gradiente sí cuenta. Medida a los dos
        # lados no destacaba nada; deducida del ruido de un píxel lo protegía casi todo y oscilaba
        # de una vuelta a otra (Mago, 7-dic-2026)
        suave = cv2.GaussianBlur(res, (0, 0), max(1.0, radio / 3.0))
        ms = float(np.median(suave[fondo]))
        abajo = ms - suave[fondo & (suave < ms)]
        ss = 1.4826 * float(np.median(abajo)) + 1e-6 if abajo.size else 1e-6
        destaca = (suave > ms + SM_PROTEGER * ss) & valido
        protegido = cv2.dilate(destaca.astype(np.uint8), margen).astype(bool) | previo
        nuevo = valido & (res <= m + SM_K[0] * s_) & (res >= m - SM_K[1] * s_) & ~protegido
        if np.count_nonzero(nuevo) < minimo:
            # Casi todo destaca: lo más bajo del residuo sigue siendo fondo. Parar aquí dejaba el
            # modelo de una vuelta anterior, y agrandar el margen protegía menos en vez de más
            corte = float(np.partition(res[valido], minimo)[minimo])
            nuevo = valido & (res <= corte)
        modelo = ajustar(nuevo)
        cambio = abs(np.count_nonzero(nuevo) - anterior) / valido.size
        fondo, anterior = nuevo, np.count_nonzero(nuevo)
        if cambio < 1e-4:
            break
    return modelo, protegido


def quitar_gradiente_sin_muestras(rgb, devolver_objeto=False):
    """
    Quita el gradiente sin elegir trozos de cielo (MODELOS_GRADIENTE «sin_muestras»): con la
    foto reducida a 1/SM_REDUCCION, primero una superficie de grado SM_GRADO y después, sobre lo
    que queda, un fondo que sigue lo de tamaño SM_ESCALA del lado menor o mayor, rellenado desde
    el cielo de alrededor donde hay objeto (_sm_rellenar). Las dos capas se ajustan dejando fuera,
    vuelta a vuelta, lo que no es fondo (_sm_vueltas): estrellas, objeto y su halo. Se conserva
    el nivel medio del fondo. Con devolver_objeto, (imagen, zona protegida a la resolución
    reducida), como quitar_gradiente.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    f = SM_REDUCCION if min(h, w) >= 64 * SM_REDUCCION else 1
    peq = cv2.resize(rgb, (w // f, h // f), interpolation=cv2.INTER_AREA) if f > 1 else rgb.copy()
    peq = np.nan_to_num(peq)
    lum = peq.mean(axis=2)
    valido = lum > 0.3 * float(np.median(lum))          # sin el borde negro que deja el alineado
    if np.count_nonzero(valido) < 1000:
        return (rgb, None) if devolver_objeto else rgb
    radio = max(2, int(round(SM_ESCALA * min(peq.shape[:2]))))
    poli, prot1 = _sm_vueltas(peq, valido, lambda fondo: _sm_ajustar_poli(peq, fondo, SM_GRADO), radio)
    plano = peq - poli
    sigma = radio / 2.0
    resto, prot2 = _sm_vueltas(plano, valido, lambda fondo: _sm_rellenar(plano, fondo, sigma), radio, ya_protegido=prot1)
    resto = cv2.GaussianBlur(resto, (0, 0), sigma)
    modelo_peq = poli + resto
    modelo = cv2.resize(modelo_peq, (w, h), interpolation=cv2.INTER_CUBIC) if f > 1 else modelo_peq
    nivel = modelo_peq[valido].mean(axis=0)
    salida = (rgb - modelo + nivel).astype(np.float32)
    return (salida, prot1 | prot2) if devolver_objeto else salida


# Color del fondo por zonas (ajuste «croma_fondo»). El modelo del gradiente sigue el brillo del
# cielo a la escala de su rejilla y, con el polinomio, solo lo muy grande, así que deja manchas de
# color más pequeñas: zonas verdosas o rojizas de la contaminación lumínica, que la neutralización
# final (un solo desplazamiento para toda la foto) no puede quitar. corregir_croma_fondo mide en
# una rejilla más fina solo el COLOR del cielo (cada canal menos la media de los tres) y resta lo que
# se aparta del color medio del cielo. La corrección suma cero entre los tres canales: el brillo
# no cambia, solo el tono, y sobre el objeto se resta lo mismo que en el cielo de alrededor, así
# que su color propio se queda. Es la idea de «polinomio + croma» de la charla de la AVA del
# 18-dic-2026 (modelos 6 y 12 de la tabla de los 15 modelos para B33).
#
# Va apagado de serie. Nuestro gradiente ya se quita canal a canal, así que el color a la escala de
# su rejilla ya sale corregido, y lo que queda más fino es casi siempre nebulosa débil: el color la
# ve antes que el brillo (el Hα sube el rojo y apenas la media de los tres) y no llega a objeto.
# Medido el 19-dic-2026 con 10 FITS de la galería, a media resolución y con sus ajustes guardados
# (irregularidad = dispersión del color a*b* de las celdas de cielo en la foto final): baja un 3-25 %
# (Triángulo 1,06 → 0,80, Hélice 1,70 → 1,34, Doble Cúmulo 2,00 → 1,88), casi sin verse; y la
# nebulosa débil pierde color: saturación del objeto -8 % en el Mago (su halo morado) y -12 % en el
# Velo. Con todas las celdas de cielo como muestra era peor (Mago -15 %, Velo -22 %) y en la Trompa,
# campo lleno de nebulosa, el rojo pasaba a morado: por eso solo el cielo más oscuro (CROMA_OSCURAS)
# y solo con el modelo de rejilla.
CROMA_FONDO = False         # de serie apagado: ver las medidas en corregir_croma_fondo
CROMA_REJILLA = 24         # celdas por lado: la mitad que una celda del gradiente con estrellas
CROMA_K = 3.0               # sigmas desde los que el color de una celda de cielo no es de cielo (nebulosa débil)
CROMA_OSCURAS = 50          # percentil del brillo de las celdas de cielo hasta el que dan muestra
CROMA_OBJETO = 0.25         # fracción de la celda en la zona de objeto desde la que no es cielo


def corregir_croma_fondo(rgb, rejilla=CROMA_REJILLA, devolver_modelo=False):
    """
    rgb: (H, W, 3) float lineal, ya sin gradiente. Quita las manchas de color del fondo
    (ver CROMA_REJILLA): por cada celda de cielo de una rejilla de `rejilla` celdas, el color
    (canal menos la media de los tres) menos el color medio del cielo; las celdas de objeto
    (_zona_objeto) y las que tienen un color muy distinto del cielo de alrededor (una
    nebulosa débil que no llega a objeto: más de CROMA_K sigmas sobre una superficie de 2º
    grado del color) no dan muestras y se rellenan desde las vecinas. Se suaviza a una celda,
    se lleva a resolución completa y se resta. Con devolver_modelo, (imagen, modelo (H, W, 3)
    restado, fracción de celdas que dieron muestra).
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    nada = (rgb, None, 0.0) if devolver_modelo else rgb
    if min(h, w) < 4 * rejilla:
        return nada
    malla, valida, ruido, __ = _malla_gradiente(rgb, rejilla)
    if np.count_nonzero(valida) < 10:
        return nada
    zona = _zona_objeto(rgb, {})
    objeto = np.zeros((rejilla, rejilla), dtype=bool)
    if zona is not None:
        objeto = cv2.resize(zona.astype(np.float32), (rejilla, rejilla), interpolation=cv2.INTER_AREA) > CROMA_OBJETO
    croma = (malla - malla.mean(axis=2, keepdims=True)).astype(np.float64)
    cielo = valida & ~objeto
    # Solo el cielo más oscuro: la nebulosa débil que no llega a objeto se ve antes en el color que
    # en el brillo (en una cámara de color el Hα sube el rojo y apenas la media de los tres), y con
    # cualquier celda de cielo como muestra se restaba su color (Trompa, Mago y Velo, 19-dic-2026)
    if np.count_nonzero(cielo) >= 20:
        L = malla.mean(axis=2)
        cielo &= L <= np.percentile(L[cielo], CROMA_OSCURAS)
    if np.count_nonzero(cielo) < 10:
        return nada
    # Ruido del color de una celda: la mediana de 16 × 16 píxeles de la imagen reducida
    ruido_celda = 1.2533 * float(ruido) / 16.0
    base = _base_superficie(rejilla)
    muestras = cielo.copy()
    for __ in range(6):
        resid = np.zeros((rejilla, rejilla), dtype=np.float64)
        for k in range(3):
            resid += (croma[..., k] - _superficie_2(croma[..., k], muestras, base)) ** 2
        resid = np.sqrt(resid)
        sigma = max(1.4826 * float(np.median(resid[muestras])), ruido_celda) + 1e-9
        nuevo = cielo & (resid <= CROMA_K * sigma)
        if np.count_nonzero(nuevo) < 10 or np.array_equal(nuevo, muestras):
            break
        muestras = nuevo
    medio = np.median(croma[muestras], axis=0)
    desvio = np.where(muestras[..., None], croma - medio, np.nan).astype(np.float32)
    desvio = _rellenar_huecos(desvio)
    desvio = cv2.GaussianBlur(desvio, (0, 0), 1.0, borderType=cv2.BORDER_REFLECT_101)
    modelo = cv2.resize(desvio, (w, h), interpolation=cv2.INTER_CUBIC)
    modelo -= modelo.mean(axis=2, keepdims=True)        # que sume cero: el brillo no se toca
    salida = (rgb - modelo).astype(np.float32)
    return (salida, modelo, float(muestras.mean())) if devolver_modelo else salida


def aplanar_fondo(rgb, escala=0.16):
    """
    Aplanado local del fondo (espacio lineal): elimina las sombras de polvo del
    sensor, el viñeteo y restos de gradiente que el polinomio no recoge, sin
    necesitar flats. Modelo de fondo = mediana a gran escala de la imagen con
    estrellas y objeto enmascarados; se resta conservando el nivel medio.
    `escala` es la fracción del lado de la imagen que define el tamaño de la
    mediana: todo lo más pequeño que eso se considera fondo. Con 0,16 sobre
    3008 px son ~480 px: las sombras de polvo (100-250 px) desaparecen y las
    galaxias y nebulosas de tamaño medio se conservan. Nebulosas que llenan el
    campo pierden brillo difuso: para ellas, desactivarlo.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    # Trabajar a 1/4 de resolución: sobra para un fondo de gran escala
    factor = 4
    peq = cv2.resize(rgb, (max(32, w // factor), max(32, h // factor)), interpolation=cv2.INTER_AREA)
    lum = peq.mean(axis=2)
    med = float(np.median(lum))
    mad = float(np.median(np.abs(lum - med))) * 1.4826 + 1e-6
    fondo_ok = (lum < med + 2.5 * mad) & (lum > 0.3 * med)   # ni estrellas/objeto ni bordes negros

    # Mediana por bloques de tamaño `escala` (solo con píxeles de fondo), luego
    # suavizado e interpolación: el modelo de fondo no contiene nada más pequeño
    # que un bloque.
    lado = max(8, int(escala * peq.shape[1]))
    nb_y, nb_x = max(2, peq.shape[0] // lado), max(2, peq.shape[1] // lado)
    modelo = np.zeros((nb_y, nb_x, 3), dtype=np.float32)
    for j in range(nb_y):
        for i in range(nb_x):
            y0, y1 = j * peq.shape[0] // nb_y, (j + 1) * peq.shape[0] // nb_y
            x0, x1 = i * peq.shape[1] // nb_x, (i + 1) * peq.shape[1] // nb_x
            celda = peq[y0:y1, x0:x1].reshape(-1, 3)
            ok = fondo_ok[y0:y1, x0:x1].ravel()
            modelo[j, i] = np.median(celda[ok], axis=0) if ok.sum() > 20 else np.nan
    # Rellenar celdas sin fondo (objeto grande) con la media de las válidas
    for c in range(3):
        m = modelo[..., c]
        if np.isnan(m).any():
            m[np.isnan(m)] = np.nanmean(m)
    fondo = cv2.resize(modelo, (peq.shape[1], peq.shape[0]), interpolation=cv2.INTER_CUBIC)
    fondo = cv2.GaussianBlur(fondo, (0, 0), lado / 3.0)
    fondo_grande = cv2.resize(fondo, (w, h), interpolation=cv2.INTER_LINEAR)
    nivel = fondo_grande.reshape(-1, 3).mean(axis=0)
    return rgb - fondo_grande + nivel


# ─────────────────────────────────────────────────────────────────────────────
#  1b. Calibración de color con las estrellas (espacio lineal)
# ─────────────────────────────────────────────────────────────────────────────
#
# Igualar el cielo multiplicando cada canal (neutralizar_fondo, lo que se hacía
# hasta oct-2026) deja el fondo gris, pero ese mismo factor se lo lleva la luz
# de los objetos: su color acaba dependiendo del color del cielo. Con el cielo
# anaranjado de ciudad la estrella media salía un 5-14 % magenta, y con el
# azulado del crepúsculo un 20 % amarilla (M13 del 24-sep-2026). La luz del
# cielo se SUMA a la del objeto: lo correcto es restarla, y equilibrar los
# canales con algo cuyo color se conoce. Aquí, las estrellas del campo: la
# estrella mediana se deja blanca (como el balance de luz de día, porque la
# estrella típica se parece al Sol). Medido en cuatro campos distintos, las
# ganancias salen casi iguales (R x1,3-1,5 y B x1,6-1,9 con la Saturn-C): son
# sobre todo la respuesta del sensor, más la extinción de esa noche.
#
# Y el cielo que se resta es el de las zonas MÁS OSCURAS de la foto, no la
# mediana de cada canal (lo que se hacía hasta dic-2026). Con la mediana, el
# píxel típico queda gris por decreto: si una nebulosidad débil llena medio
# campo, su color se resta con el cielo y el objeto parece recortado sobre un
# fondo sin color (la del Mago del 26-nov-2026). Donde la foto es más oscura es
# donde menos objeto hay: ese es el gris, y lo demás conserva el color que tenga
# por encima de él. En un campo sin nebulosidad las dos referencias coinciden
# (M13, Triángulo: 0,1 ADU de diferencia entre canales).

MIN_ESTRELLAS_COLOR = 25
LADO_MEDIDA_COLOR = 1600        # el color se mide con la imagen reducida a este lado como mucho


def balance_estrellas(imagen, zona=None):
    """
    Balance de color medido en las estrellas: {"r", "b", "n"} con las ganancias
    de rojo y azul (respecto al verde) que dejan blanca la estrella mediana de
    las `n` medidas, o None si no hay bastantes (campo vacío, de día, imagen sin
    color...). imagen: cubo (3, H, W) o (H, W, 3) lineal, a ser posible el campo
    completo y no el recorte de zoom (más estrellas, y el mismo color con
    cualquier zoom); zona: (x0, y0, ancho, alto) cubierta por todas las fotos.

    Fotometría de apertura con el fondo local (un anillo) restado en cada canal,
    así no dependen del cielo ni de su gradiente; solo estrellas aisladas, bien
    por encima del ruido y sin saturar.
    """
    imagen = np.asarray(imagen)
    if imagen.ndim != 3:
        return None
    canales_primero = imagen.shape[0] == 3 and imagen.shape[-1] != 3
    planos = [imagen[c] if canales_primero else imagen[..., c] for c in range(3)]
    if zona:
        x0, y0, ancho, alto = [int(v) for v in zona]
        planos = [p[y0:y0 + alto, x0:x0 + ancho] for p in planos]
    h, w = planos[0].shape
    f = max(1, int(math.ceil(max(h, w) / float(LADO_MEDIDA_COLOR))))
    if f > 1:
        planos = [cv2.resize(np.ascontiguousarray(p, dtype=np.float32), (w // f, h // f), interpolation=cv2.INTER_AREA)
                  for p in planos]
    rgb = np.stack([np.asarray(p, dtype=np.float32) for p in planos], axis=2)
    h, w = rgb.shape[:2]
    r_ap, r_in, r_out = 5, 9, 13
    if min(h, w) < 8 * r_out:
        return None

    lum = cv2.GaussianBlur(rgb.mean(axis=2), (0, 0), 1.5)
    fondo = cv2.medianBlur(cv2.resize(lum, (max(8, w // 4), max(8, h // 4)), interpolation=cv2.INTER_AREA), 5)
    lum -= cv2.resize(cv2.GaussianBlur(fondo, (0, 0), 8), (w, h), interpolation=cv2.INTER_LINEAR)
    sigma = float(np.median(np.abs(lum[::4, ::4]))) * 1.4826
    if sigma <= 0:
        return None
    picos = (lum == cv2.dilate(lum, np.ones((2 * r_out + 1, 2 * r_out + 1), np.uint8))) & (lum > 25.0 * sigma)
    picos[:r_out] = picos[-r_out:] = False
    picos[:, :r_out] = picos[:, -r_out:] = False
    ys, xs = np.nonzero(picos)
    saturado = 0.7 * float(rgb.max())
    yy, xx = np.mgrid[-r_out:r_out + 1, -r_out:r_out + 1]
    radio = np.hypot(xx, yy)
    apertura, anillo = radio <= r_ap, (radio >= r_in) & (radio <= r_out)
    flujos = []
    for i in np.argsort(-lum[ys, xs])[:3000]:
        x, y = int(xs[i]), int(ys[i])
        trozo = rgb[y - r_out:y + r_out + 1, x - r_out:x + r_out + 1]
        if trozo.max() > saturado:
            continue
        flujo = trozo[apertura].sum(axis=0) - np.median(trozo[anillo], axis=0) * apertura.sum()
        if flujo.min() > 0:
            flujos.append(flujo)
    if len(flujos) < MIN_ESTRELLAS_COLOR:
        return None
    flujos = np.array(flujos)
    r = 1.0 / float(np.median(flujos[:, 0] / flujos[:, 1]))
    b = 1.0 / float(np.median(flujos[:, 2] / flujos[:, 1]))
    if not (0.25 <= r <= 4.0 and 0.25 <= b <= 4.0):
        return None
    return {"r": r, "b": b, "n": len(flujos)}


CIELO_OSCURO_REJILLA = 24       # celdas por lado en las que se busca el cielo más oscuro
CIELO_OSCURO_CELDA = 16         # píxeles por lado de cada celda, con la imagen ya reducida
CIELO_OSCURO_FRACCION = 0.25    # parte de las celdas, las más oscuras, que fijan el punto neutro


def cielo_oscuro(rgb, ganancias=None):
    """
    Nivel de cada canal (R, G, B) en las zonas más oscuras de la imagen: el cielo
    con menos objeto encima, que es el punto neutro del color. None si la imagen
    es demasiado pequeña o casi toda borde negro.

    rgb: (H, W, 3), lineal o ya estirada. ganancias: las de cada canal (el
    balance de las estrellas) cuando aún no se han aplicado, para ordenar las
    zonas por el brillo que tendrán una vez equilibradas.

    Mediana de cada canal por celdas (las estrellas no cuentan), el brillo de las
    celdas alisado con sus vecinas (una sombra de polvo suelta no decide) y, de
    las CIELO_OSCURO_FRACCION más oscuras, la mediana: zonas enteras de cielo y
    no el píxel más negro, que sería ruido.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    n, c = CIELO_OSCURO_REJILLA, CIELO_OSCURO_CELDA
    if rgb.ndim != 3 or min(rgb.shape[:2]) < 2 * n:
        return None
    peq = cv2.resize(rgb, (n * c, n * c), interpolation=cv2.INTER_AREA)
    celdas = peq.reshape(n, c, n, c, 3).transpose(0, 2, 1, 3, 4).reshape(n, n, c * c, 3)
    lum = celdas.mean(axis=3)
    med = float(np.median(lum))
    # Los bordes negros de un apilado girado o los huecos de un mosaico no son cielo
    dentro = lum > 0.3 * med if med > 0 else np.ones(lum.shape, dtype=bool)
    valida = dentro.mean(axis=2) >= 0.5
    if np.count_nonzero(valida) < 16:
        return None
    malla = np.nanmedian(np.where(dentro[valida][..., None], celdas[valida], np.nan), axis=1)
    brillo = malla.mean(axis=1) if ganancias is None else (malla * np.asarray(ganancias, dtype=np.float32)).mean(axis=1)
    mapa = np.full((n, n), float(np.median(brillo)), dtype=np.float32)
    mapa[valida] = brillo
    brillo = cv2.medianBlur(mapa, 3)[valida]
    oscuras = brillo <= np.percentile(brillo, 100.0 * CIELO_OSCURO_FRACCION)
    return np.median(malla[oscuras], axis=0).astype(np.float32)


def neutralizar_fondo(rgb):
    """
    Deja gris el cielo más oscuro (cielo_oscuro) multiplicando cada canal. Es lo
    que iguala el fondo cuando no hay balance de las estrellas (campo sin
    estrellas bastantes); con él, calibrar_color ya lo ha dejado igualado y aquí
    no cambia nada. rgb: (H, W, 3) lineal. Devuelve float32.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    cielo = cielo_oscuro(rgb)
    if cielo is None:
        cielo = np.array([np.median(rgb[..., c]) for c in range(3)], dtype=np.float32)
    if np.any(cielo <= 0):
        return rgb
    return rgb * (cielo.mean() / cielo).reshape(1, 1, 3)


def calibrar_color(rgb, balance):
    """
    rgb: (H, W, 3) float lineal (ya sin gradiente). Resta a cada canal su cielo
    (el de las zonas más oscuras, cielo_oscuro), le aplica la ganancia de
    `balance` (balance_estrellas) y devuelve los tres con ese cielo gris, al
    nivel medio que tenía el fondo. Sin balance la imagen vuelve intacta y el
    fondo lo iguala el estirado multiplicando (neutralizar_fondo).
    No modifica `rgb`.
    """
    if not balance:
        return rgb
    rgb = np.asarray(rgb, dtype=np.float32)
    cielo = np.array([np.median(rgb[::4, ::4, c]) for c in range(3)], dtype=np.float32)
    ganancias = np.array([balance["r"], 1.0, balance["b"]], dtype=np.float32)
    # El nivel del fondo es el brillo del cielo ya equilibrado, llevado a la escala que tenía la imagen
    nivel = float(cielo.mean())
    equilibrado = float((cielo * ganancias).mean())
    if nivel > 0 and equilibrado > 0:
        ganancias *= nivel / equilibrado
    oscuro = cielo_oscuro(rgb, ganancias)
    out = rgb - (cielo if oscuro is None else oscuro).reshape(1, 1, 3)
    out *= ganancias.reshape(1, 1, 3)
    out += nivel
    return out


# ─────────────────────────────────────────────────────────────────────────────
#  2. Ruido (espacio lineal, antes de estirar)
# ─────────────────────────────────────────────────────────────────────────────
#
# El ruido de un apilado en color no es grano fino: el debayer y el alineado lo
# dejan en manchas de 2 a 8 px. Un filtro de parecidos (medias no locales, el
# que había hasta oct-2026, aplicado tras el estirado) toma esas manchas por
# detalle: quitaba el grano, dejaba el cielo en mesetas con huecos oscuros,
# borraba las estrellas débiles y recortaba el halo de los objetos en un
# contorno duro. Aquí la imagen se separa en escalas (diferencias de suavizados
# sucesivos, como una transformada à trous) y en cada escala un coeficiente se
# conserva en la medida en que la energía de su entorno supera la del ruido
# (filtro de Wiener local). No hay umbral duro ni máscara de estrellas: lo que
# destaca pasa entero, lo que no se distingue del ruido se atenúa, y los
# gradientes suaves (el residuo) no se tocan.
#
#   - Se hace en lineal porque ahí el ruido es gaussiano y casi uniforme; tras
#     el estirado el del cielo queda mucho más amplificado que el del objeto.
#     Donde hay objeto el ruido de fotones crece con la raíz del nivel, y el
#     umbral sube con él.
#   - El ruido de cada escala no se puede medir en la luminancia: en un campo
#     de la Vía Láctea la dispersión a 4-16 px son estrellas débiles, no ruido.
#     Se mide en los planos de color (canal - luminancia), donde las estrellas
#     casi se cancelan; con canales independientes var(L) = suma var(C) / 6.
#   - El color se limpia más fuerte que la luminancia. Donde la luminancia
#     tiene estructura (estrellas, bordes) el color la sigue: se conserva la
#     parte del color proporcional a la luminancia (beta * wL, con beta medido
#     en el entorno), así las estrellas débiles no pierden el color. El resto
#     del color pasa entero solo donde la estructura es extensa (nebulosa,
#     cúmulo denso), no junto a una estrella suelta. Hasta nov-2026 pasaba
#     entero junto a cualquier estrella, con su ruido: la huella de una
#     estrella en las escalas de 4 a 16 px llega a 16-24 px de ella, y la
#     saturación convertía ese disco de ruido en manchas oscuras de color
#     alrededor de cada estrella (Hélice del 13-nov-2026).
#   - En el cielo no hay detalles oscuros: un hueco de la luminancia solo se
#     conserva si tiene algo brillante al lado (ver ganancia_huecos).

# Dos pasadas de caja de ancho n suavizan como una gaussiana de ~0,41 n px, y
# cuestan lo mismo con cualquier n: escalas de 1, 2, 4, 8 y 16 px
ANCHOS_ESCALA = (3, 5, 9, 19, 39)
ANCHOS_ENERGIA = (3, 5)                 # entorno de la energía en las escalas finas; en las demás, a resolución reducida
REDUCCION_ESCALA = (1, 1, 2, 4, 8)
PESO_LUMINANCIA = (1.0, 1.0, 0.9, 0.7, 0.0)     # la escala de 16 px de la luminancia no se toca: ahí ya es cielo real
RAZON_RUIDO_MAX = 0.7                   # el ruido de una escala no pasa de 0,7 veces el de la anterior: lo demás es señal
# Vecindario (a la resolución de cada escala) donde se busca el entorno con menos energía
# para la guía extensa del color: con 9 una estrella suelta deja de contar igual que sin
# guía, y la Pacman y M 57 conservan el color de la nebulosa (con 3 y 5 volvían los huecos)
NUCLEO_GUIA_EXTENSA = np.ones((9, 9), np.uint8)
# Un hueco de la luminancia cuya energía pasa de estas veces el umbral del ruido no es ruido
HUECO_HONDO = 3.0


def _caja2(img, n):
    return cv2.blur(cv2.blur(img, (n, n), borderType=cv2.BORDER_REFLECT), (n, n), borderType=cv2.BORDER_REFLECT)


def _sigma_mad(w, paso=3):
    v = w[::paso, ::paso]
    return float(np.median(np.abs(v - np.median(v)))) * 1.4826


def reducir_ruido(rgb, fuerza, progreso=None):
    """
    rgb: (H, W, 3) float lineal (ADU), antes de estirar. fuerza 0..1: con 0,15 se
    queda algo de grano y con 0,4 o más se quita todo lo que no destaca del
    ruido; a partir de ahí solo sube el umbral (de 1 a 2,5 sigmas). El ruido se
    mide en la propia imagen, así que se adapta solo al número de fotos y a la
    resolución. progreso(fraccion): opcional. Devuelve float32 (H, W, 3) lineal.
    """
    fuerza = float(np.clip(fuerza, 0, 1))
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    if fuerza <= 0 or min(h, w) < 64:
        return rgb
    k = 1.0 + 1.5 * fuerza
    cantidad = min(1.0, 0.6 + fuerza)
    k_color = 1.5 * k + 0.5
    cantidad_color = min(1.0, 0.7 + fuerza)

    def tam(f):
        return (max(8, w // f), max(8, h // f)) if f > 1 else (w, h)

    cL = (rgb[..., 0] + rgb[..., 1] + rgb[..., 2]) * np.float32(1.0 / 3.0)
    cR = rgb[..., 0] - cL
    cB = rgb[..., 2] - cL
    # Nivel local respecto al cielo (de la imagen a 1/8): la varianza del ruido de fotones va con él
    peq = cv2.GaussianBlur(cv2.resize(cL, tam(8), interpolation=cv2.INTER_AREA), (0, 0), 2.0, borderType=cv2.BORDER_REFLECT)
    cielo = float(np.median(peq))
    nivel = {8: np.clip(peq / cielo, 1.0, 25.0) if cielo > 0 else np.ones_like(peq)}
    for f in (1, 2, 4):
        nivel[f] = cv2.resize(nivel[8], tam(f), interpolation=cv2.INTER_LINEAR)

    def energia(cuadrados, j, ancha=False):
        """Media local de los cuadrados de los coeficientes, a la resolución de la escala."""
        f = REDUCCION_ESCALA[j]
        if f > 1:
            return _caja2(cv2.resize(cuadrados, tam(f), interpolation=cv2.INTER_AREA), 5 if ancha else 3)
        return _caja2(cuadrados, 2 * ANCHOS_ENERGIA[j] + 1 if ancha else ANCHOS_ENERGIA[j])

    def ganancia_de(e, j, sig, umbral):
        """
        Wiener local, a la resolución de la escala: 1 donde la energía del entorno
        `e` supera de largo la del ruido (umbral² sigma² por el nivel local), 0
        donde es solo ruido.
        """
        r = nivel[REDUCCION_ESCALA[j]] / np.maximum(e, 1e-20)
        r *= -((umbral * sig) ** 2)
        r += 1.0
        return np.clip(r, 0.0, 1.0, out=r)

    def ganancia(wj, j, sig, umbral):
        return ganancia_de(energia(cv2.multiply(wj, wj), j), j, sig, umbral)

    def ganancia_huecos(wj, j, sig, umbral, g):
        """
        Ganancia de los coeficientes NEGATIVOS de la luminancia. En el cielo no hay
        detalles oscuros: un hueco es el borde de algo brillante (el anillo
        negativo de una estrella, que hay que conservar o el fondo subiría) o es
        ruido, y un hueco de ruido que se salva queda como una mancha negra en un
        cielo ya liso. Se conserva solo si además hay energía POSITIVA en un
        entorno más ancho (x2: la mitad de la de un ruido simétrico). Sobre un
        objeto (nivel por encima del cielo) los huecos son bandas de polvo y vale
        la ganancia normal.

        Un hueco HONDO (su propia energía, HUECO_HONDO veces el umbral) se conserva
        aunque no tenga nada brillante en ese entorno: es el final del anillo
        negativo de una estrella muy brillante, que llega más lejos que el entorno
        donde se busca su luz (el ancho de la caja de la escala: 18 px en la de
        8 px, frente a 16). El anillo y el entorno son cuadrados, como las cajas, y
        al quitar solo ese final la estrella quedaba dentro de un marco cuadrado más
        claro que el estirado sacaba a la vista (mosaico del 19-nov-2026: estrella
        de 68 000 ADU, marco a 24 px del centro). Un hueco de ruido no llega a esa
        energía en todo un entorno, así que el cielo queda igual de liso.
        """
        f = REDUCCION_ESCALA[j]
        r = nivel[f] / np.maximum(energia(np.square(np.maximum(wj, 0)), j, ancha=True) * 2.0, 1e-20)
        r *= -((umbral * sig) ** 2)
        r += 1.0
        np.clip(r, 0.0, 1.0, out=r)
        np.maximum(r, ganancia_de(energia(np.square(np.minimum(wj, 0)), j), j, sig, HUECO_HONDO * umbral), out=r)
        np.minimum(r, g, out=r)
        sobre_objeto = np.clip((nivel[f] - 1.05) * 4.0, 0.0, 1.0)
        r += sobre_objeto * (g - r)
        return r

    def sumar(salida, wj, ganancia, cuanto, huecos=None):
        """salida += wj * (1 - cuanto * (1 - ganancia)); `ganancia` se pisa. `huecos`: la de los coeficientes negativos."""
        if ganancia.shape != wj.shape:
            ganancia = cv2.resize(ganancia, (w, h), interpolation=cv2.INTER_LINEAR)
        if huecos is not None:
            if huecos.shape != wj.shape:
                huecos = cv2.resize(huecos, (w, h), interpolation=cv2.INTER_LINEAR)
            np.copyto(ganancia, huecos, where=wj < 0)
        ganancia *= cuanto
        ganancia += 1.0 - cuanto
        ganancia *= wj
        salida += ganancia

    oL, oR, oB = np.zeros_like(cL), np.zeros_like(cL), np.zeros_like(cL)
    anterior = None
    for j, n in enumerate(ANCHOS_ESCALA):
        sL, sR, sB = _caja2(cL, n), _caja2(cR, n), _caja2(cB, n)
        wL, wR, wB = cL - sL, cR - sR, cB - sB
        cL, cR, cB = sL, sR, sB
        # Ruido de la escala: R-L, G-L (= -(R-L) - (B-L)) y B-L, y de ellos el de la luminancia
        sig_r, sig_g, sig_b = _sigma_mad(wR), _sigma_mad(wR[::3, ::3] + wB[::3, ::3], 1), _sigma_mad(wB)
        sig_l = math.sqrt((sig_r ** 2 + sig_g ** 2 + sig_b ** 2) / 6.0)
        sig_l_directo = _sigma_mad(wL)
        if sig_l < 0.3 * sig_l_directo:
            sig_l = sig_l_directo            # imagen sin color (gris): no hay planos de color donde medir
        if anterior is not None:
            sig_l, sig_r, sig_b = (min(s, RAZON_RUIDO_MAX * a) for s, a in zip((sig_l, sig_r, sig_b), anterior))
        anterior = (sig_l, sig_r, sig_b)

        energia_L = energia(cv2.multiply(wL, wL), j)
        guia = ganancia_de(energia_L, j, sig_l, 1.5)      # dónde tiene estructura la luminancia
        if PESO_LUMINANCIA[j] > 0:
            umbral = k * PESO_LUMINANCIA[j]
            g = ganancia_de(energia_L, j, sig_l, umbral)
            sumar(oL, wL, g, cantidad, huecos=ganancia_huecos(wL, j, sig_l, umbral, g))
        else:
            oL += wL
        # La guía con la energía más baja de los entornos vecinos: una estrella suelta no
        # la sube (algún vecino ya no la ve) y una nebulosa o un cúmulo denso sí
        guia_extensa = ganancia_de(cv2.erode(energia_L, NUCLEO_GUIA_EXTENSA), j, sig_l, 1.5)
        for wC, oC, sig in ((wR, oR, sig_r), (wB, oB, sig_b)):
            g = ganancia(wC, j, sig, k_color)
            np.maximum(g, guia_extensa, out=g)
            # Donde hay estructura de luminancia el color la sigue: beta = <wC wL> / <wL²>
            # en el entorno es el color de esa estructura (el de una estrella rojiza es
            # proporcional a su luz) y el ruido de color, que no se parece a la luminancia,
            # no entra. El resto del color (wC - modelo) pasa según su propia ganancia o,
            # dentro de una nebulosa, según la guía extensa, como antes de nov-2026.
            modelo = energia(cv2.multiply(wC, wL), j)
            modelo /= np.maximum(energia_L, 1e-20)
            np.clip(modelo, -1.0, 2.0, out=modelo)
            modelo *= guia
            if modelo.shape != wL.shape:
                modelo = cv2.resize(modelo, (w, h), interpolation=cv2.INTER_LINEAR)
            modelo *= wL
            sumar(oC, wC - modelo, g, cantidad_color)
            oC += modelo
        log.debug("ruido escala %d: sigma L %.3f, R-L %.3f, B-L %.3f", j + 1, sig_l, sig_r, sig_b)
        if progreso:
            try:
                progreso((j + 1) / len(ANCHOS_ESCALA))
            except Exception:
                pass
    oL += cL
    oR += cR
    oB += cB
    out = np.empty_like(rgb)
    out[..., 0] = oL + oR
    out[..., 1] = oL - oR - oB
    out[..., 2] = oL + oB
    return out


def suavizar_fondo_sin_estrellas(rgb, fuerza, escala_imagen=1.0, sigma_px=128.0, con_estrellas=False):
    """
    rgb: (H, W, 3) float lineal (ADU), ya con el ruido reducido. Para la imagen SIN
    estrellas (estrellas_aparte.py): al quitarlas aparece un moteado de gran
    escala (manchas de color y huecos oscuros de 50-100 px, medido en la Pacman
    el 24-oct-2026) que en la foto normal queda tapado por el campo de estrellas
    y que reducir_ruido, que llega a 16 px, no toca. Dos cosas, solo donde no
    hay señal (el peso cae con (L - cielo)/sigma, así una nebulosa conserva su
    color y su forma):
      - el COLOR (cada canal respecto a la luminancia) se suaviza con una
        gaussiana de SIGMA_COLOR_SIN_ESTRELLAS píxeles: se va el moteado de color y
        lo que es mayor (la bruma débil de una nebulosa) conserva el suyo;
      - los HUECOS de la luminancia (lo que queda por debajo de su media a gran
        escala) se rellenan: un hueco poco profundo es ruido o una sombra de
        polvo; lo que sobresale (nebulosidad débil) se deja. Los huecos hondos
        (más de PROFUNDIDAD_RUIDO sigmas de la propia escala) son nebulosas
        oscuras y se respetan: sin ese límite se borraban las de la Trompa de
        Elefante (IC 1396, 13-nov-2026).
    fuerza 0..1 (la de la reducción de ruido): a partir de FUERZA_CIELO_PLENA
    el cielo se limpia del todo; la fuerza solo gradúa el grano fino.
    con_estrellas: para la foto normal. Solo los huecos (el color de cada
    estrella no se puede promediar con el del cielo) y solo a la escala
    intermedia, donde está el moteado: a la grande, que sin estrellas se lleva
    las sombras de polvo, están también las nebulosas oscuras.
    """
    fuerza = float(np.clip(fuerza, 0, 1))
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    if fuerza <= 0 or min(h, w) < 64:
        return rgb
    fuerza = min(1.0, fuerza / FUERZA_CIELO_PLENA)
    L = rgb.mean(axis=2)
    m, sigma = estadistica_fondo(L)
    if sigma <= 0:
        return rgb
    s = max(2.0, sigma_px * float(escala_imagen))
    pw, ph = max(16, w // 4), max(16, h // 4)

    # Lo que es cielo (1) y lo que es objeto (0), para medir el fondo de referencia sin el
    # objeto: con una media normal, la luz y el color de la nebulosa entraban en la media
    # de su alrededor, el cielo cercano quedaba «por debajo» y se rellenaba hacia arriba y
    # hacia su color, y entre ese resplandor y el borde de la nebulosa, que no se toca, se
    # veía una sombra (M 27, 25-oct-2026: +6 % a 120 px con ruido 0,65, más con más ruido)
    s_cielo = np.clip((L - m) / (CIELO_SIGMAS * sigma), 0.0, None)
    cielo = np.exp(-s_cielo * s_cielo).astype(np.float32)

    def gran_escala(img, sigma_px=s):
        # A 1/4 de resolución: la gaussiana grande sale 16 veces más barata y a esta escala no hay detalle fino.
        # Media pesada por `cielo`; donde no hay cielo cerca (dentro de un objeto grande), la media normal.
        def borrosa(x):
            peq = cv2.resize(x, (pw, ph), interpolation=cv2.INTER_AREA)
            return cv2.GaussianBlur(peq, (0, 0), sigma_px / 4.0, borderType=cv2.BORDER_REFLECT)
        num = borrosa(img * (cielo if img.ndim == 2 else cielo[..., None]))
        den, normal = borrosa(cielo), borrosa(img)
        if img.ndim == 3:
            den = den[..., None]
        f = np.clip(den / 0.05, 0.0, 1.0)
        peq = np.where(den > 1e-4, num / np.maximum(den, 1e-4), normal) * f + normal * (1.0 - f)
        return cv2.resize(peq.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)

    # Peso: 1 en el cielo, 0 a partir de unas sigmas de señal (menos sigmas cuanta más fuerza)
    umbral = (2.0 + 6.0 * (1.0 - fuerza)) * sigma
    senal = np.clip((L - m) / umbral, 0.0, None)
    peso = (fuerza * np.exp(-senal * senal)).astype(np.float32)
    # Color
    cociente = rgb / np.maximum(L, 1e-3)[..., None]
    if not con_estrellas:
        # Sin máscara de objeto, y a una escala menor que la de los huecos. Hasta el 2-dic-2026 el
        # color se alisaba a `sigma_px` (128) y con la media pesada por el cielo: el fondo quedaba
        # de un tinte uniforme y la parte débil de una nebulosa de emisión, que solo sube en el
        # rojo y menos que el ruido de un píxel (la del Mago del 26-nov: 10-20 ADU con 15 de
        # ruido), tomaba el color del cielo y desaparecía. Se probó a respetar el color donde
        # peso_objeto reconoce objeto: dentro de la máscara color, fuera ninguno, y el borde de la
        # máscara se veía como un corte de color alrededor de la nebulosa. Ahora el color de todo
        # lo débil pasa por la misma gaussiana, de SIGMA_COLOR_SIN_ESTRELLAS: quita el moteado
        # de color (manchas de 50-100 px) y lo que es mayor (la bruma de una nebulosa) se queda y
        # se funde poco a poco con el fondo. Lo brillante, píxel a píxel, conserva su color (`peso`)
        suave = gran_escala(cociente, max(2.0, SIGMA_COLOR_SIN_ESTRELLAS * float(escala_imagen)))
        cociente += (suave - cociente) * peso[..., None]
    # Huecos de la luminancia, a dos escalas: la grande (sombras de polvo, viñeteo) y
    # una intermedia (el moteado de 30-100 px que el contraste local, CLAHE, convierte
    # en celdas oscuras al guardar a resolución completa)
    L2 = L.astype(np.float32)
    es_cielo = peso[::4, ::4] > 0.5 * fuerza
    for s_hueco in ((s / 4.0,) if con_estrellas else (s / 4.0, s)):
        d = L2 - gran_escala(L2, s_hueco)
        hueco = np.minimum(d, 0.0)
        # Profundidad de la zona (no del píxel suelto), en sigmas robustas de esta escala
        # medidas en el cielo: hasta PROFUNDIDAD_RUIDO se rellena entero y desde
        # PROFUNDIDAD_REAL nada
        muestra = d[::4, ::4][es_cielo]
        if muestra.size >= 100:
            sig_h = float(np.median(np.abs(muestra - np.median(muestra)))) * 1.4826 + 1e-9
            zona = cv2.GaussianBlur(cv2.resize(d, (pw, ph), interpolation=cv2.INTER_AREA), (0, 0), 1.0)
            zona = cv2.resize(zona, (w, h), interpolation=cv2.INTER_LINEAR)
            hondo = np.clip((-zona / sig_h - PROFUNDIDAD_RUIDO) / (PROFUNDIDAD_REAL - PROFUNDIDAD_RUIDO), 0.0, 1.0)
            hueco *= 1.0 - hondo
        L2 = (L2 - hueco * peso).astype(np.float32)
    return (cociente * L2[..., None]).astype(np.float32)


# ─────────────────────────────────────────────────────────────────────────────
#  3. Estirado adaptativo multiescala (de lineal a no lineal)
# ─────────────────────────────────────────────────────────────────────────────
#
# Una curva global (STF, MTF, gamma) no puede a la vez sacar la señal débil y
# conservar lo brillante: para subir el fondo hay que llevar estrellas y
# núcleos a saturación (engordan, pierden detalle y color). Aquí el estirado no
# es una curva sino un campo de ganancia que varía por la imagen:
#
#   1. L = luminancia. B = componente de gran escala de L (fondo de cielo y
#      brillo difuso de los objetos; sin estrellas ni estructuras pequeñas).
#   2. S(B) = B estirado con una curva (gamma por defecto; asinh o la MTF,
#      función de transferencia de medios, como opción) con sombras y medios calculados de la
#      estadística robusta del fondo (mediana y MAD) y el blanco en el
#      percentil 99,8 %, como el STF clásico: así lo extenso (nebulosas) tiene
#      la misma pegada que con él.
#   3. El detalle fino (L - B) se estira con la misma familia de curva pero con
#      el blanco desplazado hacia 1.0 según `compresion`:
#          L' = S(B) + recuperacion * (S_d(L) - S_d(B))
#      compresion = 0: S_d = S, es decir, el STF clásico sobre la luminancia
#      (las estrellas saturan igual); compresion = 1: el blanco del detalle es
#      el máximo real y nada se recorta (perfil y color de las estrellas
#      intactos). Como la curva es cóncava, donde B ya es alto (núcleos,
#      cúmulos) el detalle recibe menos ganancia: esa es la parte "local".
#   4. Color: cada canal recibe la misma ganancia que la luminancia sobre lo
#      que tiene por encima del cielo, RGB' = S(m) + (RGB - m) * (L' - S(m)) /
#      (L - m), como hace el STF canal a canal; lo que rebasa 1.0 se desatura
#      hacia L' en vez de recortarse canal a canal.
#
# Parámetros ([Procesado] de config.ini, con defectos por estilo):
#   fondo_objetivo  brillo del fondo de cielo en la imagen final (0.10-0.20)
#   agresividad     0..1: cuánto se acerca el punto negro al pico del fondo
#   compresion      0..1: protección de lo brillante (0 = como el STF clásico,
#                   1 = nada se recorta)
#   recuperacion    peso del detalle fino reinyectado (1 = contraste del STF)
#   escala          tamaño en px (a resolución completa) por encima del cual una
#                   estructura se considera fondo (1024 por defecto, como MAS)
#   curva           gamma (por defecto), asinh o mtf: familia de la curva del fondo

ESCALA_FONDO_PX = 1024.0


# ─────────────────────────────────────────────────────────────────────────────
#  3b. Nitidez: deconvolución Richardson-Lucy
# ─────────────────────────────────────────────────────────────────────────────

# Tanteo del 14-oct-2026 con cuatro apilados reales (M13, Pacman, Triángulo,
# Pléyades; comparaciones/deconvolucion_2026-10-14): Richardson-Lucy por canal
# con PSF gaussiana medida en las estrellas de la propia foto, 8 iteraciones,
# baja la FWHM de 4,4 a 2,9 px y resuelve M13 en estrellas sin subir el ruido
# del cielo. Lo que NO funcionó: Wiener y la máscara de desenfoque (anillan),
# 20 iteraciones o una PSF empírica (anillo oscuro alrededor de las estrellas
# medias y brillantes). Las estrellas brillantes se dejan como están (su perfil
# no es la PSF de las medias y es donde salen los anillos) y el cielo también
# (solo amplificaría el ruido).
ITERACIONES_NITIDEZ_MAX = 12          # nitidez 1,0 = 12 iteraciones; 0,65 = las 8 del tanteo
FACTOR_PSF_NITIDEZ = 0.85             # PSF algo más estrecha que la FWHM medida (menos anillos)
UMBRAL_ESTRELLA_PROTEGIDA = 12000.0   # ADU sobre el cielo: por encima, la estrella no se toca


def _estrellas_medibles(plano, maximo=80):
    """(y, x) de hasta `maximo` estrellas brillantes sin saturar, aisladas y lejos del borde."""
    img = np.asarray(plano, dtype=np.float32)
    suav = cv2.GaussianBlur(img, (0, 0), 1.2)
    sub = suav[::8, ::8]
    fondo = float(np.median(sub))
    mad = float(np.median(np.abs(sub - fondo))) * 1.4826 + 1e-3
    dil = cv2.dilate(suav, np.ones((15, 15), np.uint8))
    cand = np.argwhere((suav == dil) & (suav - fondo > 20.0 * mad) & (img < 50000))
    h, w = img.shape
    cand = [(float(suav[y, x]), int(y), int(x)) for y, x in cand if 20 < y < h - 20 and 20 < x < w - 20]
    cand.sort(reverse=True)
    return [(y, x) for __, y, x in cand[:maximo]]


def _fwhm_momentos(p, x, y, radio=7):
    """FWHM (px) por el segundo momento de la luz alrededor de (x, y), con el fondo del borde restado (como enfoque.fwhm)."""
    y0, y1, x0, x1 = max(0, y - radio), min(p.shape[0], y + radio + 1), max(0, x - radio), min(p.shape[1], x + radio + 1)
    c = p[y0:y1, x0:x1]
    if c.size < 9:
        return float("nan")
    borde = np.concatenate([c[0], c[-1], c[:, 0], c[:, -1]])
    w = np.clip(c - float(np.median(borde)), 0, None)
    if w.sum() <= 0:
        return float("nan")
    yy, xx = np.mgrid[y0:y1, x0:x1]
    cx, cy = (xx * w).sum() / w.sum(), (yy * w).sum() / w.sum()
    s2 = (((xx - cx) ** 2 + (yy - cy) ** 2) * w).sum() / w.sum() / 2.0
    return float(2.355 * np.sqrt(max(s2, 1e-3)))


def fwhm_canales(rgb, maximo=80):
    """
    FWHM mediana (px) de cada canal, medida en las estrellas encontradas en el
    verde; NaN donde no se pueda medir. En un doblete R y B salen más anchos que
    G, y cada canal se deconvoluciona con su propia PSF.
    """
    rgb = np.asarray(rgb, dtype=np.float32)
    cand = _estrellas_medibles(rgb[..., 1], maximo)
    if len(cand) < 5:
        return [float("nan")] * 3
    salida = []
    for c in range(3):
        anchos = [_fwhm_momentos(rgb[..., c], x, y) for y, x in cand]
        anchos = [a for a in anchos if np.isfinite(a)]
        salida.append(float(np.median(anchos)) if anchos else float("nan"))
    return salida


def _mascara_nitidez(rgb, fwhm_px, escala=1.0):
    """
    Dónde se aplica la deconvolución (0..1): la señal por encima de 3 sigmas del
    cielo (fuera de ahí solo se amplificaría el ruido) menos las estrellas
    brillantes y su entorno (3 FWHM). El umbral de brillo baja con la escala:
    a media resolución el pico de una estrella queda repartido en 4 píxeles.
    """
    L = rgb.mean(axis=2)
    Ls = cv2.GaussianBlur(L, (0, 0), 1.5)
    sub = Ls[::4, ::4]
    med = float(np.median(sub))
    s = float(np.median(np.abs(sub - med))) * 1.4826 + 1e-6
    senal = np.clip((Ls - med) / (3.0 * s) - 1.0, 0, 1).astype(np.float32)   # 0 en 3 s, 1 en 6 s
    senal = cv2.dilate(senal, np.ones((5, 5), np.uint8))
    senal = cv2.GaussianBlur(senal, (0, 0), 2.0)
    pico = rgb.max(axis=2)
    umbral = UMBRAL_ESTRELLA_PROTEGIDA * float(np.sqrt(max(escala, 0.05)))
    brillantes = (pico - float(np.median(pico[::8, ::8])) > umbral).astype(np.uint8)
    r = max(3, int(round(3.0 * fwhm_px)))
    brillantes = cv2.dilate(brillantes, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    brillantes = cv2.GaussianBlur(brillantes.astype(np.float32), (0, 0), max(1.0, fwhm_px / 2.0))
    return senal * (1.0 - brillantes)


def deconvolucionar(rgb, fuerza, progreso=None, escala=1.0):
    """
    rgb: (H, W, 3) float lineal (ADU), ya sin gradiente y con el ruido reducido.
    fuerza 0..1: número de iteraciones de Richardson-Lucy (hasta ITERACIONES_NITIDEZ_MAX).
    La PSF es una gaussiana por canal con la FWHM medida en las estrellas de la
    propia imagen (× FACTOR_PSF_NITIDEZ); así se adapta sola al foco de la noche
    y a la resolución (la vista previa va a la mitad). progreso(fraccion): opcional.
    Devuelve float32 (H, W, 3) lineal.
    """
    fuerza = float(np.clip(fuerza, 0, 1))
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    iteraciones = int(round(ITERACIONES_NITIDEZ_MAX * fuerza))
    if iteraciones <= 0 or min(h, w) < 64:
        return rgb
    fwhm = fwhm_canales(rgb)
    if not all(np.isfinite(f) and f > 0 for f in fwhm):
        log.warning("nitidez: no hay estrellas que medir; no se deconvoluciona")
        return rgb
    log.debug("nitidez: %d iteraciones, FWHM R/G/B %.2f/%.2f/%.2f px", iteraciones, *fwhm)
    mascara = _mascara_nitidez(rgb, float(np.mean(fwhm)), escala)[..., None]
    salida = np.empty_like(rgb)
    paso = 0
    total = 3 * iteraciones
    for c in range(3):
        y = rgb[..., c]
        piso = float(np.percentile(y[::8, ::8], 1.0))
        y = np.clip(y - piso, 1e-3, None) + 1e-3          # RL exige datos positivos
        sigma = max(fwhm[c] * FACTOR_PSF_NITIDEZ, 1.0) / 2.355
        x = y.copy()
        for __ in range(iteraciones):
            est = cv2.GaussianBlur(x, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
            # cociente acotado: un píxel aislado de ruido no dispara la corrección
            ratio = np.clip(y / np.maximum(est, 1e-6), 0.2, 5.0)
            x *= cv2.GaussianBlur(ratio, (0, 0), sigma, borderType=cv2.BORDER_REFLECT)
            paso += 1
            if progreso:
                try:
                    progreso(paso / total)
                except Exception:
                    pass
        salida[..., c] = x + piso
    return (rgb + mascara * (salida - rgb)).astype(np.float32)


def mtf(x, mt):
    """Función de transferencia de medios (MTF): x en [0, 1], mt = balance de medios."""
    x = np.clip(np.asarray(x, dtype=np.float32), 0, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        y = (mt - 1.0) * x / ((2.0 * mt - 1.0) * x - mt)
    y = np.where(np.isfinite(y), y, 0)
    return np.clip(y, 0, 1).astype(np.float32)


def asinh_norm(x, a):
    """Estirado asinh normalizado: 0 -> 0, 1 -> 1; `a` pequeño = más agresivo en las sombras."""
    x = np.clip(np.asarray(x, dtype=np.float32), 0, 1)
    return (np.arcsinh(x / a) / np.arcsinh(1.0 / a)).astype(np.float32)


# Dónde empieza el pie suave de la curva, en fracción del camino entre las sombras y el cielo.
# Con 1.0 empieza justo en el cielo: lo que está por encima (la nebulosa) no cambia nada, y lo
# que está por debajo se comprime hacia el negro sin llegar nunca a él. Las nebulosas oscuras de
# la Trompa de Elefante (13-nov), unos 3 ADU por debajo del cielo con un ruido de 0,9, salían en
# negro puro, sin forma, y ni subiendo el brillo se veía nada dentro; con 1.0 quedan en 13-15 de
# 255 con su forma, frente a 3-10 antes, con la mediana del cielo y el percentil 99 iguales.
# Con 0.5 apenas cambiaba nada. Bajar el punto negro hasta lo más oscuro de la foto también les
# daba forma, pero apagaba la nebulosa (percentil 99 de 46 a 41)
PIE_FRACCION = 1.0


class CurvaFondo:
    """
    Curva S que lleva el fondo de cielo (mediana m) a `fondo_objetivo`, con las
    sombras en c0 = m - k*sigma (k según agresividad, como el STF clásico)
    y el blanco en 1.0. Las tres familias pasan por los mismos
    puntos pero difieren en la pendiente en el cielo (= contraste de lo débil)
    y en lo que comprimen por arriba:
      gamma (por defecto): x**gamma, la del STF antiguo pero sin recorte por
            arriba; la más suave de las tres en el cielo (pendiente ~0.23 de
            la secante) y la que más comprime lo brillante.
      asinh: logarítmica en lo brillante; ~3 veces más pendiente en el cielo.
      mtf:  la función de transferencia de medios; la más brusca (con un fondo limpio, mt ~ 0.001).
    """

    def __init__(self, m, sigma, fondo_objetivo=0.13, agresividad=0.7, tipo="gamma", blanco=1.0, fondo_curva=None):
        """
        fondo_curva: el brillo del cielo con el que se calcula la FORMA de la curva (lo que
        sube la nebulosa). Si fondo_objetivo queda por debajo, la curva lleva el cielo a
        fondo_curva y una curva de sombras (_sombras) lo baja después a fondo_objetivo sin
        tocar lo que pasa del doble del cielo: bajar el «Brillo del fondo de cielo» oscurece
        el cielo y deja la nebulosa. Antes la forma salía del propio fondo_objetivo y bajarlo
        de 0,10 a 0,02 subía la gamma de 0,8 a 1,4: toda la foto se apagaba, la nebulosa con
        ella (Alma y Corazón, 8-dic-2026; en una prueba sintética, nebulosa de 48 a 15 de 255;
        ahora a 44). Mover el punto negro hasta el cielo en vez de esto multiplicaba su ruido
        (con la gamma, el cielo ni bajaba). Subirlo por encima del estilo sigue aclarando todo
        como antes. Sin fondo_curva, la curva de siempre.
        """
        k = 4.0 - 2.5 * float(np.clip(agresividad, 0, 1))     # 0 -> 4 sigma, 1 -> 1.5 sigma
        self.c0 = max(0.0, m - k * sigma)
        # Punto blanco: con 1.0 la gamma sale muy baja (~0.2) y aplasta todo lo
        # extenso (una nebulosa a 10x el cielo se queda en 0.4). El STF clásico
        # lo ponía en el percentil 99.8 % de la imagen (gamma ~0.35) y por eso
        # las nebulosas tenían más pegada; aquí se recibe ese blanco y lo que
        # queda por encima lo comprime la rodilla del detalle, no la curva.
        self.blanco = float(min(1.0, max(blanco, m + 20.0 * sigma, self.c0 + 1e-4)))
        self.tipo = tipo if tipo in ("gamma", "asinh", "mtf") else "gamma"
        x_med = min(max((m - self.c0) / (self.blanco - self.c0), 1e-6), 1 - 1e-6)
        cielo_final = float(np.clip(fondo_objetivo, 0.02, 0.6))
        objetivo = cielo_final
        if fondo_curva is not None and float(fondo_curva) > cielo_final:
            objetivo = float(np.clip(fondo_curva, 0.02, 0.6))
        # Curva de sombras: el cielo de `objetivo` a `cielo_final`, y desde el doble del cielo nada
        self.sombra = (objetivo, cielo_final / objetivo) if objetivo > cielo_final + 1e-6 else None
        if self.tipo == "gamma":
            self.param = float(np.log(objetivo) / np.log(x_med))
        elif self.tipo == "mtf":
            # mt tal que mtf(x_med, mt) = objetivo: la MTF es involutiva en ese sentido
            self.param = float(mtf(np.float32(x_med), objetivo))
        else:
            # a por bisección en log(a): asinh_norm(x_med, a) crece al bajar a
            lo, hi = -18.0, 2.0
            for __ in range(50):
                mid = 0.5 * (lo + hi)
                if float(asinh_norm(np.float32(x_med), np.exp(mid))) > objetivo:
                    lo = mid
                else:
                    hi = mid
            self.param = float(np.exp(0.5 * (lo + hi)))
        # Pie suave (PIE_FRACCION): por debajo del cielo la curva no corta en seco a negro, se
        # acerca a él poco a poco (x -> t*exp(x/t - 1), mismo valor y misma pendiente en t). Lo
        # que cae bajo las sombras conserva su forma en vez de quedar en negro puro; el cielo y
        # lo que hay por encima no cambian
        self.pie = float(x_med * PIE_FRACCION) if PIE_FRACCION > 0 else 0.0

    def _con_pie(self, x):
        t = self.pie
        if t <= 0:
            return x
        return np.where(x < t, t * np.exp(np.minimum(x, t) / t - 1.0), x).astype(np.float32)

    def _sombras(self, y):
        """
        y -> y*rho(y): rho = q (cielo_final / cielo de la curva) hasta el cielo r, sube a 1
        con un smoothstep entre r y 2r, y 1 desde ahí. Continua con su pendiente (en r vale q
        a los dos lados) y creciente (rho no baja). Devuelve (g(y), g'(y)).
        """
        r, q = self.sombra
        u = np.clip((y - r) / r, 0.0, 1.0)
        s = u * u * (3.0 - 2.0 * u)
        rho = q + (1.0 - q) * s
        drho = np.where((y > r) & (y < 2.0 * r), (1.0 - q) * 6.0 * u * (1.0 - u) / r, 0.0)
        return (y * rho).astype(np.float32), (rho + y * drho).astype(np.float32)

    def _base(self, v):
        x = self._con_pie((np.asarray(v, dtype=np.float32) - self.c0) / (self.blanco - self.c0))
        if self.tipo == "gamma":
            return np.power(np.clip(x, 0, 1), self.param).astype(np.float32)
        return mtf(x, self.param) if self.tipo == "mtf" else asinh_norm(x, self.param)

    def __call__(self, v):
        y = self._base(v)
        return y if self.sombra is None else self._sombras(y)[0]

    def derivada(self, v):
        """Pendiente dS/dv (ganancia local de la curva) en el valor lineal v."""
        x0 = (np.asarray(v, dtype=np.float32) - self.c0) / (self.blanco - self.c0)
        pie = np.ones_like(x0) if self.pie <= 0 else np.exp(np.minimum(x0, self.pie) / self.pie - 1.0)
        x = np.clip(self._con_pie(x0), 1e-9, 1)
        if self.tipo == "gamma":
            d = self.param * np.power(x, self.param - 1.0)
        elif self.tipo == "mtf":
            mt = self.param
            d = mt * (1.0 - mt) / np.square((2.0 * mt - 1.0) * x - mt)
        else:
            a = self.param
            d = 1.0 / (np.arcsinh(1.0 / a) * np.sqrt(x * x + a * a))
        d = d * pie / (self.blanco - self.c0)
        if self.sombra is not None:
            d = d * self._sombras(self._base(v))[1]
        return d.astype(np.float32)


def fondo_curva_estilo(ajustes):
    """
    Brillo del cielo con el que se da forma a la curva del estirado: el del estilo
    (Natural 0,10, Equilibrado 0,13, Intenso 0,16). Si el deslizador «Brillo del fondo de
    cielo» queda por debajo, baja solo el cielo (ver CurvaFondo). Sin estilo conocido,
    None: la curva de siempre, con la forma del propio fondo_objetivo.
    """
    estilo = ESTILOS.get(str((ajustes or {}).get("estilo", "")).lower())
    return float(estilo["fondo_objetivo"]) if estilo else None


def estadistica_fondo(L):
    """Mediana y sigma robusto (1.4826*MAD) de la luminancia, sobre un submuestreo."""
    sub = L[::4, ::4]
    m = float(np.median(sub))
    sigma = float(np.median(np.abs(sub - m))) * 1.4826 + 1e-7
    return m, sigma


FONDO_SIGMAS_FINAS = 20.0     # hasta estas sigmas sobre el cielo, fondo_gran_escala cuantiza fino
FONDO_NIVELES_FINOS = 200     # niveles (de 256) para ese tramo: 0,125 sigmas cada uno


def fondo_gran_escala(L, m, sigma, escala_px, factor=8):
    """
    Componente de gran escala B de la luminancia: todo lo más pequeño que
    `escala_px` (en píxeles de L) queda fuera. Se trabaja a 1/factor de
    resolución con una mediana de tamaño escala_px/factor: estrellas, cúmulos,
    galaxias medianas y sus halos desaparecen del fondo (no se esparcen como
    haría un desenfoque). Para poder usar una mediana grande (OpenCV solo la
    tiene en 8 bits) el fondo se cuantiza entre m - 5 sigma y ~3 veces el cielo:
    lo que está por encima cuenta como "brillante" y la mediana lo ignora
    mientras no llene media ventana. Devuelve B (H, W) > 0.
    """
    h, w = L.shape
    pw, ph = max(16, w // factor), max(16, h // factor)
    peq = cv2.resize(L, (pw, ph), interpolation=cv2.INTER_AREA)
    lo = max(0.0, m - 5.0 * sigma)
    hi = m + max(10.0 * sigma, 2.0 * m)
    # Los 256 niveles no se reparten por igual: FONDO_NIVELES_FINOS van de lo a FONDO_SIGMAS_FINAS
    # sigmas sobre el cielo y el resto hasta hi (la mediana es la misma con cualquier escala
    # creciente). Repartidos por igual, un nivel eran ~14 ADU con un cielo de 1 800, y una bruma
    # de 2 a 10 ADU sobre el cielo entraba en el fondo de golpe, donde cruzaba medio nivel: al
    # estirar, un escalón de varios niveles que dibujaba un borde alrededor de la nebulosa (la
    # del Mago del 26-nov, 2-dic-2026)
    medio = min(hi, m + FONDO_SIGMAS_FINAS * sigma)
    finos = float(FONDO_NIVELES_FINOS) if hi - medio > 1e-9 else 255.0
    q = np.where(peq <= medio, (peq - lo) / (medio - lo) * finos,
                 finos + (peq - medio) / max(hi - medio, 1e-9) * (255.0 - finos))
    u8 = np.clip(q + 0.5, 0, 255).astype(np.uint8)
    k = int(max(3, round(escala_px / factor)))
    k = min(k, 2 * min(pw, ph) - 1) | 1          # impar (lo exige medianBlur) y acotado a la imagen reducida
    # Bordes por reflexión: la mediana de OpenCV rellena con ceros lo que queda
    # fuera de la imagen y, con una ventana tan grande, el fondo se hundía en las
    # esquinas (un arco oscuro de un cuarto de círculo tras el desenfoque).
    s = max(1.0, k / 4.0)
    borde = min(k // 2 + int(3 * s), min(pw, ph) - 1)
    u8 = cv2.copyMakeBorder(u8, borde, borde, borde, borde, cv2.BORDER_REFLECT_101)
    med = cv2.medianBlur(u8, k).astype(np.float32)
    med = np.where(med <= finos, lo + med / finos * (medio - lo),
                   medio + (med - finos) / max(255.0 - finos, 1e-9) * (hi - medio)).astype(np.float32)
    med = cv2.GaussianBlur(med, (0, 0), s, borderType=cv2.BORDER_REPLICATE)
    med = med[borde:borde + ph, borde:borde + pw]
    B = cv2.resize(med, (w, h), interpolation=cv2.INTER_LINEAR)
    return np.maximum(B, 1e-6).astype(np.float32)


def sigma_fondo(rgb):
    """Sigma del fondo de cielo tal como lo mide estirar_multiescala (luminancia neutralizada, 0..1)."""
    L = np.clip(neutralizar_fondo(np.asarray(rgb, dtype=np.float32)) / 65535.0, 0, None).mean(axis=2)
    return estadistica_fondo(L)[1]


ESCALA_SIGMA = 0.5      # el ruido del fondo que fija el punto negro se mide siempre a media resolución


def sigma_fondo_referencia(rgb, escala=1.0):
    """
    sigma_fondo medido a media resolución (ESCALA_SIGMA), venga la imagen a la escala
    que venga. El punto negro del estirado va a k sigmas del cielo, y el ruido de un
    píxel depende de la escala: a media resolución es menor, el negro queda más cerca
    del cielo y lo débil sube más. La vista previa del editor y el apilado en vivo
    trabajan a media resolución y «Guardar» a resolución completa, así que la foto
    guardada enseñaba menos nebulosa que la vista previa con los mismos ajustes
    (Nebulosa del Mago del 26-nov: sigma 0,886 veces y un 27 % menos de nebulosa a la
    vista). Con el mismo sigma en los dos casos, lo que se ve es lo que se guarda.
    """
    f = ESCALA_SIGMA / max(float(escala), 1e-6)
    if f >= 0.99:
        return sigma_fondo(rgb)
    rgb = np.asarray(rgb, dtype=np.float32)
    h, w = rgb.shape[:2]
    return sigma_fondo(cv2.resize(rgb, (max(8, int(w * f)), max(8, int(h * f))), interpolation=cv2.INTER_AREA))


COLOR_GRAN_ESCALA_PX = 16.0   # px (a resolución completa): el color de lo débil mayor que esto se estira como el fondo
GANANCIA_COLOR_SIGMAS = 2.0   # sigmas sobre el cielo a las que la ganancia del color es mitad secante del fondo, mitad cociente


def estirar_multiescala(rgb, ajustes=None, escala_imagen=1.0, progreso=None, sigma=None, devolver_curvas=False):
    """
    rgb: (H, W, 3) float lineal en ADU (0..65535), ya sin gradiente.
    escala_imagen: 0.5 si la imagen viene a media resolución (la escala de fondo
    en px se reduce en proporción). progreso(fraccion): opcional, 0..1.
    sigma: el del fondo antes de reducir el ruido (sigma_fondo); el punto negro
    va a k sigmas del cielo y, medido en la imagen ya limpia, se pegaría a él.
    Devuelve float32 (H, W, 3) en [0, 1], no lineal. Con devolver_curvas, además
    un dict con la mediana del cielo (m, en [0, 1]), sigma y la curva del detalle
    (S_detalle), con los que estirar_capa_estrellas estira las estrellas igual
    que las habría estirado esta función si siguieran en la foto.
    """
    aj = ajustes or {}
    fondo_objetivo = float(aj.get("fondo_objetivo", 0.13))
    fondo_curva = fondo_curva_estilo(aj)
    agresividad = float(aj.get("agresividad", 0.7))
    compresion = float(aj.get("compresion", 0.3))
    recuperacion = float(aj.get("recuperacion", 1.0))
    curva = str(aj.get("curva", "gamma")).lower()
    escala_px = float(aj.get("escala", ESCALA_FONDO_PX)) * float(escala_imagen)

    def avisar(f):
        if progreso:
            try:
                progreso(f)
            except Exception:
                pass

    rgb = neutralizar_fondo(np.asarray(rgb, dtype=np.float32))
    rgb = np.clip(rgb / 65535.0, 0, None)
    L = rgb.mean(axis=2)
    m, sigma_medido = estadistica_fondo(L)
    sigma = float(sigma) if sigma else sigma_medido
    blanco = float(np.percentile(L[::4, ::4], 99.82))        # el mismo blanco que el STF clásico
    S_curva = CurvaFondo(m, sigma, fondo_objetivo, agresividad, curva, blanco=blanco, fondo_curva=fondo_curva)
    avisar(0.2)

    B = fondo_gran_escala(L, m, sigma, escala_px)
    avisar(0.5)

    # Fondo estirado con la curva (blanco del STF) y detalle fino con la MISMA
    # familia de curva pero con el blanco desplazado hacia 1.0 según
    # `compresion`: con 0 es exactamente el STF clásico sobre la luminancia
    # (las estrellas saturan igual); con 1 el blanco del detalle es el máximo
    # real y nada se recorta (perfil y color de las estrellas intactos). Al ser
    # una curva cóncava, el detalle se frena desde el principio como en el STF
    # (una ganancia lineal con rodilla subía demasiado lo de brillo medio).
    # Donde el fondo B es alto (núcleos, cúmulos) la curva ya da menos a lo que
    # va por encima: esa es la ganancia local.
    S = S_curva(B)
    c = float(np.clip(compresion, 0, 1))
    blanco_detalle = float(S_curva.blanco ** (1.0 - c))          # entre el blanco del STF y 1.0
    S_detalle = CurvaFondo(m, sigma, fondo_objetivo, agresividad, curva, blanco=blanco_detalle, fondo_curva=fondo_curva)
    L2 = S + recuperacion * (S_detalle(L) - S_detalle(B))
    np.clip(L2, 0, 1, out=L2)
    avisar(0.8)

    # Color: a cada canal se le aplica la ganancia que ha recibido la luminancia,
    # pero sobre lo que tiene POR ENCIMA del fondo de cielo (no sobre el total).
    # Es lo que hace el STF clásico al estirar canal a canal con el negro justo
    # bajo el cielo: en una nebulosa débil la relación (R-cielo)/(G-cielo) es
    # mucho mayor que R/G, y con la de los totales la nebulosa salía gris. El
    # fondo (medianas iguales tras neutralizar) queda en S(m) en los tres.
    #
    # Esa ganancia, (L2 - S_cielo) / (L - m), no vale junto al nivel del cielo: L2 depende
    # también del fondo de gran escala B, así que dentro de una bruma débil (B por encima del
    # cielo, el píxel con su ruido a un lado u otro de m) el cociente salta de cero al tope
    # de un píxel al siguiente, y con el umbral fijo que lo evitaba (|L - m| < 0,1 sigma)
    # la ganancia cambiaba de golpe: el color de la bruma se cortaba en un borde (la del Mago
    # del 26-nov, 2-dic-2026). Ahora la luminancia es siempre L2 y lo que se gana es el
    # color, cada canal respecto a L, igual que la luminancia: a dos escalas. Lo débil (el
    # peso 1 - t cae poco a poco según el píxel sube sobre el cielo) lleva su color de gran
    # escala con la ganancia de la curva del fondo en B (su secante desde el cielo, que es lo
    # que vale el cociente en una bruma lisa) y el resto, el grano, con la del detalle en el
    # cielo; lo brillante, todo con el cociente, como antes.
    S_cielo = float(S_curva(np.float32(m)))
    dL = (L - m).astype(np.float64)
    dB = (B - m).astype(np.float64)
    pendiente_cielo = float(S_detalle.derivada(np.float32(m)))
    pendiente_fondo = float(S_curva.derivada(np.float32(m)))
    with np.errstate(divide="ignore", invalid="ignore"):
        secante = np.where(np.abs(dB) > 0.05 * sigma, (S.astype(np.float64) - S_cielo) / dB, pendiente_fondo)
        cociente = np.where(dL > 0.5 * sigma, (L2 - S_cielo) / dL, pendiente_cielo)
    sube = np.clip(dL, 0.0, None) ** 2
    t = sube / (sube + (GANANCIA_COLOR_SIGMAS * sigma) ** 2)
    tope = 4.0 * max(pendiente_cielo, pendiente_fondo)
    k = np.clip(t * cociente + (1.0 - t) * pendiente_cielo, 0, tope).astype(np.float32)
    debil = (1.0 - t).astype(np.float32)
    color = rgb - L[..., None]
    # Color de gran escala de lo débil, a 1/4 de resolución (a esa escala no hay detalle fino)
    h, w = L.shape
    pw, ph = max(8, w // 4), max(8, h // 4)
    s_color = max(0.8, COLOR_GRAN_ESCALA_PX * float(escala_imagen) / 4.0)
    num = cv2.GaussianBlur(cv2.resize(color * debil[..., None], (pw, ph), interpolation=cv2.INTER_AREA), (0, 0), s_color)
    den = cv2.GaussianBlur(cv2.resize(debil, (pw, ph), interpolation=cv2.INTER_AREA), (0, 0), s_color)
    color_B = cv2.resize(num / np.maximum(den, 1e-3)[..., None], (w, h), interpolation=cv2.INTER_LINEAR)
    extra = (debil * np.clip(secante - pendiente_cielo, -pendiente_cielo, tope)).astype(np.float32)
    out = L2[..., None] + color * k[..., None] + color_B * extra[..., None]
    mx = out.max(axis=2)
    exceso = mx > 1.0
    if exceso.any():
        L2e = L2[exceso]
        f = ((1.0 - L2e) / np.maximum(mx[exceso] - L2e, 1e-6))[..., None]
        out[exceso] = L2e[..., None] + (out[exceso] - L2e[..., None]) * f
    out = np.clip(out, 0, 1).astype(np.float32)
    avisar(1.0)
    log.debug("estirado %s: mediana %.5f sigma %.5f c0 %.5f blanco %.4f (detalle %.4f) param %.3g",
              S_curva.tipo, m, sigma, S_curva.c0, S_curva.blanco, blanco_detalle, S_curva.param)
    if devolver_curvas:
        return out, {"m": float(m), "sigma": float(sigma), "S_detalle": S_detalle, "S_curva": S_curva,
                     "fondo_objetivo": fondo_objetivo, "fondo_curva": fondo_curva, "agresividad": agresividad,
                     "tipo": curva}
    return out


# ─────────────────────────────────────────────────────────────────────────────
#  4. Contraste local + curva
# ─────────────────────────────────────────────────────────────────────────────

def _disco(radio):
    """Elemento estructurante redondo de ese radio (px) para dilatar una máscara."""
    y, x = np.ogrid[-radio:radio + 1, -radio:radio + 1]
    return (x * x + y * y <= (radio + 0.5) ** 2).astype(np.uint8)


def mascara_estrellas(lum8, dilatar=2, solo_pequenas=False):
    """
    Máscara 0..1 de las estrellas: lo que está 6 sigmas por encima del cielo.
    Con solo_pequenas, por encima del FONDO LOCAL (mediana de 15 px) en vez del
    cielo: una nebulosa brillante supera el umbral global y entraría entera en
    la máscara (la Pacman, 10-oct-2026: su centro se desaturaba con la
    saturación de las estrellas y salía una mancha gris); lo extenso no sobresale
    de su propio fondo local y queda fuera, las estrellas y sus halos sí.

    Se dilata con un disco: con un cuadrado, una estrella de 2 o 3 px (casi todas
    en la vista previa, que va a media resolución) dejaba una máscara cuadrada, y
    el color único de la estrella y su saturación propia pintaban dentro un
    cuadro naranja, azul o gris de borde recto (mosaico del 19-nov-2026).
    """
    lum = lum8.astype(np.float32)
    med = float(np.median(lum8))
    mad = float(np.median(np.abs(lum - med))) * 1.4826 + 1.0
    base = cv2.medianBlur(lum8, 15).astype(np.float32) if solo_pequenas else med
    m = (lum > base + 6 * mad).astype(np.uint8)
    if dilatar > 0:
        m = cv2.dilate(m, _disco(dilatar))
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.0)   # borde suave 0..1


# Sigmas del cielo (MAD de la luminancia estirada) a partir de las que el contraste
# local actúa del todo con las estrellas aparte
UMBRAL_CIELO_CONTRASTE = 3.0


def contraste_local(rgb, cantidad, proteger_cielo=False):
    """
    CLAHE en luminancia mezclado con el original según `cantidad` (0..1), más curva en S suave.
    rgb: (H, W, 3) float32 en [0, 1] (devuelve float32) o uint8 (devuelve uint8).
    proteger_cielo: el ajuste de CLAHE solo donde hay señal (la imagen sin estrellas).

    La luminancia se retoca en coma flotante: con el fondo muy oscuro (objetivo
    0,03 = nivel 5 de 255) un solo nivel es un 20 % de brillo, y cuantizada a 8
    bits cualquier ajuste pequeño dejaba escalones de bordes duros alrededor de
    los objetos y de las estrellas, que el brillo general amplificaba después.
    """
    cantidad = float(np.clip(cantidad, 0, 1))
    if cantidad <= 0:
        return rgb
    es_uint8 = np.asarray(rgb).dtype == np.uint8
    rgbf = np.asarray(rgb, dtype=np.float32) / 255.0 if es_uint8 else np.clip(np.asarray(rgb, dtype=np.float32), 0, 1)
    lab = cv2.cvtColor(rgbf, cv2.COLOR_RGB2LAB)          # L 0..100, a/b -127..127
    L = lab[..., 0] * 2.55                               # 0..255, sin cuantizar
    L8 = np.clip(L + 0.5, 0, 255).astype(np.uint8)
    mask = mascara_estrellas(L8, dilatar=4)

    # CLAHE se calcula sobre una luminancia SIN estrellas (sustituidas por el
    # fondo local) para que las estrellas brillantes no oscurezcan su entorno.
    # Después se aplica al original solo la DIFERENCIA que introduce CLAHE
    # (un mapa suave de ajuste local); así estrellas y halos quedan intactos y
    # no aparecen anillos oscuros alrededor.
    fondo_local = cv2.medianBlur(L8, 21).astype(np.float32)
    L_sin = L * (1 - mask) + fondo_local * mask
    # CLAHE solo admite 8 bits: se cuantiza con tramado (el desenfoque del ajuste
    # lo promedia) para que el redondeo no deje el ajuste a parches en el cielo
    tramado = np.random.default_rng(0).random(L.shape, dtype=np.float32)
    L_q = np.clip(np.floor(L_sin + tramado), 0, 255).astype(np.uint8)
    clahe = cv2.createCLAHE(clipLimit=1.0 + 2.0 * cantidad, tileGridSize=(6, 6))
    delta = cv2.GaussianBlur(clahe.apply(L_q).astype(np.float32) - L_q.astype(np.float32), (0, 0), 2.0)
    # Solo el contraste local: CLAHE también desplaza el nivel medio de cada
    # mosaico según su histograma y en cielo plano eso se ve como bandas del
    # tamaño del mosaico (sobre todo junto a los bordes). Se le resta al ajuste
    # su componente de gran escala (medio mosaico) MEDIDA SOLO EN EL CIELO: con
    # la de toda la imagen, la subida del objeto se esparcía a su alrededor y al
    # restarla quedaba un cerco oscuro en torno a nebulosas y galaxias.
    sub = L_sin[::4, ::4]
    med = float(np.median(sub))
    mad = float(np.median(np.abs(sub - med))) * 1.4826 + 0.25
    cielo = (L_sin <= med + 2.0 * mad).astype(np.float32)
    h, w = L.shape
    sigma = max(h, w) / 12.0
    f = max(1, int(sigma / 8.0))                         # la gran escala no necesita resolución completa
    peq = (max(8, w // f), max(8, h // f))
    num = cv2.GaussianBlur(cv2.resize(delta * cielo, peq, interpolation=cv2.INTER_AREA), (0, 0), sigma / f,
                           borderType=cv2.BORDER_REPLICATE)
    den = cv2.GaussianBlur(cv2.resize(cielo, peq, interpolation=cv2.INTER_AREA), (0, 0), sigma / f,
                           borderType=cv2.BORDER_REPLICATE)
    nivel = float(np.median(delta[cielo > 0])) if cielo.any() else 0.0
    # donde no hay cielo cerca (un objeto que llena el campo) vale el nivel medio del cielo
    delta -= cv2.resize((num + 0.02 * nivel) / (den + 0.02), (w, h), interpolation=cv2.INTER_LINEAR)
    if proteger_cielo:
        # Sin estrellas (estrellas_aparte) el cielo no tiene detalle que realzar: lo que
        # CLAHE sube ahí es el ruido de escala media y deja borbotones oscuros (M 27,
        # 24-oct-2026). El ajuste solo se aplica donde hay señal, medida en suave.
        L_suave = cv2.GaussianBlur(L_sin, (0, 0), 4.0)
        senal = np.clip((L_suave - med) / (UMBRAL_CIELO_CONTRASTE * mad), 0.0, None)
        delta *= (1.0 - np.exp(-senal * senal)).astype(np.float32)
    L_m = L + cantidad * delta

    # Curva en S suave alrededor del gris medio (mezcla máxima 35 %)
    x = np.clip(L_m / 255.0, 0, 1)
    k = 1.0 + 1.0 * cantidad
    s = 1.0 / (1.0 + np.exp(-k * (x - 0.5) * 6.0))
    s0, s1 = 1.0 / (1.0 + np.exp(k * 3.0)), 1.0 / (1.0 + np.exp(-k * 3.0))
    s = (s - s0) / (s1 - s0)
    peso = 0.35 * cantidad
    lab[..., 0] = (x * (1 - peso) + s * peso) * 100.0

    out = np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1).astype(np.float32)
    return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8) if es_uint8 else out


# ─────────────────────────────────────────────────────────────────────────────
#  5. Color
# ─────────────────────────────────────────────────────────────────────────────

# Toda la etapa de color va en coma flotante [0, 1] y se cuantiza a 8 bits una
# sola vez al final: neutralizar, quitar verde y saturar en uint8 encadenaba
# redondeos de ±1 nivel que la saturación convertía en un tinte del fondo.

def neutralizar_fondo_final(rgbf):
    """
    Iguala R, G y B en el cielo más oscuro (cielo_oscuro, el mismo punto neutro
    que fija calibrar_color en lineal) desplazando cada canal. La reducción de
    ruido (ida y vuelta por LAB) deja un sesgo de ~1 nivel que la saturación
    multiplicaría después hasta un tinte visible; aquí se elimina. En una imagen
    demasiado pequeña para buscar zonas, con las medianas del fondo.
    """
    oscuro = cielo_oscuro(rgbf)
    if oscuro is not None:
        return np.clip(rgbf - (oscuro - oscuro.mean()).reshape(1, 1, 3), 0, 1).astype(np.float32)
    L = rgbf.mean(axis=2)
    m = float(np.median(L))
    mad = float(np.median(np.abs(L - m))) * 1.4826 + 1e-4
    fondo = L < m + 2.0 * mad
    if fondo.sum() < 1000:
        return rgbf
    medianas = np.median(rgbf[fondo], axis=0)
    return np.clip(rgbf - (medianas - medianas.mean()).reshape(1, 1, 3), 0, 1).astype(np.float32)


def scnr_verde(rgbf, factor, estrellas=None):
    """
    Elimina el exceso de verde (media de R y B como referencia), estilo SCNR
    average neutral. Las estrellas (máscara 0..1) se dejan fuera: con el
    estirado multiescala ya no saturan a blanco y quitarles el verde las
    teñiría de magenta.
    """
    factor = float(np.clip(factor, 0, 1))
    if factor <= 0:
        return rgbf
    f = rgbf.copy()
    ref = (f[..., 0] + f[..., 2]) / 2
    exceso = np.clip(f[..., 1] - ref, 0, None)
    if estrellas is not None:
        exceso *= (1.0 - estrellas)
    f[..., 1] -= factor * exceso
    return np.clip(f, 0, 1).astype(np.float32)


def color_estrellas_uniforme(rgbf, estrellas, sigma_px=4.0, cociente=False):
    """
    Dentro de las estrellas (máscara 0..1) sustituye el color de cada píxel por el
    promedio local ponderado por la luz sobre el fondo (al cuadrado: manda el
    núcleo): el núcleo y el halo comparten el color medio de la estrella, que es
    el que tiene su luz integrada. Fuera de la máscara no cambia nada.

    cociente: el color se comparte como RGB / luminancia en vez de como
    diferencia. Tras deconvolucionar, el halo queda 10 veces más débil que el
    núcleo y al sumarle la croma absoluta del núcleo salía un anillo violeta
    exagerado y recortado (Pacman, 14-oct-2026: R/G del halo 3,0 frente a 1,2
    en el original); con el cociente el halo toma el tono del núcleo a su propio
    brillo (1,3). Solo se usa con nitidez > 0 para no cambiar las fotos de siempre.
    """
    f = np.clip(np.asarray(rgbf, dtype=np.float32), 0, 1)
    L = f.mean(axis=2, keepdims=True)
    fondo = float(np.median(L))
    w = np.clip(L[..., 0] - fondo, 0, None) ** 2 * estrellas
    den = cv2.GaussianBlur(w, (0, 0), sigma_px)[..., None]
    mezcla = estrellas[..., None]
    if cociente:
        R = f / np.maximum(L, 1e-4)
        num = cv2.GaussianBlur(R * w[..., None], (0, 0), sigma_px)
        Rm = np.where(den > 1e-8, num / np.maximum(den, 1e-8), R)
        return np.clip(L * (R * (1.0 - mezcla) + Rm * mezcla), 0, 1).astype(np.float32)
    C = f - L
    num = cv2.GaussianBlur(C * w[..., None], (0, 0), sigma_px)
    Cm = np.where(den > 1e-8, num / np.maximum(den, 1e-8), C)
    return np.clip(L + C * (1.0 - mezcla) + Cm * mezcla, 0, 1).astype(np.float32)


# ── Color selectivo (el cuentagotas del editor de la galería) ──
#
# El usuario toca un punto de la foto y cambia la saturación solo de ese color.
# De cada color se guardan cuatro números: el tono (H de HSV, 0..360°) y la croma
# (V - mínimo, 0..1) del punto tocado, medidos donde se aplica la saturación
# (después de la temperatura, el brillo y el SCNR, antes de las curvas), la
# anchura del rango en grados de tono y su saturación (1 = sin cambio, 0 = gris).
# Cada píxel entra con un peso 0..1 que es el producto de dos caídas suaves:
#   - por tono: 1 en el tono tocado y coseno alzado hasta 0 a `anchura` grados;
#   - por croma: 0 por debajo de RAMPA_CROMA[0] veces la croma tocada y 1 desde
#     RAMPA_CROMA[1] veces (smoothstep entre las dos).
# y su saturación, ya multiplicada por la general, se multiplica además por
# 1 + (saturación - 1)·peso, en el mismo paso HSV (tono y brillo fijos). Al
# subirla no se recorta en 1: se acerca a 1 con una tangente hiperbólica,
#   S' = S + (1 - S)·tanh((S·m - S) / (1 - S))
# porque con el recorte los rojos de la Pacman (9-oct-2026) a ×1,8 quedaban
# planos, a tope, con el borde duro (el 0,4 % de la foto; así, el 0,01 %).
# La caída por croma es la que protege el cielo: el tono de un píxel casi gris
# es ruido, y sin ella subir el rojo ×2 teñía el fondo de la Pacman 1,2 niveles
# y subía su moteado de color de 2,10 a 2,52; con ella, 0,03 niveles y 2,18. Es
# ancha a propósito (de 0,1 a 1 vez la croma tocada): con una estrecha (0,25 a
# 0,75) el paso de la parte rosada de la nebulosa a la roja se notaba. Para
# incluir la parte débil de una nebulosa se toca la parte débil. Sin colores, o
# con todos a saturación 1, no se hace nada. La misma cuenta en static/js/retoque.js.

MAX_COLORES = 4
ANCHURA_COLOR = 45.0                  # grados de tono: anchura por defecto del rango
ANCHURAS_COLOR = (15.0, 90.0)         # mínima y máxima
SATURACION_COLOR_MAX = 3.0
RAMPA_CROMA = (0.1, 1.0)              # el peso sube de 0 a 1 entre estas fracciones de la croma tocada
RAMPA_CROMA_MIN = (2.0 / 255.0, 8.0 / 255.0)   # ...y nunca por debajo de estos niveles (el tono ahí es ruido)


def normalizar_colores(colores):
    """
    Colores del cuentagotas tal como llegan de la web o del JSON -> lista limpia
    [{"tono", "croma", "anchura", "saturacion"}, ...] (MAX_COLORES como mucho);
    [] si no hay ninguno válido.
    """
    limpios = []
    if not isinstance(colores, (list, tuple)):
        return limpios
    for c in colores:
        if not isinstance(c, dict):
            continue
        try:
            tono, croma = float(c["tono"]), float(c["croma"])
            anchura = float(c.get("anchura", ANCHURA_COLOR))
            saturacion = float(c.get("saturacion", 1.0))
        except (TypeError, ValueError, KeyError):
            continue
        if not all(math.isfinite(v) for v in (tono, croma, anchura, saturacion)):
            continue
        limpios.append({"tono": round(tono % 360.0, 1), "croma": round(min(max(croma, 0.0), 1.0), 4),
                        "anchura": round(min(max(anchura, ANCHURAS_COLOR[0]), ANCHURAS_COLOR[1]), 1),
                        "saturacion": round(min(max(saturacion, 0.0), SATURACION_COLOR_MAX), 3)})
        if len(limpios) >= MAX_COLORES:
            break
    return limpios


def peso_color(H, C, color):
    """
    Peso 0..1 con que cada píxel entra en el rango de `color` (un dict de
    normalizar_colores). H: tono en grados (0..360); C: croma (V - mínimo, 0..1).
    """
    d = np.abs((H - color["tono"] + 180.0) % 360.0 - 180.0)
    por_tono = np.where(d < color["anchura"], 0.5 * (1.0 + np.cos(np.pi * d / color["anchura"])), 0.0)
    c0 = max(RAMPA_CROMA[0] * color["croma"], RAMPA_CROMA_MIN[0])
    c1 = max(RAMPA_CROMA[1] * color["croma"], RAMPA_CROMA_MIN[1])
    t = np.clip((C - c0) / (c1 - c0), 0.0, 1.0)
    return (por_tono * t * t * (3.0 - 2.0 * t)).astype(np.float32)


def ganancia_colores(hsv, colores):
    """
    Por cuánto multiplica la saturación de cada píxel el color selectivo: el
    producto de 1 + (saturación - 1)·peso de cada color. hsv: la imagen en HSV
    (H 0..360, S y V 0..1) ANTES de la saturación general, que es donde se
    midieron el tono y la croma del color. None si no hay ningún color que
    cambie algo.
    """
    activos = [c for c in normalizar_colores(colores) if abs(c["saturacion"] - 1.0) >= 1e-3]
    if not activos:
        return None
    H, C = hsv[..., 0], hsv[..., 1] * hsv[..., 2]
    ganancia = np.ones(H.shape, dtype=np.float32)
    for c in activos:
        ganancia *= 1.0 + (c["saturacion"] - 1.0) * peso_color(H, C, c)
    return ganancia


# Freno de la saturación (3-dic-2026, Norteamérica y Trompa de Elefante): al subirla, los colores que
# ya estaban bastante saturados llegaban al tope (S = 1) y quedaban morados y rojos chillones, sin
# matices. Hasta SATURACION_RODILLA la saturación sube igual; por encima se acerca a SATURACION_TOPE
# sin llegar (S' = R + (T - R)·tanh((S - R) / (T - R))), y nunca queda por debajo de la de partida:
# solo frena lo que se sube, no apaga lo que ya traía la foto. Lo mismo en static/js/retoque.js.
SATURACION_RODILLA = 0.45
SATURACION_TOPE = 0.80


def frenar_saturacion(S, S0):
    """La saturación S (ya multiplicada) con el freno; S0: la de partida. Ver SATURACION_RODILLA."""
    hueco = SATURACION_TOPE - SATURACION_RODILLA
    frenada = np.where(S > SATURACION_RODILLA, SATURACION_RODILLA + hueco * np.tanh((S - SATURACION_RODILLA) / hueco), S)
    return np.maximum(frenada, np.minimum(S, S0)).astype(np.float32)


def saturar(rgbf, factor, estrellas=None, factor_estrellas=None, colores=None, freno=True):
    """
    Multiplica la saturación por `factor`; donde `estrellas` (máscara 0..1) vale 1
    se usa `factor_estrellas` en su lugar (None = el mismo), para que los halos
    de las estrellas no hereden la saturación pensada para la nebulosa.
    colores: los del cuentagotas (ver arriba), que multiplican además la
    saturación de los píxeles de su rango; None o vacío = nada.
    freno: lo que se sube se acerca a SATURACION_TOPE sin llegar a 1 (ajuste
    «freno_saturacion», de serie sí).
    """
    factor = float(factor)
    fe = factor if factor_estrellas is None or estrellas is None else float(factor_estrellas)
    hay_colores = any(abs(c["saturacion"] - 1.0) >= 1e-3 for c in normalizar_colores(colores))
    if abs(factor - 1.0) < 1e-3 and abs(fe - 1.0) < 1e-3 and not hay_colores:
        return rgbf
    hsv = cv2.cvtColor(np.clip(rgbf, 0, 1).astype(np.float32), cv2.COLOR_RGB2HSV)   # H 0..360, S y V 0..1
    ganancia = factor if abs(fe - factor) < 1e-3 else factor * (1.0 - estrellas) + fe * estrellas
    selectiva = ganancia_colores(hsv, colores) if hay_colores else None
    S0 = hsv[..., 1].copy()
    hsv[..., 1] = np.clip(S0 * ganancia, 0, 1)
    if freno:
        hsv[..., 1] = frenar_saturacion(hsv[..., 1], S0)
    if selectiva is not None:
        # El color selectivo, sobre la saturación ya multiplicada por la general: al
        # subir se acerca a 1 sin recortarse (los rojos a tope quedaban planos)
        S = hsv[..., 1]
        buscada = S * selectiva
        hueco = np.maximum(1.0 - S, 1e-6)
        hsv[..., 1] = np.clip(np.where(buscada > S, S + hueco * np.tanh((buscada - S) / hueco), buscada), 0, 1)
    return np.clip(cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB), 0, 1).astype(np.float32)


def temperatura_color(rgbf, temperatura, fondo=None):
    """
    Desplaza la tonalidad de lo que está por encima del fondo: temperatura > 0
    hacia el cálido (más rojo, menos azul), < 0 hacia el frío. Se aplica sobre la
    señal respecto al nivel del fondo, así el cielo (ya neutralizado) no se tiñe
    y solo cambian objetos y estrellas. Rango útil -1..1 (±30 % en R y B).
    fondo: nivel del cielo por canal (fondo_cielo); si no viene, se mide aquí.
    """
    t = float(np.clip(temperatura, -1, 1))
    if abs(t) < 1e-3:
        return rgbf
    if fondo is None:
        fondo = fondo_cielo(rgbf)
    fondo = np.asarray(fondo, dtype=np.float32).reshape(1, 1, 3)
    ganancia = np.array([1.0 + 0.3 * t, 1.0, 1.0 - 0.3 * t], dtype=np.float32).reshape(1, 1, 3)
    return np.clip(fondo + (rgbf - fondo) * ganancia, 0, 1).astype(np.float32)


def brillo_general(rgbf, brillo):
    """Curva de medios sobre los tres canales: brillo 1 = raíz cuadrada (mucho más claro), -1 = cuadrado."""
    b = float(np.clip(brillo, -1, 1))
    if abs(b) < 1e-3:
        return rgbf
    return np.power(np.clip(rgbf, 0, 1), 2.0 ** (-b)).astype(np.float32)


# ── Curvas por puntos de control (como las del Seestar) ──
#
# Cada curva es una lista de puntos [x, y] en [0, 1], ordenados por x, que pasa
# por todos ellos con un spline cúbico monótono (Fritsch-Carlson: sin
# oscilaciones ni inversiones entre puntos). Hay una curva para los tres canales
# ("rgb") y una por canal ("r", "g", "b"); la de los tres se aplica primero. Una
# curva sin puntos, o con solo los extremos [0, 0] y [1, 1], es la identidad.
# El mismo algoritmo está en JavaScript en static/js/curvas.js.

CANALES_CURVAS = ("rgb", "r", "g", "b")
MAX_PUNTOS_CURVA = 16


def normalizar_curva(puntos):
    """
    Puntos de una curva tal como llegan de la web o del JSON -> lista limpia
    [[x, y], ...] ordenada por x, o None si es la identidad (así el JSON de la
    foto no arrastra curvas vacías). Los extremos no tienen por qué estar en
    x=0 y x=1: fuera de ellos la curva vale lo mismo que en el extremo, así el
    primer punto corrido a la derecha recorta el negro (oscurece el fondo) y el
    último corrido a la izquierda recorta el blanco.
    """
    limpios = []
    for p in puntos or ():
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            limpios.append([min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)])
    if len(limpios) < 2:
        return None
    limpios.sort(key=lambda p: p[0])
    # dos puntos no pueden compartir x (el spline divide por la distancia)
    salida = [limpios[0]]
    for p in limpios[1:]:
        if p[0] - salida[-1][0] >= 0.002:
            salida.append(p)
    salida = salida[:MAX_PUNTOS_CURVA]
    salida = [[round(x, 4), round(y, 4)] for x, y in salida]
    if len(salida) == 2 and salida[0] == [0.0, 0.0] and salida[1] == [1.0, 1.0]:
        return None
    return salida


def normalizar_curvas(curvas):
    """{"rgb": puntos, "r": ..., "g": ..., "b": ...} solo con las curvas que no son la identidad; {} si ninguna."""
    salida = {}
    if isinstance(curvas, dict):
        for canal in CANALES_CURVAS:
            p = normalizar_curva(curvas.get(canal))
            if p:
                salida[canal] = p
    return salida


def _pendientes_curva(xs, ys):
    """Tangentes del spline cúbico monótono de Fritsch-Carlson en cada punto."""
    n = len(xs)
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.empty(n, dtype=np.float64)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, n - 1):
        m[i] = 0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2.0
    for i in range(n - 1):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
            continue
        a, b = m[i] / d[i], m[i + 1] / d[i]
        s2 = a * a + b * b
        if s2 > 9.0:
            t = 3.0 / math.sqrt(s2)
            m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    return m


def evaluar_curva(puntos, x):
    """Aplica la curva (lista de puntos normalizada) a x (array float en [0, 1]); None = identidad."""
    if not puntos or len(puntos) < 2:
        return x
    xs = np.array([p[0] for p in puntos], dtype=np.float64)
    ys = np.array([p[1] for p in puntos], dtype=np.float64)
    x = np.asarray(x, dtype=np.float32)
    forma = x.shape
    # Fuera de los extremos la curva es constante (negro recortado, blanco recortado)
    xf = np.clip(x.ravel().astype(np.float64), xs[0], xs[-1])
    if len(puntos) == 2:
        y = ys[0] + (ys[1] - ys[0]) * (xf - xs[0]) / (xs[1] - xs[0])
        return np.clip(y, 0, 1).astype(np.float32).reshape(forma)
    m = _pendientes_curva(xs, ys)
    i = np.clip(np.searchsorted(xs, xf, side="right") - 1, 0, len(xs) - 2)
    h = xs[i + 1] - xs[i]
    t = (xf - xs[i]) / h
    t2, t3 = t * t, t * t * t
    y = ((2 * t3 - 3 * t2 + 1) * ys[i] + (t3 - 2 * t2 + t) * h * m[i]
         + (-2 * t3 + 3 * t2) * ys[i + 1] + (t3 - t2) * h * m[i + 1])
    return np.clip(y, 0, 1).astype(np.float32).reshape(forma)


def aplicar_curvas(rgbf, curvas):
    """Curvas del editor sobre la imagen float [0, 1]: primero la de los tres canales, después la de cada uno."""
    curvas = normalizar_curvas(curvas)
    if not curvas:
        return rgbf
    f = np.clip(np.asarray(rgbf, dtype=np.float32), 0, 1)
    # Las curvas son monótonas por tramos: se evalúan por tabla de 1024 entradas
    # (interpolada) en vez de píxel a píxel, que con 9 Mpx sería lento
    malla = np.linspace(0.0, 1.0, 1025, dtype=np.float32)
    tabla_rgb = evaluar_curva(curvas.get("rgb"), malla)
    for c, canal in enumerate(("r", "g", "b")):
        tabla = evaluar_curva(curvas.get(canal), tabla_rgb)
        if curvas.get("rgb") or curvas.get(canal):
            f[..., c] = np.interp(f[..., c], malla, tabla).astype(np.float32)
    return f


FONDO_PESO_CIELO = 0.02    # peso del realce por debajo del cual un píxel es cielo para fondo_cielo


def fondo_cielo(rgbf, peso=None):
    """
    Nivel del fondo de cielo por canal (mediana R, G, B de los píxeles de cielo),
    el punto alrededor del que gira la temperatura de color. El editor lo manda
    al navegador para que use el mismo valor que el servidor. peso: el del realce
    (peso_objeto), si lo hay: el cielo es solo donde vale casi 0. En un campo lleno
    de nebulosa eso son las nubes oscuras y no la mediana, que es nebulosa difusa y,
    tomada por cielo, el realce no la subía (Norteamérica del 19-nov-2026).
    """
    L = rgbf.mean(axis=2)
    if peso is not None and np.shape(peso) == L.shape:
        sel = np.asarray(peso) < FONDO_PESO_CIELO
        if sel.sum() > 1000:
            Ls = L[sel]
            m = float(np.median(Ls))
            mad = float(np.median(np.abs(Ls - m))) * 1.4826 + 1e-4
            cielo = sel & (L < m + 2.0 * mad)
            if cielo.sum() > 1000:
                return np.median(rgbf[cielo], axis=0).astype(np.float32)
    m = float(np.median(L))
    mad = float(np.median(np.abs(L - m))) * 1.4826 + 1e-4
    cielo = L < m + 2.0 * mad
    if cielo.sum() > 1000:
        return np.median(rgbf[cielo], axis=0).astype(np.float32)
    return np.array([m, m, m], dtype=np.float32)


def _float(v, defecto=0.0):
    """Un ajuste numérico tal como llega (número, texto o None); el defecto si no lo es."""
    try:
        return float(v) if v is not None and str(v).strip() != "" else defecto
    except (TypeError, ValueError):
        return defecto


def _bool(v, defecto=True):
    if v is None:
        return defecto
    return v if isinstance(v, bool) else str(v).lower() == "true"


def color_base(rgb, ajustes):
    """
    Primera parte de la etapa de color, la que necesita el vecindario: máscaras
    de estrellas, fondo reneutralizado y un solo color por estrella.
    rgb: imagen estirada, float [0, 1] o uint8. Devuelve (f float32 [0, 1],
    estrellas, pequenas): las dos máscaras 0..1 que usan los ajustes rápidos
    (SCNR sin las estrellas y saturación propia de las estrellas).
    """
    if np.asarray(rgb).dtype == np.uint8:
        f = rgb.astype(np.float32) / 255.0
    else:
        f = np.clip(np.asarray(rgb, dtype=np.float32), 0, 1)
    gris = np.clip(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    estrellas = mascara_estrellas(gris, dilatar=2)
    pequenas = mascara_estrellas(gris, dilatar=3, solo_pequenas=True)
    f = neutralizar_fondo_final(f)
    if _bool(ajustes.get("color_estrellas_uniforme", True)):
        try:
            con_nitidez = float(ajustes.get("nitidez", 0) or 0) > 0
        except (TypeError, ValueError):
            con_nitidez = False
        f = color_estrellas_uniforme(f, pequenas, cociente=con_nitidez)
    return f, estrellas, pequenas


def ajustes_rapidos(f, ajustes, estrellas=None, pequenas=None, fondo=None):
    """
    Segunda parte de la etapa de color, píxel a píxel: temperatura, brillo, SCNR,
    saturación (con el color selectivo del cuentagotas, ajustes["colores"]) y
    curvas, en este orden. Es lo que el navegador repite en vivo
    sobre la base en 8 bits (static/js/retoque.js); aquí se hace en float.
    fondo: nivel del cielo por canal (fondo_cielo) si ya está medido.
    """
    f = temperatura_color(f, ajustes.get("temperatura", 0.0), fondo=fondo)
    f = brillo_general(f, ajustes.get("brillo", 0.0))
    f = scnr_verde(f, ajustes.get("scnr", 0.8), None if _bool(ajustes.get("scnr_estrellas", True)) else estrellas)
    f = saturar(f, ajustes.get("saturacion", 1.5), pequenas, ajustes.get("saturacion_estrellas"), colores=ajustes.get("colores"),
                freno=_bool(ajustes.get("freno_saturacion"), True))
    return aplicar_curvas(f, ajustes.get("curvas"))


def color(rgb, ajustes):
    """Etapa de color completa sobre la imagen estirada (float [0, 1] o uint8): devuelve uint8."""
    f, estrellas, pequenas = color_base(rgb, ajustes)
    f = ajustes_rapidos(f, ajustes, estrellas, pequenas)
    return np.clip(f * 255.0 + 0.5, 0, 255).astype(np.uint8)


# ─────────────────────────────────────────────────────────────────────────────
#  Estrellas aparte (estrellas_aparte.py separa las capas con StarNet2)
# ─────────────────────────────────────────────────────────────────────────────
#
# Con las estrellas separadas, el objeto y el fondo pasan por el mismo pipeline
# (con dos diferencias: sin nitidez, que mide su PSF en las estrellas, y con el
# color del fondo suavizado a gran escala, suavizar_color_fondo) y las estrellas
# por el suyo: la capa unscreen U (fracción 0..1 sobre negro) se estira con la
# MISMA curva del detalle que les habría aplicado estirar_multiescala si
# siguieran en la foto, así salen con el brillo de siempre y con su color (la
# ganancia multiplica los tres canales por igual), y después tienen su propia
# saturación y SCNR. Las dos capas se juntan con una pantalla (screen):
#   final = 1 - (1 - objeto)·(1 - estrellas·tamaño)
# y «tamaño» (tamano_estrellas, 0..100 %) es el deslizador del editor: 0 = sin
# estrellas, 100 = como salieron. El navegador repite la pantalla y los ajustes
# de la capa en vivo (static/js/retoque.js); al guardar se hacen aquí en float.
#
# El tamaño REDUCE las estrellas, no las apaga ni las recorta: cada estrella se
# vuelve a pintar más estrecha, con su pico y su color, como una campana de Gauss
# o, según «Halo de las estrellas», con un perfil de Moffat (núcleo picudo y halo).
# Primero se hace un catálogo de la capa (catalogo_estrellas: posición, anchura y
# color en el pico de cada una) y luego se pinta (pintar_estrellas). Todas
# encogen en la MISMA proporción, sigma·tamaño, para que conserven su jerarquía
# (las brillantes siguen siendo mayores que las débiles; encogiendo más las
# brillantes, todas acababan del mismo tamaño y la foto perdía naturalidad), y
# con un suelo suave, raíz((sigma·tamaño)² + SIGMA_MINIMA²): una estrella
# pequeña nunca baja de medio píxel ni desaparece por quedarse entre píxeles,
# y como conserva su pico se sigue viendo. Por debajo del 25 % el pico baja
# con (tamaño/0,25)², hasta desaparecer todas al 0 %. Entre el 100 y el 85 % la
# capa original y la pintada se funden poco a poco. Las brillantes, que el
# estirado corta en su tope, se pintan igual que salen del estirado: su color
# por una sobreexposición y recortado a 1, así conservan la cima blanca y el
# color en el halo (con un solo color de arriba abajo parecían bolas pintadas).
#
# Se probó antes a encoger el perfil de la propia capa (erosión, potencias con
# el pico buscado en una ventana): las estrellas brillantes tienen la cima plana
# (el estirado las lleva a su tope) y quedaban como discos de borde duro, y con
# la ventana más pequeña que la estrella salía un anillo oscuro dentro (M 27 en
# el mini PC, 24-oct-2026). La misma aritmética de pintar en static/js/retoque.js;
# el catálogo lo hace solo el servidor y se manda al navegador con la vista previa.

TAMANO_ESTRELLAS = 100.0      # por defecto: las estrellas tal como salen
TAMANO_PICO = 0.25            # por debajo de este tamaño el pico baja con (tamaño / 0,25)²
TAMANO_FUNDIDO = 0.85         # entre 1 y este tamaño se funde la capa original con la pintada
UMBRAL_ESTRELLA = 0.03        # pico mínimo (capa estirada, 0..1) para entrar en el catálogo
SIGMA_MINIMA = 0.5            # px: suelo suave de la anchura (se perdería entre píxeles)
HALO_ESTRELLAS = 0.75         # forma al reducir: 0 = campana de Gauss; 0,75 = Moffat beta 2 (núcleo picudo y halo suave)
HALO_BETA_MIN = 1.5           # beta de Moffat con el halo a 1 (1/beta va de 0 a 1/1,5 con el control)
HALO_RADIO_PINTADO = 120      # px: tope de la ventana de cada estrella (las alas de Moffat llegan lejos)
SIGMA_HALO = 2.5              # px: anchura mínima de una estrella cuyo halo se resta antes de medir las demás
HALO_RELATIVO = 1.5           # ...y al menos estas veces la anchura mediana de la foto
HALO_SIGMAS = 6.0             # radio del modelo del halo, en sigmas de la estrella
HALO_RADIO_MAX = 120          # px
CIMA = 0.97                   # luminancia (canal mayor) a partir de la que la cima de una estrella está cortada
CIMA_Q_MAX = 0.85             # tope de cima / media altura (sobreexposición hasta 2^5,7 = 50)
MESETA = 0.9                  # por encima, lo conectado es la cima de una sola estrella


def catalogo_estrellas(capa):
    """
    capa: capa de estrellas estirada (H, W, 3) float [0, 1]. Devuelve un array
    float32 (N, 7): x, y (centro, px), sigma (px), r, g, b (color en el pico) y la
    sobreexposición A (1 sin cima cortada; ver _medir_estrellas) de cada estrella
    con pico por encima de UMBRAL_ESTRELLA.

    En dos pasadas: las estrellas grandes (sigma de al menos HALO_RELATIVO veces
    la mediana y SIGMA_HALO px) se miden en la
    capa tal cual, y las demás en la capa sin el halo de las grandes. Medidas
    sobre el halo, las débiles que lo rodean se llevaban su luz: el pico, la
    anchura a media altura y el color de la brillante, y al reducir salía un
    anillo de bolas naranjas que no existen (M 17, 25-oct-2026). El halo de cada
    grande se modela con la mediana por anillos (las vecinas son pocos píxeles
    de cada anillo y la mediana no las ve).
    """
    c = np.clip(np.asarray(capa, dtype=np.float32), 0, 1)
    cat = _medir_estrellas(c)
    # Las grandes, de mayor a menor: una que cae dentro del halo de otra mayor ya
    # elegida no cuenta (su anchura la infla ese halo) y se mide en el resto
    if not len(cat):
        return cat
    # Para el halo cuenta el tamaño que se ve (el radio a media altura / 1,1774), no
    # la sigma de la gaussiana recortada, que en las brillantes es menor
    aparente = cat[:, 2] * np.sqrt(2.0 * np.log(2.0 * cat[:, 6])) / 1.1774
    minima = max(SIGMA_HALO, HALO_RELATIVO * float(np.median(aparente)))
    elegidas = []
    for i in np.argsort(-aparente):
        x, y = cat[i, :2]
        if aparente[i] < minima:
            break
        if all((x - cat[j, 0]) ** 2 + (y - cat[j, 1]) ** 2 > (HALO_SIGMAS * aparente[j]) ** 2 for j in elegidas):
            elegidas.append(i)
    if not elegidas:
        return cat
    grandes = cat[elegidas]
    s_grandes = aparente[elegidas]
    h, w = c.shape[:2]
    halos = np.zeros_like(c)
    for (x, y), sg in zip(grandes[:, :2], s_grandes):
        R = int(min(HALO_SIGMAS * sg, HALO_RADIO_MAX))
        xi, yi = int(round(x)), int(round(y))
        x0, x1, y0, y1 = max(0, xi - R), min(w, xi + R + 1), max(0, yi - R), min(h, yi + R + 1)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        r = np.hypot(xx - x, yy - y).astype(np.int32)
        dentro = r <= R
        ventana = c[y0:y1, x0:x1]
        perfil = np.zeros((R + 1, 3), np.float32)
        orden = np.argsort(r[dentro], kind="stable")
        rs = r[dentro][orden]
        vs = ventana[dentro][orden]
        cortes = np.searchsorted(rs, np.arange(R + 2))
        for k in range(R + 1):
            if cortes[k + 1] > cortes[k]:
                perfil[k] = np.median(vs[cortes[k]:cortes[k + 1]], axis=0)
        perfil = np.minimum.accumulate(perfil, axis=0)      # el halo solo baja hacia fuera
        modelo = np.where(dentro[..., None], perfil[np.minimum(r, R)], 0.0)
        halos[y0:y1, x0:x1] = np.maximum(halos[y0:y1, x0:x1], modelo)
    resto = _medir_estrellas(np.clip(c - halos, 0, 1))
    # En el resto, lo que queda dentro de una grande hasta su radio a media altura
    # (1,18 sigmas) es su propio residuo, no estrellas: restos de color del núcleo
    if len(resto):
        d2 = (resto[:, 0, None] - grandes[None, :, 0]) ** 2 + (resto[:, 1, None] - grandes[None, :, 1]) ** 2
        resto = resto[(d2 >= (1.25 * s_grandes[None, :]) ** 2).all(axis=1)]
    return np.vstack([grandes, resto]).astype(np.float32)


def _medir_estrellas(c):
    """
    Una pasada del catálogo sobre c (H, W, 3) float [0, 1]:
      - semillas: máximos locales (5×5) de la luminancia suavizada (0,8 px); las
        de una misma cima plana se unen (dilatación 3×3, más lo que pasa de
        MESETA, + componentes);
      - cada píxel de estrella va a la semilla más cercana (distanceTransformWithLabels);
      - pico P = máximo de la luminancia; sigma por el área por encima de P/2
        (radio a media altura / 1,1774); centro y color pesados con L² en esa área.
    Con la cima cortada (pico >= CIMA, las brillantes que el estirado lleva a su
    tope) la estrella es A·gaussiana recortada a 1: de la cima (radio r_c) y la
    media altura (r_m) sale la sobreexposición A = 2^(q/(1-q)), q = r_c²/r_m², y
    la sigma de verdad, r_m / raíz(2·ln(2A)) (sin cima, A = 1 y r_m / 1,1774); el
    color, de los píxeles sin cortar, que en la cima son blancos.
    """
    L = c.max(axis=2)
    Ls = cv2.GaussianBlur(L, (0, 0), 0.8)
    semillas = ((Ls >= cv2.dilate(Ls, np.ones((5, 5), np.uint8)) - 1e-6) & (Ls > UMBRAL_ESTRELLA)).astype(np.uint8)
    if not semillas.any():
        return np.zeros((0, 7), np.float32)
    semillas = cv2.dilate(semillas, np.ones((3, 3), np.uint8))
    # Una cima cortada con huecos (0,93 entre zonas de 0,99) daba varios máximos
    # locales: la misma estrella partida en dos, y la segunda salía al reducir como
    # una estrella inventada a su lado (M 17 en la vista previa, 25-oct-2026). Todo
    # lo que está por encima de MESETA y conectado es una sola semilla.
    semillas |= (Ls >= MESETA).astype(np.uint8)
    __, etiquetas = cv2.distanceTransformWithLabels(1 - semillas, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_CCOMP)
    ys, xs = np.nonzero(L > UMBRAL_ESTRELLA * 0.5)
    lab = etiquetas[ys, xs].astype(np.int64)
    Lm = L[ys, xs]
    n = int(etiquetas.max()) + 1
    P = np.zeros(n, np.float32)
    np.maximum.at(P, lab, Lm)
    # Color sin cortar de las estrellas con cima: la estrella entera menos la cima (y menos lo muy débil)
    peso_t = np.where((Lm < CIMA) & (Lm >= P[lab] * 0.25), Lm.astype(np.float64) ** 2, 0.0)
    sw_t = np.bincount(lab, peso_t, minlength=n)
    rgb_t = np.stack([np.bincount(lab, peso_t * c[ys, xs, k], minlength=n) for k in range(3)], axis=1)
    sel = Lm >= P[lab] * 0.5
    ys, xs, lab, Lm = ys[sel], xs[sel], lab[sel], Lm[sel]
    area = np.bincount(lab, minlength=n).astype(np.float64)
    area_cima = np.bincount(lab, (Lm >= CIMA).astype(np.float64), minlength=n)
    peso = Lm.astype(np.float64) ** 2
    sw = np.bincount(lab, peso, minlength=n)
    ok = (area > 0) & (P > UMBRAL_ESTRELLA) & (sw > 0)
    sw = np.where(sw > 0, sw, 1.0)
    cx = np.bincount(lab, peso * xs, minlength=n) / sw
    cy = np.bincount(lab, peso * ys, minlength=n) / sw
    rgb = np.stack([np.bincount(lab, peso * c[ys, xs, k], minlength=n) / sw for k in range(3)], axis=1)
    con_cima = (P >= CIMA) & (area_cima > 0)
    q = np.where(con_cima, np.clip(area_cima / np.maximum(area, 1.0), 0.0, CIMA_Q_MAX), 0.0)
    A = np.power(2.0, q / (1.0 - q))
    sigma = np.sqrt(area / np.pi) / np.sqrt(2.0 * np.log(2.0 * A))
    usar_t = con_cima & (sw_t > 0)
    rgb = np.where(usar_t[:, None], rgb_t / np.where(sw_t > 0, sw_t, 1.0)[:, None], rgb)
    tope = np.maximum(rgb.max(axis=1), 1e-6)
    rgb = rgb / tope[:, None] * P[:, None]               # el color medio, llevado al pico
    return np.column_stack([cx, cy, sigma, rgb, A])[ok].astype(np.float32)


def beta_halo(halo):
    """
    El beta de Moffat del control «Halo de las estrellas» (0..1), o None para la
    campana de Gauss (halo 0): 1/beta va de 0 a 1/HALO_BETA_MIN, así el control
    es parejo (0,75 = beta 2, 1 = beta 1,5). Igual que en static/js/retoque.js.
    """
    q = float(np.clip(_float(halo, HALO_ESTRELLAS), 0.0, 1.0)) / HALO_BETA_MIN
    return None if q < 0.02 else 1.0 / q


def pintar_estrellas(cat, forma, tamano, halo=HALO_ESTRELLAS):
    """
    Pinta el catálogo (catalogo_estrellas) en una capa (H, W, 3) float [0, 1] con
    el tamaño 0..1: cada estrella con su anchura a media altura por el tamaño, de
    sigma = raíz((sigma·tamaño)² + SIGMA_MINIMA²), y su color (r, g, b) por la
    sobreexposición A, recortada a 1 canal a canal: las brillantes conservan la
    cima blanca y el color en el halo, y la cima encoge con la estrella (sin
    cima, A = 1, pico P = max(r, g, b)). Donde se solapan, manda la más brillante
    en ese píxel. Por debajo de TAMANO_PICO la luz baja con (tamaño/TAMANO_PICO)².
    La forma, según halo (0..1, beta_halo): con 0 una campana de Gauss hasta 3,5
    sigmas; si no, un perfil de Moffat (1 + r²/alfa²)^-beta con la misma media
    altura, de núcleo más picudo y halo que se apaga despacio, como las estrellas
    de un telescopio: la gaussiana dejaba bolitas (M 27, 25-oct-2026). Hasta
    donde baja de medio nivel de 8 bits. Igual que en static/js/retoque.js.
    """
    h, w = forma
    out = np.zeros((h, w, 3), np.float32)
    tamano = float(np.clip(tamano, 0.0, 1.0))
    if tamano <= 0.0 or len(cat) == 0:
        return out
    Lout = np.zeros((h, w), np.float32)
    apagado = (tamano / TAMANO_PICO) ** 2 if tamano < TAMANO_PICO else 1.0
    beta = beta_halo(halo)
    k50 = math.sqrt(2.0 ** (1.0 / beta) - 1.0) if beta else 1.0
    for x, y, s, r, g, b, A in np.asarray(cat, dtype=np.float32).reshape(-1, 7):
        P = float(max(r, g, b))
        if P <= 0:
            continue
        s2 = math.sqrt((float(s) * tamano) ** 2 + SIGMA_MINIMA ** 2)
        if beta:
            alfa = 1.1774 * s2 / k50                    # la misma media altura que la gaussiana
            luz = max(P * float(A) * apagado * 510.0, 1.0)
            R = min(int(math.ceil(alfa * math.sqrt(luz ** (1.0 / beta) - 1.0))), HALO_RADIO_PINTADO)
        else:
            R = int(math.ceil(3.5 * s2))
        xc, yc = int(round(float(x))), int(round(float(y)))
        x0, x1 = max(0, xc - R), min(w, xc + R + 1)
        y0, y1 = max(0, yc - R), min(h, yc + R + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        dx = np.arange(x0, x1, dtype=np.float32) - np.float32(x)
        dy = np.arange(y0, y1, dtype=np.float32) - np.float32(y)
        if beta:
            r2 = dy[:, None] ** 2 + dx[None, :] ** 2
            k = np.float32(float(A) * apagado) * (1.0 + r2 / np.float32(alfa * alfa)) ** np.float32(-beta)
        else:
            gx = np.exp(-(dx ** 2) / np.float32(2 * s2 * s2))
            gy = np.exp(-(dy ** 2) / np.float32(2 * s2 * s2))
            k = np.float32(float(A) * apagado) * gy[:, None] * gx[None, :]      # la luz por el color, sin recortar
        v = np.minimum(np.float32(P) * k, 1.0)
        ventana = Lout[y0:y1, x0:x1]
        mayor = v > ventana
        ventana[mayor] = v[mayor]
        f = k[mayor]
        bloque = out[y0:y1, x0:x1]
        bloque[mayor] = np.minimum(np.stack([f * r, f * g, f * b], axis=1), 1.0)
    return out


def reducir_estrellas(capa, tamano, cat=None, halo=HALO_ESTRELLAS):
    """
    La capa de estrellas con el tamaño 0..1: la original al 100 %; entre el 100 y
    el 85 % la original fundida con la pintada (con la forma de halo); por debajo,
    solo la pintada.
    """
    capa = np.clip(np.asarray(capa, dtype=np.float32), 0, 1)
    tamano = float(np.clip(tamano, 0.0, 1.0))
    if tamano >= 1.0:
        return capa
    if cat is None:
        cat = catalogo_estrellas(capa)
    pintada = pintar_estrellas(cat, capa.shape[:2], tamano, halo)
    a = float(np.clip((1.0 - tamano) / (1.0 - TAMANO_FUNDIDO), 0.0, 1.0))
    return (capa * (1.0 - a) + pintada * a).astype(np.float32)


# Sin estrellas, el fondo se modela con más detalle: una rejilla más fina en
# quitar_gradiente (sin estrellas la mediana de cada celda es limpia) para que
# se lleve las sombras de polvo y los restos del viñeteo, que la foto normal
# esconde detrás del campo de estrellas y que al subir el brillo salen como
# manchas de otro tono; y el suavizado del color y los huecos a esta escala.
# Hasta el 2-dic-2026 fue de 32: con celdas de 94 px el modelo seguía también a la
# parte débil de una nebulosa y se la llevaba. Nebulosa del Mago del 26-nov, la
# bruma de su derecha (rojo/azul en ADU a 80, 160, 240 y 320 px del borde): sin
# quitar gradiente 11,6/13,8 · 9,2/12,0 · 6,1/10,2 · 7,9/8,0; con la rejilla de 32,
# 8,0/7,3 · 5,0/4,5 · 1,8/2,8 · 4,2/1,3 (más de la mitad perdida: la nebulosa
# salía cortada de golpe); con la de 16, 12,1/12,9 · 9,2/10,5 · 5,8/8,3 · 7,5/5,7. El
# cielo de lejos queda con 0,56 ADU de desigualdad a gran escala en vez de 0,30; el
# salto está entre 24 y 32. Desde que quitar_gradiente toma las muestras solo del cielo
# de verdad (ver su comentario) la rejilla ya no decide cuánta nebulosa se pierde: con la
# de 16 esa bruma queda en 15,7/16,5 · 13,1/14,5 · 9,7/12,5 · 11,3/10,0 y con la de 32 en
# 13,7/13,6 · 11,1/11,2 · 7,9/8,8 · 9,6/6,2. Se queda en 16 hasta probarlo con más fotos.
REJILLA_SIN_ESTRELLAS = 16
REJILLA_CON_ESTRELLAS = 12    # con las estrellas en la foto (la de siempre)
REJILLAS_GRADIENTE = (4, 64)  # mínimo y máximo que admite el ajuste avanzado «rejilla_gradiente» del editor
SIGMA_SUAVIZADO_SIN_ESTRELLAS = 128.0
SIGMA_COLOR_SIN_ESTRELLAS = 64.0   # px (a resolución completa) de la gaussiana que alisa el color del cielo sin estrellas
CIELO_SIGMAS = 3.0            # sigmas del fondo a partir de las que un píxel no cuenta para medir el cielo
# Fuerza de la reducción de ruido desde la que el cielo se limpia del todo (color y huecos de
# gran escala). Antes iba en proporción a la fuerza: con 0,25 los huecos se rellenaban al 25 %
# y el apilado de la Hélice (17 min, 5 veces el ruido blanco a 16-32 px) quedaba moteado
FUERZA_CIELO_PLENA = 0.25
# Profundidad de un hueco del cielo, en sigmas robustas de su escala: hasta la primera es
# moteado y se rellena entero; desde la segunda es una nebulosa oscura y no se toca. Medido
# el 16-nov-2026 en zonas de 4 px: el moteado de la Hélice no pasa de 2,4 sigmas y las
# nebulosas oscuras de la Trompa de Elefante llegan a 4,7 (y se borraban sin este límite)
PROFUNDIDAD_RUIDO = 2.5
PROFUNDIDAD_REAL = 4.5


def pantalla(objeto, estrellas):
    """Mezcla «pantalla» (screen) de dos imágenes float [0, 1] del mismo tamaño."""
    return (1.0 - (1.0 - objeto) * (1.0 - estrellas)).astype(np.float32)


def estirar_capa_estrellas(U, curvas, balance=None, intensidad=0.0, compresion=0.0):
    """
    U: capa unscreen (H, W, 3) float 0..1 (las estrellas sobre negro, lineal).
    curvas: el dict que devuelve estirar_multiescala(devolver_curvas=True) para
    el objeto. balance: ganancias {"r", "b"} de balance_estrellas (el color de las
    estrellas se calibra con las mismas que el objeto, sin restar cielo: no lo
    tienen). Devuelve float32 (H, W, 3) en [0, 1], no lineal: cada estrella con
    el brillo que le daría la curva del detalle sobre el cielo y su color intacto.

    El estirado propio de las estrellas (panel «Estrellas aparte»), con los dos a 0
    el de siempre, el mismo que el objeto:
      intensidad -1..1: la luz de las estrellas se multiplica por 2^(2·intensidad)
                 antes de la curva (×4 a ×1/4): más o menos estrellas y más o menos
                 brillantes, sin tocar la nebulosa ni el fondo;
      compresion 0..1: el blanco de la curva sube del de la foto hacia el máximo
                 (como «Compresión de lo brillante», pero solo en las estrellas):
                 con 0 los núcleos de las brillantes se cortan en su tope y quedan
                 planos; con 1 nada se corta y conservan el perfil y el color hasta
                 el centro.
    """
    U = np.clip(np.asarray(U, dtype=np.float32), 0, 1)
    if balance:
        U = np.clip(U * np.array([balance["r"], 1.0, balance["b"]], dtype=np.float32), 0, 1)
    L = U.mean(axis=2)
    S = curvas["S_detalle"]
    m = np.float32(curvas["m"])
    compresion = float(np.clip(compresion or 0.0, 0.0, 1.0))
    if compresion > 0 and "fondo_objetivo" in curvas:
        S = CurvaFondo(float(m), curvas["sigma"], curvas["fondo_objetivo"], curvas["agresividad"], curvas["tipo"],
                       blanco=float(S.blanco ** (1.0 - compresion)), fondo_curva=curvas.get("fondo_curva"))
    ganancia_luz = np.float32(2.0 ** (2.0 * float(np.clip(intensidad or 0.0, -1.0, 1.0))))
    Ls = np.clip(S(m + L * ganancia_luz) - float(S(m)), 0, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        ganancia = np.where(L > 1e-6, Ls / np.maximum(L, 1e-6), 0.0).astype(np.float32)
    return np.clip(U * ganancia[..., None], 0, 1).astype(np.float32)


# Radio (sigma, px) del color compartido en la capa de estrellas. Con los 4 px de
# la foto normal, en un campo denso (M 17) se mezclaba el color de estrellas
# vecinas: la variedad de color bajaba un 17 %; con 1,5 px, un 6 %.
SIGMA_COLOR_CAPA = 1.5


# ── Halo de las estrellas saturadas en la capa sin estrellas ──
#
# StarNet se lleva el núcleo de una estrella brillante y deja en la capa «sin
# estrellas» su halo, que con un refractor y cámara de color es luz azul fuera de
# foco. En la Nebulosa del Mago del 26-nov, alrededor de una estrella saturada: 10
# ADU de azul entre 35 y 90 px del centro y todavía 2,5 a 150 px, con el doble de
# azul que una estrella blanca; la capa de estrellas acaba a 35 px. Ahí queda como
# si fuera objeto: se estira, conserva su color y el realce lo sube, y sale una
# bola azul del tamaño de la nebulosa. Un programa que no separa las estrellas lo
# deja como el resplandor de la estrella, que es lo que es.
#
# Un halo es redondo y cae hacia fuera; una nebulosa no. A cada estrella saturada
# (las que la capa de estrellas tiene a tope) se le mide en la capa sin estrellas
# el perfil radial, la mediana por anillos de cada canal sobre el cielo de
# alrededor (por sectores: ver más abajo), se obliga a que baje hacia fuera y se resta. La mediana no ve lo que
# solo ocupa parte del anillo, así que la nebulosa de al lado se queda. Lo que sí
# se llevaría es una nebulosa de reflexión redonda alrededor de la propia estrella
# (las Pléyades): para esos casos se apaga con halo_saturadas = false.
#
# No hace falta que la estrella esté saturada. En el mosaico del Alma y Corazón del
# 7-dic ninguna llegaba a 0,9 en 6 píxeles (las más brillantes, 0,8-0,99 de pico) y
# no se quitaba ningún halo, pero alrededor de las brillantes quedaban 5-10 ADU de
# verde y azul (2 de rojo) hasta unos 100 px, con un ruido de 3,8: las bolas azules.
# Ahora cuentan también las brillantes (HALO_BRILLANTE), con un radio menor: medidas
# hasta 320 px, las que están dentro de la nebulosa se la llevaban, porque la nebulosa
# alrededor de una estrella también baja hacia fuera (tres en el borde del Alma: un
# millón de ADU·px de rojo cada una); hasta 160 px, cuatro o cinco veces menos, y el
# halo se va igual (queda menos de 1 ADU).
#
# La mediana del anillo solo aguanta una nebulosa que ocupe menos de la mitad. En
# M 42 del 11-dic (36 × 20 s, para no quemar el núcleo) la nebulosa rodea casi entera
# al Trapecio y a la estrella de M 43: la mediana de cada anillo era nebulosa, y al
# restarla en todo el círculo de 320 px, en el lado oscuro (la boca del pez) quedaban
# miles de ADU por debajo del cielo, distintos en cada canal: manchas negras y
# blancas en el núcleo y una mancha naranja en M 43. Ahora cada anillo se parte en
# HALO_SECTORES sectores y el perfil es la mediana del sector más oscuro: el halo
# está en todas las direcciones y la nebulosa no, así que lo que no llega a todas
# se queda. Y por si una nebulosa sí rodea la estrella entera, la resta nunca deja
# un píxel más de HALO_TOLERANCIA_SIGMAS ruidos por debajo del cielo.

HALO_SATURADA = 0.9         # fracción de la capa de estrellas desde la que un píxel está saturado
HALO_BRILLANTE = 0.3        # desde aquí la estrella es brillante: su halo también se resta, hasta HALO_RADIO_BRILLANTE_PX
HALO_MIN_PX = 6             # píxeles juntos por encima del umbral para contar como estrella saturada (o brillante)
HALO_RADIO_PX = 320         # px a resolución completa: hasta dónde se mide y se resta el halo de una saturada
HALO_RADIO_BRILLANTE_PX = 160   # lo mismo para una brillante sin saturar
HALO_PASO_PX = 4            # anchura de cada anillo
HALO_RADIO_MIN_PX = 6       # por dentro de este radio el perfil es el del primer anillo
HALO_MAX_ESTRELLAS = 40     # como mucho, las más saturadas y después las más brillantes
HALO_SECTORES = 8           # sectores de cada anillo: el perfil es el del más oscuro
HALO_MIN_SECTOR_PX = 8      # píxeles de un sector para que cuente
HALO_TOLERANCIA_SIGMAS = 3.0   # la resta no baja un píxel de cielo - esto × el ruido del cielo de alrededor


def _tope_capa(capa_U):
    U = np.asarray(capa_U)
    return U.max(axis=0) if (U.ndim == 3 and U.shape[0] == 3 and U.shape[-1] != 3) else U.max(axis=2)


def estrellas_saturadas(capa_U, umbral=None):
    """
    [(x, y, píxeles por encima), ...] de las estrellas de la capa de estrellas (3, H, W)
    o (H, W, 3), fracción 0..1, con al menos HALO_MIN_PX píxeles juntos por encima de
    `umbral` (HALO_SATURADA si no se da: las saturadas); las mayores primero.
    """
    umbral = HALO_SATURADA if umbral is None else float(umbral)
    n, __, datos, centros = cv2.connectedComponentsWithStats((_tope_capa(capa_U) >= umbral).astype(np.uint8), connectivity=8)
    lista = [(float(centros[i][0]), float(centros[i][1]), int(datos[i, 4])) for i in range(1, n) if datos[i, 4] >= HALO_MIN_PX]
    lista.sort(key=lambda e: -e[2])
    return lista[:HALO_MAX_ESTRELLAS]


def estrellas_con_halo(capa_U):
    """
    [(x, y, radio en px a resolución completa), ...] de las estrellas a las que se les
    resta el halo: primero las saturadas (HALO_RADIO_PX) y después las brillantes
    (HALO_RADIO_BRILLANTE_PX), las mayores primero; como mucho HALO_MAX_ESTRELLAS.
    """
    tope = _tope_capa(capa_U)
    n, etiquetas, datos, centros = cv2.connectedComponentsWithStats((tope >= HALO_BRILLANTE).astype(np.uint8), connectivity=8)
    if n <= 1:
        return []
    saturados = np.bincount(etiquetas.ravel(), weights=(tope >= HALO_SATURADA).ravel().astype(np.float64), minlength=n)
    lista = []
    for i in range(1, n):
        if datos[i, 4] < HALO_MIN_PX:
            continue
        saturada = saturados[i] >= HALO_MIN_PX
        lista.append((not saturada, -int(saturados[i]), -int(datos[i, 4]), float(centros[i][0]), float(centros[i][1]),
                      float(HALO_RADIO_PX if saturada else HALO_RADIO_BRILLANTE_PX)))
    lista.sort()
    return [(x, y, r) for __, __, __, x, y, r in lista[:HALO_MAX_ESTRELLAS]]


def _sesgo_minimo(ruido, n, sectores):
    """
    Lo que el ruido baja la menor de `sectores` medianas de n píxeles (ruido: sigma
    de un píxel): la mediana tiene sigma 1,2533·ruido/raíz(n) y el mínimo de 8 cae de
    media 1,42 de esas sigmas por debajo. Se suma para que el sector más oscuro no
    deje sin restar un trozo de halo en los anillos pequeños.
    """
    if sectores < 2 or n < 1:
        return 0.0
    esperado = {2: 0.564, 3: 0.846, 4: 1.029, 5: 1.163, 6: 1.267, 7: 1.352, 8: 1.424}.get(sectores, 1.424)
    return esperado * 1.2533 * float(ruido) / np.sqrt(float(n))


def quitar_halos_saturadas(objeto, capa_U, escala=1.0):
    """
    Resta de la capa sin estrellas `objeto` (3, H, W), lineal, el halo de cada estrella
    saturada o brillante de `capa_U` (ver arriba). Devuelve (objeto nuevo, número de
    halos restados); el mismo `objeto` si no hay ninguna. escala: la de las capas.
    """
    estrellas = estrellas_con_halo(capa_U)
    if not estrellas:
        return objeto, 0
    salida = np.array(objeto, dtype=np.float32, copy=True)
    h, w = salida.shape[1:]
    paso = max(2.0, HALO_PASO_PX * float(escala))
    r_min = max(3.0, HALO_RADIO_MIN_PX * float(escala))
    for x, y, radio in estrellas:
        r_max = max(24.0, radio * float(escala))
        bordes = np.arange(r_min, r_max + paso, paso, dtype=np.float32)
        radios = 0.5 * (bordes[:-1] + bordes[1:])
        x0, x1 = int(max(0, x - r_max)), int(min(w, x + r_max + 1))
        y0, y1 = int(max(0, y - r_max)), int(min(h, y + r_max + 1))
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        r = np.hypot(xx - x, yy - y)
        anillo = np.clip(((r - r_min) / paso).astype(np.int32), -1, len(radios))       # -1 dentro, len fuera
        ns = HALO_SECTORES
        sector = (((np.arctan2(yy - y, xx - x) + np.pi) / (2 * np.pi)) * ns).astype(np.int32) % ns
        # Clave anillo·sectores + sector; los de dentro (-1) y los de fuera quedan en los extremos
        clave = (anillo * ns + sector).ravel()
        orden = np.argsort(clave, kind="stable")
        cortes = np.searchsorted(clave[orden], np.arange(len(radios) * ns + 1))
        fuera = (r >= 0.85 * r_max) & (r <= r_max)
        if int(fuera.sum()) < 50:
            continue
        sector_fuera = sector[fuera]
        for c in range(3):
            v = salida[c, y0:y1, x0:x1]             # una vista: se escribe en `salida`
            vf = v[fuera]
            # El cielo, igual que el perfil: el sector más oscuro del borde; y su ruido (MAD)
            trozos = [vf[sector_fuera == s] for s in range(ns)]
            trozos = [t for t in trozos if t.size >= HALO_MIN_SECTOR_PX] or [vf]
            oscuro = min(trozos, key=np.median)
            ruido = 1.4826 * float(np.median(np.abs(oscuro - np.median(oscuro))))
            cielo = float(np.median(oscuro)) + _sesgo_minimo(ruido, oscuro.size, len(trozos))
            plano = v.ravel()[orden]
            perfil = np.zeros(len(radios), np.float32)
            for k in range(len(radios)):
                medianas = [(float(np.median(plano[a:b])), b - a) for a, b in
                            ((cortes[k * ns + s], cortes[k * ns + s + 1]) for s in range(ns)) if b - a >= HALO_MIN_SECTOR_PX]
                if medianas:
                    m, npx = min(medianas)
                    perfil[k] = m + _sesgo_minimo(ruido, npx, len(medianas)) - cielo
            perfil = cv2.GaussianBlur(perfil.reshape(1, -1), (0, 0), 1.5, borderType=cv2.BORDER_REPLICATE).ravel()
            perfil = np.minimum.accumulate(np.clip(perfil, 0.0, None))         # no negativo y bajando hacia fuera
            modelo = np.interp(r.ravel(), radios, perfil, left=float(perfil[0]), right=0.0).reshape(r.shape)
            # Nunca más de HALO_TOLERANCIA_SIGMAS ruidos por debajo del cielo
            suelo = cielo - HALO_TOLERANCIA_SIGMAS * ruido
            v -= np.minimum(modelo.astype(np.float32), np.maximum(v - np.float32(suelo), 0.0))
    return salida, len(estrellas)


# ── Realce de lo débil (solo el objeto, con las estrellas aparte) ──
#
# Una nebulosa débil queda pegada al cielo: en la Nebulosa del Mago del 26-nov la
# parte exterior vale 10-20 ADU sobre un cielo de 1 800, lo mismo que el ruido de
# un píxel. Subirla con una curva sube también las estrellas débiles y el grano del
# cielo. Con las estrellas aparte se puede subir solo el objeto, y solo donde hay
# objeto: `peso_realce` decide dónde (lo que sobresale del cielo mirado a unos
# píxeles de escala, donde la nebulosa es clara y el ruido no) y `realzar`
# multiplica ahí lo que cada canal tiene por encima (o por debajo) del cielo.
# La ganancia es la misma en los tres canales, así el color no cambia, y se va
# apagando en lo brillante: el núcleo de M 42 no necesita ayuda. El navegador hace
# la misma cuenta con el peso que le manda el servidor (static/js/retoque.js).
#
# Nada de esto tiene un umbral. La primera versión (2-dic-2026) daba el peso entero
# a partir de 6 sigmas y nada por debajo de 2,5, y la misma ganancia a lo débil que
# a lo medio: forzando el realce la nebulosa salía de golpe de un cielo oscuro,
# como recortada, cuando en una foto estirada con una sola curva sale del fondo
# poco a poco. Ahora el peso crece despacio con la señal (la mitad a REALCE_Z0
# sigmas, sin llegar nunca a un tope brusco) y la ganancia cae pronto con el
# brillo: es una curva que levanta lo que apenas sobresale del cielo y deja lo
# demás, que es lo que hace un estirado más fuerte, pero sin las estrellas.

REALCE_GANANCIA = 3.0       # con el realce a 1, lo débil se multiplica por 1 + esto (menos de 8: la curva no se invierte)
REALCE_SIGMA_PX = 20.0      # px a resolución completa: la escala a la que se decide si hay objeto
REALCE_Z0 = 4.0             # sigmas del cielo (a esa escala) en los que el peso vale la mitad
REALCE_VECINDAD_PX = 60.0   # px a resolución completa: radio en el que se mira cuánto objeto hay alrededor
REALCE_VECINDAD = 0.12      # peso medio de la vecindad con el que una zona cuenta la mitad
REALCE_BORDE = 0.02         # fracción del lado, junto al borde de la foto, en la que el peso baja a 0
REALCE_BRILLO = 0.10        # exceso sobre el cielo (0..1) en el que la ganancia se queda en la mitad
# Campo lleno de nebulosa (3-dic-2026, Norteamérica y Pelícano del 19-nov y Trompa de Elefante
# del 13-nov). Ahí la mediana no es cielo sino nebulosa difusa, y el realce, que la tomaba por
# cielo, solo subía lo que sobresalía de ella: el Pelícano apenas se veía.
# Se reconoce porque el fondo suavizado se abre por debajo de la mediana mucho más que en un
# cielo normal: de la mediana al percentil REALCE_LLENO_PCT hay 0,30 y 0,53 veces el ruido de
# un píxel en esas dos y 0,13 y 0,12 en la del Mago y la del Alma. Entre REALCE_LLENO_DESDE y
# REALCE_LLENO_HASTA el cielo pasa poco a poco de la mediana a ese percentil (las nubes oscuras),
# y su sigma, que ya no se puede medir por debajo, a REALCE_SIGMA_LLENO veces el ruido (lo que
# mide en un cielo normal a la escala del realce). Tomar lo más oscuro de cada zona como cielo
# para quitar el gradiente, en cambio, se comía el halo del Mago
REALCE_LLENO_PCT = 10.0
REALCE_LLENO_DESDE = 0.16
REALCE_LLENO_HASTA = 0.24
REALCE_SIGMA_LLENO = 0.12
REALCE_MARGEN_LLENO = 0.05  # fracción del lado junto al borde que no cuenta para ese percentil (el borde del apilado)


def campo_lleno(muestra, centro, ruido):
    """
    Cuánto está la foto llena de nebulosa, de 0 (cielo normal) a 1, y el cielo de las
    nubes oscuras (percentil REALCE_LLENO_PCT). muestra: el exceso suavizado de
    peso_objeto (submuestreado); centro: su mediana; ruido: el de un píxel del fondo
    antes de limpiarlo, en las mismas unidades. Ver REALCE_LLENO_PCT.
    """
    h, w = muestra.shape
    n = int(REALCE_MARGEN_LLENO * min(h, w))
    dentro = muestra[n:h - n, n:w - n] if min(h, w) > 4 * n + 8 else muestra
    oscuro = float(np.percentile(dentro, REALCE_LLENO_PCT))
    r = (centro - oscuro) / max(float(ruido), 1e-9)
    t = float(np.clip((r - REALCE_LLENO_DESDE) / (REALCE_LLENO_HASTA - REALCE_LLENO_DESDE), 0.0, 1.0))
    return t, oscuro, r


def peso_objeto(exceso, escala=1.0, ruido=None):
    """
    Dónde hay objeto en una imagen sin estrellas: float32 (h, w) de 0 (cielo) a 1
    (objeto). exceso: (h, w), lo que el canal mayor tiene sobre el cielo (el mayor, no
    la media: una nebulosa de emisión solo sube en el rojo), en lineal o ya estirado;
    escala: la de la imagen (0.5 a media resolución). ruido: el de un píxel del fondo
    antes de reducirlo, en las unidades de exceso; con él se reconoce un campo lleno
    de nebulosa (campo_lleno) y el cielo pasa a ser lo más oscuro, no la mediana.

    Dos cosas, las dos graduales. Cuánto se sale del ruido lo que sobresale del
    cielo, suavizado a REALCE_SIGMA_PX: una nebulosa débil no se distingue píxel a
    píxel (la parte exterior de la del Mago vale lo que el ruido de un píxel) pero a
    20 px sí; el peso es z² / (z² + REALCE_Z0²), que crece despacio y sin escalón. Y
    cuánto objeto hay alrededor: el cielo sin estrellas tiene un moteado de manchas de
    20 a 60 px que también se sale del ruido (su cola por arriba es larga) y, realzado,
    queda como islas grises por toda la foto (Nebulosa del Mago: sin mirar alrededor
    y medido en la imagen ya estirada, el 17 % del cielo). Una mancha suelta tiene
    cielo alrededor y una nebulosa no. Junto al borde de la foto el peso baja a 0:
    ahí acaba el apilado y siempre sobresale algo.
    """
    exceso = np.asarray(exceso, dtype=np.float32)
    suave = cv2.GaussianBlur(exceso, (0, 0), max(1.5, REALCE_SIGMA_PX * float(escala)))
    muestra = suave[::3, ::3]
    centro = float(np.median(muestra))
    bajos = muestra[muestra < centro]           # el ruido, medido solo por debajo: por arriba está el objeto
    sigma = 1.4826 * float(np.median(centro - bajos)) if bajos.size > 100 else 0.0
    if ruido:
        t, oscuro, r = campo_lleno(muestra, centro, ruido)
        log.debug("realce: campo lleno de nebulosa %.2f (%.2f ruidos de la mediana a lo oscuro)", t, r)
        if t > 0:
            centro += t * (oscuro - centro)
            sigma += t * (REALCE_SIGMA_LLENO * float(ruido) - sigma)
    if sigma <= 0:
        return np.zeros(exceso.shape, np.float32)
    z = np.clip((suave - centro) / sigma, 0.0, None)
    peso = z * z / (z * z + REALCE_Z0 * REALCE_Z0)
    alrededor = cv2.GaussianBlur(peso, (0, 0), max(2.0, REALCE_VECINDAD_PX * float(escala)))
    peso = peso * alrededor / (alrededor + REALCE_VECINDAD)
    h, w = peso.shape
    n = int(REALCE_BORDE * max(h, w))
    if n >= 2 and min(h, w) > 4 * n:
        rampa = np.linspace(0.0, 1.0, n, dtype=np.float32)
        peso[:n, :] *= rampa[:, None]
        peso[-n:, :] *= rampa[::-1, None]
        peso[:, :n] *= rampa[None, :]
        peso[:, -n:] *= rampa[None, ::-1]
    return peso.astype(np.float32)


def peso_realce(f, fondo=None, escala=1.0):
    """
    El peso del realce: peso_objeto de la base del objeto sin estrellas f (float
    [0, 1], la que devuelve color_base). fondo: el nivel del cielo por canal
    (fondo_cielo); escala: la de la imagen.
    """
    f = np.asarray(f, dtype=np.float32)
    fondo = fondo_cielo(f) if fondo is None else np.asarray(fondo, dtype=np.float32)
    return peso_objeto((f - fondo.reshape(1, 1, 3)).max(axis=2), escala)


def realzar(f, peso, cantidad, fondo):
    """
    Sube lo débil del objeto: cada canal se aleja del cielo `fondo` (por canal) por
    1 + cantidad·REALCE_GANANCIA·peso / (1 + (D / REALCE_BRILLO)²), con D lo que el
    canal mayor tiene sobre el cielo. cantidad 0..1 (0 = nada); peso: el de
    peso_realce. Devuelve float32 [0, 1].
    """
    c = float(np.clip(_float(cantidad, 0.0), 0, 1))
    if c < 1e-3 or peso is None:
        return f
    fondo = np.asarray(fondo, dtype=np.float32).reshape(1, 1, 3)
    d = np.asarray(f, dtype=np.float32) - fondo
    D = np.clip(d.max(axis=2), 0.0, None) / REALCE_BRILLO
    g = 1.0 + c * REALCE_GANANCIA * np.asarray(peso, dtype=np.float32) / (1.0 + D * D)
    return np.clip(fondo + d * g[..., None], 0, 1).astype(np.float32)


def capa_estrellas_base(capa, ajustes):
    """
    La capa de estrellas estirada, lista para los ajustes rápidos: un solo color
    por estrella (como en color_base) y la máscara de dónde hay estrella.
    Devuelve (capa float32 [0, 1], mascara 0..1).
    """
    capa = np.clip(np.asarray(capa, dtype=np.float32), 0, 1)
    gris = np.clip(capa.mean(axis=2) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    mascara = cv2.GaussianBlur((gris > 2).astype(np.float32), (0, 0), 1.0)
    if _bool(ajustes.get("color_estrellas_uniforme", True)):
        capa = color_estrellas_uniforme(capa, mascara, sigma_px=SIGMA_COLOR_CAPA, cociente=True)
    return capa, mascara


def ajustes_rapidos_capas(f, capa, ajustes, fondo=None, peso=None, escala=1.0):
    """
    Los ajustes rápidos con las estrellas aparte, en este orden (el navegador
    hace lo mismo, static/js/retoque.js, modo capas): sobre el objeto,
    temperatura, brillo, realce de lo débil (ajustes["realce"], con `peso` el mapa
    del objeto que devuelve procesar_capas; si no viene se mide aquí con
    peso_realce, a la `escala` de la imagen), SCNR y saturación general (con el color selectivo del
    cuentagotas, que no toca las estrellas); sobre la capa de estrellas,
    temperatura (sobre negro) y brillo, el SCNR si scnr_estrellas, su propia
    saturación y sus propias curvas (curvas_estrellas; el tamaño, 0..100 %, va
    antes de todo: la capa se vuelve a pintar con reducir_estrellas y su
    catálogo); pantalla de las dos y, al final, las curvas de la foto.
    """
    realce = float(np.clip(_float(ajustes.get("realce"), 0.0), 0, 1))
    if fondo is None:
        # Con el peso del realce, el cielo es donde no hay objeto (fondo_cielo); el editor
        # manda al navegador este mismo nivel
        fondo = fondo_cielo(f, peso)
    if realce >= 1e-3 and peso is None:
        peso = peso_realce(f, fondo, escala)
    f = temperatura_color(f, ajustes.get("temperatura", 0.0), fondo=fondo)
    f = brillo_general(f, ajustes.get("brillo", 0.0))
    if realce >= 1e-3:
        # El cielo tras la temperatura (que gira alrededor de él) y el brillo
        cielo = brillo_general(np.asarray(fondo, dtype=np.float32).reshape(1, 1, 3), ajustes.get("brillo", 0.0)).reshape(3)
        f = realzar(f, peso, realce, cielo)
    f = scnr_verde(f, ajustes.get("scnr", 0.8))
    freno = _bool(ajustes.get("freno_saturacion"), True)
    f = saturar(f, ajustes.get("saturacion", 1.5), colores=ajustes.get("colores"), freno=freno)     # el color selectivo, solo en el objeto
    try:
        tamano = float(np.clip(float(ajustes.get("tamano_estrellas", TAMANO_ESTRELLAS)), 0, 100)) / 100.0
    except (TypeError, ValueError):
        tamano = 1.0
    c = reducir_estrellas(capa, tamano, halo=ajustes.get("halo_estrellas", HALO_ESTRELLAS))
    c = temperatura_color(c, ajustes.get("temperatura", 0.0), fondo=np.zeros(3, dtype=np.float32))
    c = brillo_general(c, ajustes.get("brillo", 0.0))
    if _bool(ajustes.get("scnr_estrellas", True)):
        c = scnr_verde(c, ajustes.get("scnr", 0.8))
    sat_e = ajustes.get("saturacion_estrellas")
    c = saturar(c, ajustes.get("saturacion", 1.5) if sat_e is None else sat_e, freno=freno)
    c = aplicar_curvas(c, ajustes.get("curvas_estrellas"))     # las curvas propias de las estrellas, antes de juntarlas
    out = pantalla(f, c)
    return aplicar_curvas(out, ajustes.get("curvas"))


def procesar_capas(objeto_lineal, capa_U, n_fotos=1, ajustes=None, escala=1.0, progreso=None, balance=None, solo_base=False):
    """
    Como procesar(), pero con las estrellas aparte: objeto_lineal es el apilado
    sin estrellas (3, H, W) o (H, W, 3) en ADU y capa_U la capa unscreen del mismo
    tamaño (fracción 0..1), las dos de estrellas_aparte.separar. balance: el de
    balance_estrellas medido en el apilado ORIGINAL (en el objeto ya no hay
    estrellas con que medirlo; None deja el color sin calibrar).
    Devuelve uint8 (h, w, 3) RGB. Con solo_base, (base del objeto float32 [0, 1],
    capa de estrellas float32 [0, 1], mascara de estrellas, peso del realce del
    objeto float32 (h, w) 0..1): lo que el editor manda al navegador para que haga
    él los ajustes rápidos y la pantalla.
    """
    ajustes = ajustes or leer_config()
    U = np.asarray(capa_U, dtype=np.float32)
    if U.ndim == 3 and U.shape[0] == 3:
        U = np.transpose(U, (1, 2, 0))
    if escala != 1.0:
        h, w = U.shape[:2]
        U = cv2.resize(U, (max(8, int(w * escala)), max(8, int(h * escala))), interpolation=cv2.INTER_AREA)
    rgbf, curvas, peso = _estirar_objeto(objeto_lineal, ajustes, escala, progreso, balance, sin_estrellas=True)
    capa = estirar_capa_estrellas(U, curvas, balance, intensidad=_float(ajustes.get("intensidad_estrellas"), 0.0),
                                  compresion=_float(ajustes.get("compresion_estrellas"), 0.0))
    f, __, __ = color_base(rgbf, ajustes)
    capa, mascara = capa_estrellas_base(capa, ajustes)
    if solo_base:
        return f, capa, mascara, peso
    out = ajustes_rapidos_capas(f, capa, ajustes, peso=peso, escala=escala)
    return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8)


# ─────────────────────────────────────────────────────────────────────────────
#  Pipeline completo
# ─────────────────────────────────────────────────────────────────────────────

# Sub-fases del procesado y la fracción del tiempo total que se lleva cada una
# (medidas en la vista previa; la reducción de ruido es la que manda). Sirven
# para que la web pinte el progreso dentro de la fase "estirando" del apilador.
SUBFASES = (("gradiente", 0.05), ("ruido", 0.35), ("nitidez", 0.10), ("estirando", 0.20), ("contraste", 0.12), ("color", 0.18))


def rejilla_gradiente(ajustes, sin_estrellas=False):
    """
    Celdas por lado del modelo del gradiente: la del ajuste avanzado «rejilla_gradiente»
    del editor (REJILLAS_GRADIENTE) o, sin él o con 0, la de serie: REJILLA_SIN_ESTRELLAS
    con las estrellas aparte y REJILLA_CON_ESTRELLAS con ellas en la foto.
    """
    try:
        pedida = int(float((ajustes or {}).get("rejilla_gradiente") or 0))
    except (TypeError, ValueError):
        pedida = 0
    if pedida >= REJILLAS_GRADIENTE[0]:
        return min(pedida, REJILLAS_GRADIENTE[1])
    return REJILLA_SIN_ESTRELLAS if sin_estrellas else REJILLA_CON_ESTRELLAS


def escala_resto_gradiente(ajustes):
    """GRADIENTE_ESCALA_RESTO con la rejilla automática; 0 si se eligió una a mano."""
    try:
        pedida = int(float((ajustes or {}).get("rejilla_gradiente") or 0))
    except (TypeError, ValueError):
        pedida = 0
    return 0.0 if pedida >= REJILLAS_GRADIENTE[0] else GRADIENTE_ESCALA_RESTO


def _fondo_restado(rgb, sin_gradiente, celdas_objeto, escala):
    """
    Lo que enseña «Ver el fondo que se resta» del editor en vez de la foto: el modelo del
    gradiente (rgb - sin_gradiente) con sus diferencias ampliadas 3 veces y una línea clara
    alrededor de las celdas que se toman por objeto (las que no dan muestras al modelo). Si
    ahí se ve la nebulosa, el modelo se la está llevando. Lleva encima el grano fino de la
    foto: sin grano el estirado, que pone el negro según el ruido, lo dejaría todo blanco o negro.
    """
    modelo = rgb - sin_gradiente
    modelo = (modelo - np.median(modelo[::4, ::4].reshape(-1, 3), axis=0).reshape(1, 1, 3)) * 3.0
    grano = sin_gradiente - cv2.GaussianBlur(sin_gradiente, (0, 0), max(2.0, 12.0 * escala))
    fondo = (modelo + np.median(sin_gradiente[::4, ::4].reshape(-1, 3), axis=0).reshape(1, 1, 3) + grano).astype(np.float32)
    if celdas_objeto is not None and celdas_objeto.any():
        zona = cv2.resize(celdas_objeto.astype(np.uint8), (fondo.shape[1], fondo.shape[0]), interpolation=cv2.INTER_NEAREST)
        grosor = max(3, int(round(8 * escala)))
        linea = cv2.morphologyEx(zona, cv2.MORPH_GRADIENT, np.ones((grosor, grosor), np.uint8)).astype(bool)
        fondo[linea] += 10.0 * float(grano.std())
    return fondo


def _estirar_objeto(cubo_lineal, ajustes, escala, progreso, balance, sin_estrellas=False):
    """
    Del cubo lineal a la imagen estirada con el contraste local, en float [0, 1]:
    los pasos 1 a 4 de la cabecera. Devuelve (rgbf, curvas, peso), con `curvas` el
    dict de estirar_multiescala(devolver_curvas=True) (None con el STF) y `peso` el
    mapa de dónde hay objeto (peso_objeto, medido en lineal con el ruido ya reducido,
    que es donde mejor se distingue lo débil: estirado, el ruido del cielo se
    infla) o None con estrellas. sin_estrellas: la imagen es el objeto sin estrellas
    (procesar_capas): sin nitidez y con el color del fondo suavizado a gran escala.
    """
    inicio = {}
    acumulado = 0.0
    for nombre, peso in SUBFASES:
        inicio[nombre] = acumulado
        acumulado += peso
    pesos = dict(SUBFASES)

    def avisar(subfase, dentro=0.0):
        if progreso:
            try:
                progreso(subfase, inicio[subfase] + pesos[subfase] * float(dentro))
            except Exception:
                pass
    rgb = np.asarray(cubo_lineal, dtype=np.float32)
    if rgb.ndim == 3 and rgb.shape[0] == 3:
        rgb = np.transpose(rgb, (1, 2, 0))
    if escala != 1.0:
        h, w = rgb.shape[:2]
        rgb = cv2.resize(rgb, (max(8, int(w * escala)), max(8, int(h * escala))), interpolation=cv2.INTER_AREA)

    avisar("gradiente")
    if ajustes.get("gradiente", True):
        # Sin estrellas, una rejilla algo más fina (ver REJILLA_SIN_ESTRELLAS). El objeto no da
        # muestras al modelo (ver quitar_gradiente). Protegerlo además con un halo fijo de
        # 160 px alrededor (2-dic-2026, la del Mago) dejaba un disco con la forma de ese halo
        rejilla = rejilla_gradiente(ajustes, sin_estrellas)
        resto = escala_resto_gradiente(ajustes)
        modelo = modelo_gradiente(ajustes)
        con_rejilla = None
        if modelo == "automatico" and not sin_estrellas:
            modelo = "rejilla"          # con las estrellas en la foto no se distingue (MODELOS_GRADIENTE)
        if modelo == "automatico":
            # La rejilla y, si lo que deja es un campo lleno de nebulosa, el polinomio (MODELOS_GRADIENTE)
            con_rejilla = quitar_gradiente(rgb, rejilla=rejilla, devolver_objeto=True, escala_resto=resto)
            r = lleno_de_nebulosa(con_rejilla[0], escala, float(sigma_fondo_referencia(con_rejilla[0], escala)) * 65535.0)
            zona = float(con_rejilla[1].mean()) if con_rejilla[1] is not None else 0.0
            modelo = "polinomio" if r >= GRADIENTE_AUTO_LLENO and zona < GRADIENTE_AUTO_ZONA else "rejilla"
            log.info("gradiente automático: %s (campo lleno de nebulosa %.2f, objeto en el %.0f %% de las celdas; "
                     "polinomio desde %.2f y con menos del %.0f %%)", modelo, r, 100 * zona, GRADIENTE_AUTO_LLENO, 100 * GRADIENTE_AUTO_ZONA)
        _ULTIMO.gradiente = modelo
        if modelo == "polinomio":
            # Polinomio de grado 4 (MODELOS_GRADIENTE): la rejilla no cuenta
            sin_gradiente, celdas_objeto = quitar_gradiente_polinomio(rgb, devolver_objeto=True)
        elif modelo == "sin_muestras":
            sin_gradiente, celdas_objeto = quitar_gradiente_sin_muestras(rgb, devolver_objeto=True)
        elif con_rejilla is not None:
            sin_gradiente, celdas_objeto = con_rejilla
        else:
            sin_gradiente, celdas_objeto = quitar_gradiente(rgb, rejilla=rejilla, devolver_objeto=True, escala_resto=resto)
        if _bool(ajustes.get("ver_fondo_gradiente"), False):
            rgb = _fondo_restado(rgb, sin_gradiente, celdas_objeto, escala)
        else:
            rgb = sin_gradiente
        if (_bool(ajustes.get("croma_fondo"), CROMA_FONDO) and modelo == "rejilla"
                and not _bool(ajustes.get("ver_fondo_gradiente"), False)):
            # El color del fondo por zonas, después del brillo (ver CROMA_REJILLA). Solo con la
            # rejilla: el polinomio y el sin muestras se eligen en campos llenos de nebulosa, donde
            # no queda cielo con el que medir el color (la Trompa pasaba de roja a morada entera)
            rgb = corregir_croma_fondo(rgb)
    else:
        _ULTIMO.gradiente = None
    # Sin estrellas no se aplana: la rejilla fina ya se lleva las sombras de polvo y el
    # aplanado (pensado para una foto con estrellas) dejaba manchas al guardar (Pacman, 24-oct-2026)
    if ajustes.get("aplanar", False) and not sin_estrellas:
        rgb = aplanar_fondo(rgb, float(ajustes.get("escala_aplanado", 0.16)))
    if isinstance(balance, str):
        balance = balance_estrellas(rgb)
    if balance:
        log.debug("color: R x%.2f, B x%.2f (%d estrellas)", balance["r"], balance["b"], balance.get("n", 0))
    rgb = calibrar_color(rgb, balance)

    # Los dos estirados ponen el punto negro según el ruido del fondo: se mide
    # ANTES de reducirlo, para que el estirado sea el mismo con cualquier fuerza
    # de ruido (medido en la imagen limpia, el negro se pegaría al cielo)
    stf = str(ajustes.get("estirado", "multiescala")).lower() == "stf"
    if stf:
        # Estirado clásico (STF enlazado de AutoStrechSTF, el sistema anterior a
        # sep-2026): lo ofrece el editor de la galería para comparar con el nuevo.
        # Mismos parámetros que apply_stf_color(linked=True, neutralizar=True)
        from AutoStrechSTF import calcular_parametros_stf, aplicar_parametros_stf
        parametros_stf = calcular_parametros_stf(neutralizar_fondo(rgb).mean(axis=2), clipping=0.0018, target_median=0.10)
    else:
        sigma = sigma_fondo_referencia(rgb, escala)

    avisar("ruido")
    rgb = reducir_ruido(rgb, ajustes.get("ruido", 0.5), progreso=lambda f: avisar("ruido", f))
    # Moteado de gran escala del cielo: sin estrellas, color y huecos; con ellas, solo los
    # huecos (con una curva que suba el negro se veían como zonas oscuras de 20-40 px por
    # todo el cielo: Hélice del 13-nov-2026, con y sin estrellas aparte)
    rgb = suavizar_fondo_sin_estrellas(rgb, ajustes.get("ruido", 0.5), escala_imagen=escala,
                                       sigma_px=SIGMA_SUAVIZADO_SIN_ESTRELLAS, con_estrellas=not sin_estrellas)
    peso = None
    if sin_estrellas:
        # El ruido de antes de limpiar, en ADU, para reconocer un campo lleno de nebulosa
        peso = peso_objeto((rgb - np.median(rgb[::4, ::4].reshape(-1, 3), axis=0).reshape(1, 1, 3)).max(axis=2), escala,
                           ruido=None if stf else float(sigma) * 65535.0)

    # Nitidez (deconvolución) en lineal, con el ruido ya reducido y antes de
    # estirar; 0 (lo normal) no hace nada. Sin estrellas no hay con qué medir la PSF.
    avisar("nitidez")
    try:
        nitidez = float(ajustes.get("nitidez", 0) or 0)
    except (TypeError, ValueError):
        nitidez = 0.0
    if nitidez > 0 and not sin_estrellas:
        rgb = deconvolucionar(rgb, nitidez, progreso=lambda f: avisar("nitidez", f), escala=escala)

    # Neutralización + estirado, en coma flotante; de aquí al final todo sigue
    # así y se cuantiza a 8 bits una sola vez, al salir de color()
    avisar("estirando")
    curvas = None
    if stf:
        rgbf = aplicar_parametros_stf(neutralizar_fondo(rgb), *parametros_stf).astype(np.float32)
        if sin_estrellas:
            # Para estirar la capa de estrellas hace falta una curva: la del multiescala con los ajustes
            L = np.clip(neutralizar_fondo(rgb) / 65535.0, 0, None).mean(axis=2)
            m, s = estadistica_fondo(L)
            S = CurvaFondo(m, sigma_fondo(rgb) or s, float(ajustes.get("fondo_objetivo", 0.13)),
                           float(ajustes.get("agresividad", 0.7)), str(ajustes.get("curva", "gamma")).lower(),
                           fondo_curva=fondo_curva_estilo(ajustes))
            curvas = {"m": float(m), "sigma": float(s), "S_detalle": S, "S_curva": S,
                      "fondo_objetivo": float(ajustes.get("fondo_objetivo", 0.13)),
                      "fondo_curva": fondo_curva_estilo(ajustes),
                      "agresividad": float(ajustes.get("agresividad", 0.7)), "tipo": S.tipo}
    else:
        rgbf, curvas = estirar_multiescala(rgb, ajustes, escala_imagen=escala, sigma=sigma,
                                           progreso=lambda f: avisar("estirando", f), devolver_curvas=True)
    avisar("contraste")
    rgbf = contraste_local(rgbf, ajustes.get("contraste", 0.5), proteger_cielo=sin_estrellas)
    avisar("color")
    return rgbf, curvas, peso


def procesar(cubo_lineal, n_fotos=1, ajustes=None, escala=1.0, progreso=None, balance="auto", solo_base=False):
    """
    cubo_lineal: (3, H, W) o (H, W, 3) float lineal (el apilado).
    escala: 0.5 para la vista previa (4 veces más rápido), 1.0 para guardar.
    progreso(subfase, fraccion): opcional; se llama al empezar cada paso (y
    dentro del estirado) con la fracción 0..1 del procesado completo.
    balance: el de balance_estrellas() medido en el campo completo, cuando lo
    que llega aquí es un recorte de zoom; "auto" lo mide en la propia imagen y
    None deja el color como antes (fondo igualado multiplicando).
    Devuelve uint8 (h, w, 3) RGB listo para JPG. Con solo_base, se para antes
    de los ajustes rápidos y devuelve (base float32 [0, 1], estrellas, pequenas),
    lo que el editor de la galería manda al navegador para que los haga él.
    """
    ajustes = ajustes or leer_config()
    rgbf, __, __ = _estirar_objeto(cubo_lineal, ajustes, escala, progreso, balance)
    if solo_base:
        return color_base(rgbf, ajustes)
    return color(rgbf, ajustes)
