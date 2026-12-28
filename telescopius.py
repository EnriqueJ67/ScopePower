# telescopius.py
#
# Planificar en Telescopius (https://telescopius.com) y fotografiar en ScopePower: los objetos
# de una lista de Telescopius pasan al plan de la noche con su encuadre (centro y giro).
#
# Dos caminos, como en Touch-N-Stars:
#
#   - El CSV que exporta Telescopius de una lista (Lists > Export). Sin clave ni Internet.
#     No es un CSV del todo correcto y aquí se lee con manga ancha: saltos de línea mezclados,
#     campos entre comillas con comas o saltos de línea (las notas), la comilla de los segundos
#     sin escapar en RA/Dec (01h 33' 51""), el grado como º (U+00BA) y muchas celdas vacías.
#   - La API (https://api.telescopius.com/v1.0) con la clave de cada usuario, que se guarda en
#     secretos.ini (telescopius_clave): /targets/lists da las listas y /targets/lists/<id> sus
#     objetos, con coordinates.ra en horas y coordinates.dec en grados.
#
# «Position Angle (East)» es el giro del encuadre que se dibujó en Telescopius (grados desde
# el norte hacia el este); se guarda en el objeto del plan como "giro".
#
# Cometas, asteroides, planetas y la Luna se mueven: las coordenadas de la lista solo valen el día
# en que se exportó. De esos se toma el nombre (campo "cuerpo") y la posición la calcula ScopePower
# en el momento del GoTo; si no sabe calcularla, el objeto no entra en el plan y se dice por qué.
# El Sol no entra nunca.
#
# Sin Flask (se prueba en seco con herramientas/probar_telescopius.py).

import re
import csv
import io
import logging

import requests
from unidecode import unidecode

from idioma import _

log = logging.getLogger(__name__)

URL_API = "https://api.telescopius.com/v1.0"
TIEMPO_ESPERA = 15

# Cabeceras del CSV (en minúsculas y con los espacios normalizados) → campo. Salen en el idioma de la
# web de Telescopius; los tipos de objeto, siempre en inglés.
_COLUMNAS = {
    "catalogo": ["catalogue entry", "catalog entry", "catalogue", "catalog", "entrada de catálogo"],
    "nombre_comun": ["familiar name", "common name", "name", "nombre común"],
    "alternativas": ["alternative entries", "entradas alternativas"],
    "etiqueta": ["label", "etiqueta"],
    "tipo": ["type", "object type", "tipo"],
    "ra": ["right ascension (j2000)", "right ascension", "ra (j2000)", "ra", "ascensión recta (j2000)"],
    "dec": ["declination (j2000)", "declination", "dec (j2000)", "dec", "declinación (j2000)"],
    "tamano": ["size", "tamaño"],
    "notas": ["notes", "note", "notas"],
    "giro": ["position angle (east)", "position angle", "rotation", "ángulo de rotación (este)"],
}
_GRADO = "°º"


# Tipos de Telescopius (en inglés) → los de ScopePower, para el icono y el procesado
_TIPOS = [("planetary", "Nebulosa planetaria"), ("supernova", "Resto de supernova"), ("dark", "Nebulosa oscura"),
          ("globular", "Cúmulo globular"), ("open cluster", "Cúmulo abierto"), ("cluster", "Cúmulo abierto"),
          ("galax", "Galaxia"), ("nebula", "Nebulosa"),
          ("hii region", "Nebulosa"), ("h ii region", "Nebulosa"), ("herbig", "Nebulosa"), ("comet", "Cometa")]

# Cuerpos del sistema solar: por el tipo (palabras enteras: «Planetary Nebula» y «Cometary Globule» no lo
# son) o, si el tipo no dice nada, por el nombre
_TIPO_MOVIL = re.compile(r"\b(comet|asteroid|(minor |dwarf )?planet|moon|sun|solar system)s?\b")
_DESIGNACION_COMETA = re.compile(r"^(\d+[PDI]\b|[CPDXAI]/-?\d+ ?[A-Z])")
_CUERPOS = {"sol": "sol", "sun": "sol", "luna": "luna", "moon": "luna", "mercurio": "mercurio", "mercury": "mercurio",
            "venus": "venus", "marte": "marte", "mars": "marte", "jupiter": "jupiter", "saturno": "saturno",
            "saturn": "saturno", "urano": "urano", "uranus": "urano", "neptuno": "neptuno", "neptune": "neptuno"}


def tipo_scopepower(tipo):
    t = unidecode(str(tipo or "")).lower()
    # «Open Cluster with Nebula» (tipo nuevo de nov-2026): se procesa como nebulosa, igual que en
    # catalogo_offline (M 42 cargaba el preset «Cúmulos»)
    if "nebulosity" in t or ("nebul" in t and ("cluster" in t or "cumulo" in t)):
        return "Nebulosa"
    for clave, nuestro in _TIPOS:
        if clave in t:
            return nuestro
    return ""


def cuerpo_movil(nombres, tipo):
    """
    None si es de cielo profundo. Si es del sistema solar: "sol", "luna", "marte"... o, para cometas,
    asteroides y demás, la lista de nombres con los que buscarlo.
    """
    nombres = [str(n).strip() for n in nombres if str(n or "").strip()]
    t = unidecode(str(tipo or "")).lower()
    if not _TIPO_MOVIL.search(t):
        if tipo_scopepower(tipo):
            return None
        if not any(unidecode(n).lower() in _CUERPOS or _DESIGNACION_COMETA.match(n) for n in nombres):
            return None
    for n in nombres:
        if unidecode(n).lower() in _CUERPOS:
            return _CUERPOS[unidecode(n).lower()]
    if re.search(r"\bsun\b", t):
        return "sol"
    # La luna de otro planeta no se busca: Europa o Ío son también asteroides
    return nombres if nombres and not re.search(r"\bmoons?\b", t) else [""]


def situar_cuerpos(objetos, resolver):
    """
    Cambia los objetos con "cuerpo" por su ficha con efemérides. `resolver(cuerpo)` -> {"nombre", "ra_h",
    "dec_deg", "tipo", "dinamico"} o None. Devuelve (objetos, [{"nombre", "motivo"} de los que no entran]).
    """
    salida, omitidos = [], []
    for o in objetos:
        cuerpo = o.get("cuerpo")
        if not cuerpo:
            salida.append(o)
            continue
        if cuerpo == "sol":
            omitidos.append({"nombre": o["nombre"], "motivo": _("al Sol no se va con el plan")})
            continue
        ficha = resolver(cuerpo)
        if not ficha or not ficha.get("dinamico"):
            omitidos.append({"nombre": o["nombre"], "motivo": _("se mueve y no sé calcular dónde estará")})
            continue
        nuevo = {k: v for k, v in o.items() if k != "cuerpo"}
        nuevo.update({k: ficha[k] for k in ("nombre", "ra_h", "dec_deg", "tipo", "dinamico")})
        salida.append(nuevo)
    return salida, omitidos


class ErrorTelescopius(Exception):
    """Fallo con un mensaje para enseñar tal cual (clave mala, sin red, CSV que no es de Telescopius)."""


# ─────────────────────────────────────────────────────────────────────────────
#  CSV exportado
# ─────────────────────────────────────────────────────────────────────────────

def _registros(texto, separador):
    """Parte el CSV en registros: un salto de línea solo separa fuera de comillas, y una comilla
    solo abre campo si es lo primero del campo (en RA/Dec va suelta, para los segundos)."""
    registros, campos, actual, entre_comillas = [], [], [], False
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if c == '"':
            if entre_comillas and i + 1 < n and texto[i + 1] == '"':
                actual.append('"')
                i += 1
            elif entre_comillas:
                entre_comillas = False
            elif not actual:
                entre_comillas = True
            else:
                actual.append(c)
        elif not entre_comillas and c in "\r\n":
            if c == "\r" and i + 1 < n and texto[i + 1] == "\n":
                i += 1
            campos.append("".join(actual).strip())
            registros.append(campos)
            campos, actual = [], []
        elif not entre_comillas and c == separador:
            campos.append("".join(actual).strip())
            actual = []
        else:
            actual.append(c)
        i += 1
    campos.append("".join(actual).strip())
    registros.append(campos)
    return [r for r in registros if any(r)]


def _sexagesimal(valor):
    """'21h 38\\' 59""' / '-12º 30\\' 00"' / '+30:39:37' / '5.5' → número con signo, o None."""
    valor = str(valor or "").strip()
    if not valor:
        return None
    negativo = valor[0] in "-−"
    valor = re.sub(r'^[+\-−]', "", valor).replace(",", ".")
    valor = re.sub(r'"+$', "", valor)
    valor = re.sub(rf"[hdm'\"{_GRADO}:]", " ", valor)
    partes = valor.split()
    if not 1 <= len(partes) <= 3:
        return None
    try:
        numeros = [float(p) for p in partes]
    except ValueError:
        return None
    v = sum(x / 60 ** k for k, x in enumerate(numeros))
    return -v if negativo else v


def _decimal(valor):
    valor = re.sub(rf"[{_GRADO}]", "", str(valor or "")).strip().replace(",", ".")
    if not valor:
        return None
    try:
        return float(valor)
    except ValueError:
        return None


def _tamano_arcmin(valor):
    """'2.4º' / '13\\'' / '45"' / '3.2º x 1º' (el lado mayor, que va primero) → minutos de arco."""
    m = re.match(rf"^([0-9.]+)\s*(['\"{_GRADO}]?)(?:\s*x\s.*)?$", str(valor or "").strip().replace(",", "."))
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    return v if m.group(2) == "'" else v / 60 if m.group(2) == '"' else v * 60


def leer_csv(texto):
    """
    Objetos de un CSV exportado de Telescopius: ([{"nombre", "ra_h", "dec_deg", "tipo",
    "giro"?, "tamano_arcmin"?, "notas"?}], [filas sin coordenadas legibles]).
    Lanza ErrorTelescopius si no parece un CSV de Telescopius.
    """
    texto = (texto or "").lstrip("﻿")
    if not texto.strip():
        raise ErrorTelescopius(_("El fichero está vacío"))
    cabecera = re.split(r"\r\n|\n|\r", texto, maxsplit=1)[0]
    separador = max([",", ";", "\t"], key=lambda s: len(next(csv.reader(io.StringIO(cabecera), delimiter=s), [])))
    registros = _registros(texto, separador)
    nombres = [" ".join(c.split()).lower() for c in registros[0]]
    columnas = {}
    for campo, alias in _COLUMNAS.items():
        for a in alias:
            if a in nombres:
                columnas[campo] = nombres.index(a)
                break
    if "ra" not in columnas or "dec" not in columnas:
        raise ErrorTelescopius(_("No parece una lista exportada de Telescopius: faltan las columnas de ascensión recta y declinación"))

    def celda(fila, campo):
        i = columnas.get(campo)
        return fila[i].strip() if i is not None and i < len(fila) else ""

    objetos, malas = [], []
    for n, fila in enumerate(registros[1:], start=2):
        ra, dec = _sexagesimal(celda(fila, "ra")), _sexagesimal(celda(fila, "dec"))
        nombre = celda(fila, "catalogo") or celda(fila, "nombre_comun") or celda(fila, "etiqueta")
        cuerpo = cuerpo_movil([celda(fila, "catalogo"), celda(fila, "nombre_comun"), *celda(fila, "alternativas").split(","),
                               celda(fila, "etiqueta")], celda(fila, "tipo"))
        if cuerpo:          # sus coordenadas no se usan: da igual que falten
            ra, dec = None, None
        elif ra is None or dec is None or not 0 <= ra < 24 or not -90 <= dec <= 90:
            malas.append(nombre or _("fila {n}", n=n))
            continue
        o = {"nombre": nombre or _("Objeto {n}", n=n - 1), "ra_h": ra, "dec_deg": dec, "tipo": tipo_scopepower(celda(fila, "tipo"))}
        if cuerpo:
            o["cuerpo"] = cuerpo
        comun = celda(fila, "nombre_comun")
        if comun and comun != o["nombre"]:
            o["nombre_comun"] = comun
        giro = _decimal(celda(fila, "giro"))
        if giro is not None:
            o["giro"] = giro % 360
        tam = _tamano_arcmin(celda(fila, "tamano"))
        if tam is not None:
            o["tamano_arcmin"] = tam
        if celda(fila, "notas"):
            o["notas"] = celda(fila, "notas")
        objetos.append(o)
    if not objetos:
        raise ErrorTelescopius(_("El CSV no tiene ningún objeto con coordenadas que se puedan leer"))
    return objetos, malas


# ─────────────────────────────────────────────────────────────────────────────
#  API
# ─────────────────────────────────────────────────────────────────────────────

def _pedir(clave, ruta, sesion=None):
    if not clave:
        raise ErrorTelescopius(_("Falta la clave de la API de Telescopius"))
    try:
        r = (sesion or requests).get(URL_API + ruta, headers={"Authorization": f"Key {clave}", "Accept": "application/json"},
                                     timeout=TIEMPO_ESPERA)
    except requests.RequestException as e:
        log.info("Telescopius: sin conexión (%s)", e)
        raise ErrorTelescopius(_("No se pudo conectar con Telescopius: el PC necesita Internet")) from None
    if r.status_code in (401, 403):
        raise ErrorTelescopius(_("Telescopius no acepta la clave de la API: compruébala en tu perfil de Telescopius"))
    if r.status_code == 429:
        raise ErrorTelescopius(_("Telescopius dice que se ha pasado el límite de peticiones de la API: prueba dentro de un rato"))
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise ErrorTelescopius(_("Telescopius respondió con un error {codigo}", codigo=r.status_code))
    try:
        return r.json()
    except ValueError:
        raise ErrorTelescopius(_("Telescopius respondió algo que no se entiende")) from None


def _lista_de(respuesta):
    """La API devuelve una lista; por si acaso, también {"data": [...]} o {"lists": [...]}."""
    if isinstance(respuesta, list):
        return respuesta
    if isinstance(respuesta, dict):
        for k in ("data", "lists", "objects", "page_results", "results"):
            if isinstance(respuesta.get(k), list):
                return respuesta[k]
    return []


def objeto_api(o):
    """Un objeto de una lista de la API → objeto del plan, o None si no trae coordenadas (y le hacen falta)."""
    if not isinstance(o, dict):
        return None
    interior = o.get("object") if isinstance(o.get("object"), dict) else {}
    nombre = (o.get("name") or o.get("main_name") or o.get("main_id") or o.get("label")
              or interior.get("main_name") or interior.get("main_id") or "")
    tipos = o.get("types") or interior.get("types")
    tipo = o.get("type") or interior.get("type") or (tipos[0] if isinstance(tipos, list) and tipos else "")
    # Todos los tipos cuentan: «Open Cluster» puede venir junto a otro que diga que lleva nebulosa
    if isinstance(tipos, list) and any("nebulosity" in str(t).lower() for t in tipos):
        tipo = next(t for t in tipos if "nebulosity" in str(t).lower())
    cuerpo = cuerpo_movil([d.get(k) for d in (o, interior) for k in ("name", "main_name", "main_id", "label")], tipo)
    ra = dec = None
    if not cuerpo:
        c = o.get("coordinates") or interior.get("coordinates") or {}
        try:
            ra, dec = float(c.get("ra")), float(c.get("dec"))
        except (TypeError, ValueError, AttributeError):
            return None
        if not 0 <= ra < 24 or not -90 <= dec <= 90:
            return None
    obj = {"nombre": str(nombre).strip() or _("Objeto"), "ra_h": ra, "dec_deg": dec, "tipo": tipo_scopepower(tipo)}
    if cuerpo:
        obj["cuerpo"] = cuerpo
    for k in ("position_angle", "positionAngle", "rotation", "pa"):
        try:
            if o.get(k) not in (None, ""):
                obj["giro"] = float(o[k]) % 360
                break
        except (TypeError, ValueError):
            pass
    return obj


def listas(clave, sesion=None):
    """Listas del usuario: [{"id", "nombre", "n"}] (sin sus objetos)."""
    salida = []
    for l in _lista_de(_pedir(clave, "/targets/lists", sesion)):
        if isinstance(l, dict) and l.get("id") is not None:
            n = l.get("count") or l.get("objects_count") or (len(l["objects"]) if isinstance(l.get("objects"), list) else None)
            salida.append({"id": str(l["id"]), "nombre": str(l.get("name") or _("Lista sin nombre")), "n": n})
    return salida


def objetos_lista(clave, id_lista, sesion=None):
    """Objetos de la lista `id_lista`: ([objetos del plan], [nombres sin coordenadas])."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(id_lista or "")):
        raise ErrorTelescopius(_("Lista de Telescopius no válida"))
    d = _pedir(clave, f"/targets/lists/{id_lista}", sesion)
    if d is None:
        raise ErrorTelescopius(_("Esa lista ya no está en Telescopius"))
    crudos = d.get("objects") if isinstance(d, dict) and isinstance(d.get("objects"), list) else _lista_de(d)
    objetos, malas = [], []
    for o in crudos:
        obj = objeto_api(o)
        if obj:
            objetos.append(obj)
        elif isinstance(o, dict):
            malas.append(str(o.get("name") or o.get("main_name") or "?"))
    return objetos, malas
