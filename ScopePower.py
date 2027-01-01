from flask import Flask, request, jsonify, render_template, render_template_string, send_file, Response
from flask import session, redirect, url_for

from unidecode import unidecode
import win32com.client
import pythoncom
import subprocess
import time
import math
import threading
import concurrent.futures
import os
import re
import numpy as np
import unicodedata
import matplotlib
import wikipedia

matplotlib.use('Agg')  # Usa un backend sin GUI
import matplotlib.pyplot as plt
from astropy.io import fits
from astropy.coordinates import EarthLocation, AltAz, SkyCoord
from astropy.time import Time
from astropy.coordinates import get_body
from astroquery.jplhorizons import Horizons
import astropy.units as u
import configparser
import sys
import bcrypt
# Antes que nada que lea config.ini: en un PC recién instalado se crea desde la plantilla
import config_inicial
import config_ini
config_inicial.asegurar_config()
# Idioma de la app ([Interfaz] idioma de config.ini) antes de que nadie diga o pinte nada
import idioma
from idioma import _, ngettext, N_, fmt_num
idioma.cargar_desde_config()
from apilado import iniciar_hilo_apilado
from apilado import pausar_apilado, reanudar_apilado, esta_pausado
from apilado import aumentar_saturacion
import apilado
import cometa
import firma
import rotacion_camara
import io
import json
from AutoStrechSTF import apply_stf_color, debayer_rgb, miniatura_cfa_rgb, guardar_jpg_web
from ScopePower_ObjetosAnotados import resolver_y_generar_imagen_con_objetos

from datetime import datetime, timedelta
import cv2
import logging
from registro import configurar_logging
log = configurar_logging()   # fichero rotativo logs/scopepower.log + consola; print() también va al log
config_ini.reparar()          # claves repetidas de un guardado a medias de una versión anterior: se limpian
import datos_iers
datos_iers.configurar()      # tabla IERS sin Internet: antes de cualquier cálculo de altura/acimut
from hardware import (TrabajadorCOM, ErrorHardware, CapturaCancelada,
                      capturar_frame, estado_captura, ganancia_configurada, leer_ganancia,
                      asentamiento_montura)
import darks
import flats
import secretos
import version
import centrado
import foto_dia
import foto_actual
import giro_camara
import vivo_dia
import grabador_video
import apilado_video
import visor_video
import enfoque
import enfocador
import autoenfoque
import camara_sdk
import perfil_ascom
import disco
import correccion_ejes
import dither
import deriva
import reenfoque
import meridiano
import espacio_disco
import rastros
import apuntado_teorico
import foto_continua
import alineacion
import puesta_estacion
import voz
import humor
import esta_noche
import cuerpos_menores
import catalogo_offline
import editor_fotos
import importar_fits
import editor_dia
import luna_3d
import galeria_anotada
import fondo_planetario
import publicar
import luna_anotada
import manchas_solares
import fotometria_solar
import nota_apilado
import anuncio_ip
import consola_conexion
import punto_acceso
import coordenadas
import recorridos
import montura_ejes
import seguimiento
import aparcado
import fin_noche
import vigilante_seguimiento
import plan_sesion
import mosaico
import teselas_dss
import telescopius
import guia
import actualizar

def ruta_absoluta(relativa):
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relativa)
    return os.path.join(os.path.abspath("."), relativa)


# El vídeo de los timelapses es WebM: que se sirva como vídeo aunque el registro de Windows no lo conozca
import mimetypes
mimetypes.add_type("video/webm", ".webm")
app = Flask(__name__,
            template_folder=ruta_absoluta("templates"),
            static_folder=ruta_absoluta("static"))
# Clave de sesión: aleatoria, generada una vez y guardada en secretos.ini
app.secret_key = secretos.obtener("flask_secret_key")
app.jinja_env.globals["VERSION"] = version.VERSION   # {{ VERSION }} en cualquier plantilla
# Traducción en las plantillas: {{ _("Texto") }}, {{ _("Quedan {n}", n=x) }}, {{ ngettext(...) }}.
# Las funciones consultan el idioma en cada llamada, así que un cambio vale en la petición siguiente.
app.jinja_env.add_extension("jinja2.ext.i18n")
app.jinja_env.install_gettext_callables(idioma.gettext, idioma.ngettext, newstyle=False)
app.jinja_env.globals["idioma"] = idioma            # {{ idioma.idioma_actual() }}, idioma.para_js()

#from ajuste_mtf_interactivo import app_mtf
#app.register_blueprint(app_mtf, url_prefix='/ajuste-mtf')
#print(app.url_map)


# Cargar configuración
config = config_ini.nuevo()
config.read("config.ini")


def _config_al_dia():
    """
    config.ini recién leído, en un ConfigParser propio de quien llama. También pone al día el
    `config` global, de una vez y con el cerrojo: releerlo en el sitio (config.read) desde dos
    peticiones a la vez dejaba a una leyendo valores a medias (error 500 en /config-datos).
    """
    cfg = config_ini.leer()
    with config_ini.CERROJO:
        config.read_dict(cfg)
    return cfg

# Acceder a valores
USUARIOS_HASH = dict(config["Usuarios"])

RUTA_ASTAP = config_inicial.ruta_astap()   # solo para el resumen del arranque: se relee en cada uso
RUTA_IMAGEN = ruta_absoluta("static/captura.fits") # config["General"]["RUTA_IMAGEN"]
# Versión para la web de la foto de prueba: JPG reducido (ver guardar_jpg_web), no el PNG entero
RUTA_IMAGEN_WEB = os.path.splitext(RUTA_IMAGEN)[0] + ".jpg"
RUTA_WCS = os.path.splitext(RUTA_IMAGEN)[0] + "_mono.wcs"
RUTA_INI = os.path.splitext(RUTA_IMAGEN)[0] + "_mono.ini"
ruta_stellarium = config["General"].get("RUTA_STELLARIUM", "")

ALTURA_MINIMA = config["General"]["ALTURA_MINIMA"]

DRIVER_CAMARA = config["Dispositivos"]["DRIVER_CAMARA"]
DRIVER_TELESCOPIO = config["Dispositivos"]["DRIVER_TELESCOPIO"]
BINNING = int(config["Dispositivos"]["BINNING_CAMARA"])
EXPOSICION = float(config["Dispositivos"]["EXPOSICION_CAPTURA"])
FOCAL_LEN = float(config["Dispositivos"]["FOCAL_LEN"])


def _dispositivos():
    """
    Drivers, binning y focal leídos de config.ini EN EL MOMENTO (no al arrancar),
    para que un cambio en Configuración se aplique sin reiniciar la app.
    """
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    d = cfg["Dispositivos"]
    return {
        "driver_camara": d.get("driver_camara", DRIVER_CAMARA),
        "driver_telescopio": d.get("driver_telescopio", DRIVER_TELESCOPIO),
        "binning": int(d.get("binning_camara", BINNING)),
        "focal": float(d.get("focal_len", FOCAL_LEN)),
        "ganancia": ganancia_configurada(),   # None = la que tenga el driver
    }
#PIXEL_SIZE = float(config["Dispositivos"]["PIXEL_SIZE"])
PALABRA_CLAVE_GOTO = config["General"].get("PALABRA_CLAVE_GOTO", "").lower().strip()


LATITUD_OBSERVATORIO = float(config["Observatorio"]["LATITUD_OBSERVATORIO"])
LONGITUD_OBSERVATORIO = float(config["Observatorio"]["LONGITUD_OBSERVATORIO"])
ALTITUD_OBSERVATORIO = int(config["Observatorio"]["ALTITUD_OBSERVATORIO"])

# Verificar valores cargados
print(f"Ruta ASTAP: {RUTA_ASTAP}")
#print(f"Ruta Imagen: {RUTA_IMAGEN}")
print(f"Ruta Stellarium: {ruta_stellarium}")
print(f"Binning Cámara: {BINNING}")
print(f"Esposición Cámara: {EXPOSICION}")
print(f"Cámara: {DRIVER_CAMARA}")
print(f"Telescopio: {DRIVER_TELESCOPIO}")
print(f"Longitud focal: {FOCAL_LEN}")
print(f"Latitud Observatorio: {LATITUD_OBSERVATORIO}")
print(f"Altitud minima: {ALTURA_MINIMA}")
print(f"Palabra clave goto: {PALABRA_CLAVE_GOTO}")
print(f"-------------------------")

# Lista de cuerpos del sistema solar válidos
CUERPOS_SISTEMA_SOLAR = {
    "sol", "luna", "mercurio", "venus", "marte",
    "jupiter", "saturno", "urano", "neptuno", "pluton"
}

from flask import send_from_directory

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, 'static'),
                               'scopepower.ico', mimetype='image/vnd.microsoft.icon')



@app.route('/config-objetos', methods=['GET', 'POST'])
def get_config_objetos():
    # Estado del checkbox y magnitud límite de los NGC/IC anotados ([Apilado] anotar_ngc_hasta_mag)
    import anotaciones
    if request.method == 'POST':
        try:
            mag = max(0.0, min(18.0, float((request.get_json(silent=True) or {}).get("ngc_hasta_mag"))))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": _("Magnitud no válida")}), 400
        _guardar_en_config("Apilado", {"anotar_ngc_hasta_mag": f"{mag:g}"})
        return jsonify({"ok": True, "ngc_hasta_mag": mag})
    return jsonify({"objetos_anotados": apilado.OBJETOS_ANOTADOS,
                    "ngc_hasta_mag": anotaciones.magnitud_maxima_ngc()})

@app.route('/toggle-objetos-anotados', methods=['POST'])
def toggle_objetos_anotados():
    data = request.get_json()
    # Actualiza el flag y lo deja guardado para la próxima sesión ([Apilado] objetos_anotados)
    apilado.OBJETOS_ANOTADOS = bool(data.get("objetos", False))
    _guardar_en_config("Apilado", {"objetos_anotados": "true" if apilado.OBJETOS_ANOTADOS else "false"})
    return jsonify({"ok": True})


# ───────────────────────── Preferencias de la interfaz ─────────────────────────
# Cosas que el usuario quiere escribir una sola vez (pestaña abierta en Apilado,
# opción de darks al empezar, número de darks...). Se guardan en config.ini para que
# valgan desde cualquier móvil o tablet. Solo se aceptan las claves de esta lista.
PREFERENCIAS = {
    # clave web: (sección, clave en config.ini, tipo)
    # Pestaña abierta en la columna de controles de cada pantalla: {"activo": "<panel>"} (static/js/paneles.js).
    # Lo que quedara del formato anterior (orden y plegado de los paneles) se ignora.
    "apilado_paneles": ("Interfaz", "apilado_paneles", "json"),
    "foto_paneles": ("Interfaz", "foto_paneles", "json"),         # Cámara
    "editor_paneles": ("Interfaz", "editor_paneles", "json"),     # editor de fotos
    "opcion_dark": ("Interfaz", "opcion_dark", "texto"),
    "numero_darks": ("Dispositivos", "numero_darks", "entero"),
    "numero_maximo_imagenes": ("Dispositivos", "numero_maximo_imagenes", "entero"),   # se puede cambiar con el apilado en marcha
    "modo_dia": ("Interfaz", "modo_dia", "texto"),                 # "on"/"off": la Foto de prueba arranca en modo día
    "foto_dia_objetivo": ("Interfaz", "foto_dia_objetivo", "texto"),   # sol | luna | paisaje
    "foto_dia_campo": ("Interfaz", "foto_dia_campo", "entero"),        # % del campo visible en el modo día (100, 75, 50, 35, 25)
    "foto_dia_compensacion": ("Interfaz", "foto_dia_compensacion", "decimal"),   # EV (−3..+3) sobre la exposición automática de día
    "foto_continua_guardar": ("Interfaz", "foto_continua_guardar", "texto"),   # no | jpg | fits: qué guardar en el modo continuo
    "foto_pad_flotante": ("Interfaz", "foto_pad_flotante", "texto"),   # "on"/"off": pad de la montura encima de la foto en Cámara
    "foto_dia_color_sol": ("Interfaz", "foto_dia_color_sol", "texto"),  # amarillo | natural | blanco (foto_dia.COLORES_SOL)
}


def _guardar_en_config(seccion, valores):
    """Escribe (o sobreescribe) varias claves de una sección de config.ini (guardado atómico, ver config_ini.py)."""
    config_ini.guardar_valores(seccion, valores)


def _leer_preferencias():
    import json
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    salida = {}
    for clave, (seccion, clave_ini, tipo) in PREFERENCIAS.items():
        if seccion not in cfg or clave_ini not in cfg[seccion]:
            continue
        bruto = cfg[seccion][clave_ini]
        try:
            if tipo == "json":
                salida[clave] = json.loads(bruto)
            elif tipo == "entero":
                salida[clave] = int(bruto)
            elif tipo == "decimal":
                salida[clave] = float(bruto)
            else:
                salida[clave] = bruto
        except (ValueError, TypeError):
            pass
    return salida


@app.route('/preferencias', methods=['GET', 'POST'])
def preferencias():
    import json
    if request.method == 'POST':
        datos = request.get_json(silent=True) or {}
        for clave, valor in datos.items():
            if clave not in PREFERENCIAS:
                return jsonify({"error": _("Preferencia desconocida: {clave}", clave=clave)}), 400
            seccion, clave_ini, tipo = PREFERENCIAS[clave]
            if tipo == "json":
                valor = json.dumps(valor, ensure_ascii=False)
            elif tipo == "entero":
                valor = int(valor)
            elif tipo == "decimal":
                valor = round(float(valor), 3)
            else:
                valor = str(valor)[:200]
            _guardar_en_config(seccion, {clave_ini: valor})
    return jsonify(_leer_preferencias())

def _cambiar_idioma(codigo):
    """Guarda [Interfaz] idioma y lo aplica a toda la app (páginas, voz, humor, catálogo)."""
    anterior = idioma.idioma_actual()
    _guardar_en_config("Interfaz", {"idioma": codigo})
    idioma.cambiar(codigo)
    if codigo != anterior:
        voz.decir(_("Idioma cambiado a español"))


@app.route('/idioma', methods=['GET', 'POST'])
def idioma_app():
    """GET: idioma vigente y los disponibles. POST {"idioma": "en"}: cambiarlo (Configuración, asistente)."""
    if request.method == 'POST':
        datos = request.get_json(silent=True) or {}
        codigo = str(datos.get("idioma", "")).strip().lower()
        if codigo not in idioma.IDIOMAS:
            return jsonify({"ok": False, "mensaje": _("Idioma desconocido: {codigo}", codigo=codigo)}), 400
        _cambiar_idioma(codigo)
    return jsonify({"ok": True, "idioma": idioma.idioma_actual(), "idiomas": idioma.IDIOMAS})


@app.route('/pausar-apilado', methods=["POST"])
def pausar():
    pausar_apilado()
    bucle.pausar()
    return _("⏸️ Apilado pausado")

@app.route('/reanudar-apilado', methods=["POST"])
def reanudar():
    motivo = _sin_espacio_en_disco()
    if motivo:
        return "⚠️ " + motivo, 409
    if pausa_enfoque.activo:
        return "⚠️ " + _("Se está reenfocando: termina o cancela el reenfoque en Apilado"), 409
    if pausa_darks.activo:
        # Con la tapa puesta o los darks en marcha no se puede seguir apilando: la foto saldría negra
        motivo = _reanudar_con_pausa_darks()
        if motivo:
            return "⚠️ " + motivo, 409
        return _("▶️ Apilado reanudado")
    reanudar_apilado()
    bucle.reanudar()
    return _("▶️ Apilado reanudado")

@app.route('/estado-pausa-apilado')
def estado_pausa_apilado():
    return jsonify({"pausado": esta_pausado() or bucle.pausado})


def _trabajos_en_curso():
    """Nombre del trabajo que tiene la cámara o la montura (darks, centrado...), o None."""
    # El nombre solo se usa en mensajes («Espera a que termine el trabajo de ...»): se devuelve traducido
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo),
                            (N_("centrado"), centrado.trabajo_centrado),
                            (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion)):
        if trabajo.en_curso:
            return _(nombre)
    return None


def _reanudar_con_pausa_darks():
    """
    Reanudar el apilado, el plan o el mosaico mientras «Pausar y hacer darks» está a medias:
    con la tapa puesta o los darks en marcha no se puede (la foto saldría negra) y devuelve el
    motivo; antes de tapar o con la tapa ya quitada termina el flujo (que reanuda el bucle) y
    devuelve None.
    """
    if pausa_enfoque.activo:
        return _("Se está reenfocando: termina o cancela el reenfoque en Apilado")
    if not pausa_darks.activo:
        return None
    if pausa_darks.fase in ("poner_tapa", "darks"):
        return _("Se están preparando darks: termínalos o cancélalos antes de reanudar")
    pausa_darks.cancelar()      # antes de tapar: sigue sin darks nuevos; con la tapa quitada: sigue
    return None


def _plan_en_marcha():
    """Motivo por el que el plan de la noche bloquea una acción manual, o None (ver plan_sesion.py)."""
    t = plan_sesion.trabajo_plan
    if t.en_curso and not t.pausado:
        return _("El plan de la noche está en marcha; páusalo o detenlo antes.")
    m = mosaico.trabajo_mosaico
    if m.en_curso and not m.pausado:
        return _("El mosaico está en marcha; páusalo o detenlo antes.")
    return None


def _arrancar_apilado(nuevo, usar_dark):
    """Arranca el bucle de captura (lo usan la ruta /apilado/iniciar y el plan de la noche)."""
    if nuevo:
        bucle.detener(_("Reiniciado"))
        reiniciar_apilado_global()
    reanudar_apilado()
    bucle.iniciar(usar_dark=usar_dark)


@app.route('/apilado/iniciar', methods=["POST"])
def apilado_iniciar():
    """
    Arranca el bucle de captura en el servidor.
    JSON: {"nuevo": true|false (reiniciar el apilado), "usar_dark": true|false}
    """
    datos = request.get_json(silent=True) or {}
    nuevo = bool(datos.get("nuevo", True))
    usar_dark = bool(datos.get("usar_dark", True))
    motivo = _plan_en_marcha() or _sin_espacio_en_disco()
    if motivo:
        return jsonify({"ok": False, "error": motivo}), 409
    otro = _trabajos_en_curso()
    if otro:
        return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=otro)}), 409
    if pausa_darks.activo:
        return jsonify({"ok": False, "error": _("El apilado está en pausa para hacer darks; termínalos o cancélalos antes")}), 409
    if pausa_enfoque.activo:
        return jsonify({"ok": False, "error": _("Se está reenfocando: termina o cancela el reenfoque antes")}), 409
    _arrancar_apilado(nuevo, usar_dark)
    return jsonify({"ok": True, "bucle": bucle.estado()})


@app.route('/apilado/dithering', methods=["POST"])
def apilado_dithering():
    """Activa/desactiva el dithering en caliente y lo guarda en config.ini."""
    datos = request.get_json(silent=True) or {}
    activado = datos.get("activado")
    cada = datos.get("cada")
    bucle.configurar_dithering(activado, cada)
    with config_ini.editar() as cfg:
        if "Dithering" not in cfg:
            cfg["Dithering"] = {}
        if activado is not None:
            cfg["Dithering"]["activado"] = "true" if bucle.dithering else "false"
        if cada is not None:
            cfg["Dithering"]["cada_n_fotos"] = str(bucle.dither_cada)
    voz.decir(_("Dithering activado") if bucle.dithering else _("Dithering desactivado"))
    return jsonify({"ok": True, "bucle": bucle.estado()})


@app.route('/apilado/deriva', methods=["POST"])
def apilado_deriva():
    """Activa/desactiva la corrección de la deriva en caliente y lo guarda en config.ini."""
    datos = request.get_json(silent=True) or {}
    activado = bool(datos.get("activado"))
    with config_ini.editar() as cfg:
        if "Deriva" not in cfg:
            cfg["Deriva"] = {}
        cfg["Deriva"]["activado"] = "true" if activado else "false"
    voz.decir(_("Corrección de la deriva activada") if activado else _("Corrección de la deriva desactivada"))
    return jsonify({"ok": True, "deriva": dict(deriva.estado.estado(), **_config_deriva())})


@app.route('/apilado/aceptar-todas', methods=["POST"])
def apilado_aceptar_todas():
    """
    Aceptar todas las fotos (apilado.leer_config_calidad, [Apilado] aceptar_todas): solo se pierden
    las que no se pueden alinear. Se lee en cada foto, así que vale en caliente.
    """
    activado = bool((request.get_json(silent=True) or {}).get("activado"))
    _guardar_en_config("Apilado", {"aceptar_todas": "true" if activado else "false"})
    log.info("Aceptar todas las fotos: %s", "sí" if activado else "no")
    voz.decir(_("Se aceptan todas las fotos") if activado else _("Vuelven los descartes por calidad"))
    return jsonify({"ok": True, "aceptar_todas": activado})


@app.route('/apilado/detener', methods=["POST"])
def apilado_detener():
    # El botón Detener de la cabecera para también el plan de la noche (guarda lo apilado del objeto en curso)
    if plan_sesion.trabajo_plan.en_curso:
        plan_sesion.trabajo_plan.detener()
    if mosaico.trabajo_mosaico.en_curso:
        mosaico.trabajo_mosaico.detener()
    bucle.detener()
    pausar_apilado()
    return jsonify({"ok": True, "bucle": bucle.estado()})


# ─── Pausar y hacer darks (pausa_darks.py) ───
# Pausa el bucle, espera a que acabe la foto en curso, pide la tapa, hace los darks con la
# exposición, la ganancia y el binning del apilado, pide quitar la tapa y reanuda.

def _respuesta_pausa_darks(accion):
    try:
        accion()
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e), "pausa_darks": pausa_darks.estado()}), 409
    return jsonify({"ok": True, "pausa_darks": pausa_darks.estado(), "bucle": bucle.estado()})


@app.route('/apilado/pausa-darks', methods=["GET", "POST"])
def apilado_pausa_darks():
    """GET: estado del flujo. POST {"n": tomas (opcional)}: pausar el apilado para hacer darks."""
    if request.method == "GET":
        return jsonify(pausa_darks.estado())
    # Con el plan de la noche o el mosaico también vale mientras apilan: su bucle no reanuda una
    # pausa con motivo (la de los darks) y el objeto o la tesela siguen al reanudar
    if (plan_sesion.trabajo_plan.en_curso or mosaico.trabajo_mosaico.en_curso) and not bucle.activo:
        return jsonify({"ok": False, "error": _("Espera a que el plan o el mosaico estén apilando para hacer darks")}), 409
    if pausa_enfoque.activo:
        return jsonify({"ok": False, "error": _("Se está reenfocando: termina o cancela el reenfoque antes")}), 409
    for nombre, trabajo in ((N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("centrado"), centrado.trabajo_centrado)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    datos = request.get_json(silent=True) or {}
    n = datos.get("n")
    try:
        n = None if n in (None, "") else int(n)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Número de darks no válido")}), 400
    if n is not None and 1 <= n <= 50 and n != _config_darks()["numero_darks"]:
        _guardar_en_config("Dispositivos", {"numero_darks": n})   # se recuerda para la próxima vez
    return _respuesta_pausa_darks(lambda: pausa_darks.iniciar(n))


@app.route('/apilado/pausa-darks/tapa-puesta', methods=["POST"])
def apilado_pausa_darks_tapa():
    return _respuesta_pausa_darks(pausa_darks.tapa_puesta)


@app.route('/apilado/pausa-darks/continuar', methods=["POST"])
def apilado_pausa_darks_continuar():
    motivo = _sin_espacio_en_disco()
    if motivo:
        return jsonify({"ok": False, "error": motivo, "pausa_darks": pausa_darks.estado()}), 409
    return _respuesta_pausa_darks(pausa_darks.continuar)


@app.route('/apilado/pausa-darks/cancelar', methods=["POST"])
def apilado_pausa_darks_cancelar():
    return _respuesta_pausa_darks(pausa_darks.cancelar)

# ─── Reenfocar sin cortar el apilado (reenfoque.py) ───

def _estado_reenfoque():
    conf = reenfoque.leer_config()
    return {"flujo": pausa_enfoque.estado(), "vigilante": reenfoque.vigilante.estado(),
            "aviso": dict(_aviso_foco), "automatico": conf["automatico"], "aviso_activado": conf["aviso"],
            "enfocador": enfocador.configurado(), "automatico_posible": _reenfoque_automatico_posible()}


def _respuesta_reenfoque(accion):
    try:
        accion()
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e), "reenfoque": _estado_reenfoque()}), 409
    return jsonify({"ok": True, "reenfoque": _estado_reenfoque(), "bucle": bucle.estado()})


@app.route('/apilado/reenfoque', methods=["GET", "POST"])
def apilado_reenfoque():
    """GET: estado. POST {"modo": "auto" | "bahtinov"}: pausar el apilado para reenfocar y seguir."""
    if request.method == "GET":
        return jsonify(_estado_reenfoque())
    if (plan_sesion.trabajo_plan.en_curso or mosaico.trabajo_mosaico.en_curso) and not bucle.activo:
        return jsonify({"ok": False, "error": _("Espera a que el plan o el mosaico estén apilando para reenfocar")}), 409
    if pausa_darks.activo:
        return jsonify({"ok": False, "error": _("El apilado está en pausa para hacer darks; termínalos antes")}), 409
    for nombre, trabajo in ((N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("centrado"), centrado.trabajo_centrado), (N_("autoenfoque"), autoenfoque.trabajo)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    modo = str((request.get_json(silent=True) or {}).get("modo", "bahtinov"))
    if modo == "auto" and not _reenfoque_automatico_posible():
        return jsonify({"ok": False, "error": _("Para reenfocar solo hacen falta el enfocador motorizado y la cámara por SDK")}), 409
    if modo == "bahtinov" and not montura.esta_conectado():
        return jsonify({"ok": False, "error": _("La montura no está conectada")}), 409
    _aviso_foco.update(hora="", texto="")
    return _respuesta_reenfoque(lambda: pausa_enfoque.iniciar(modo))


@app.route('/apilado/reenfoque/volver', methods=["POST"])
def apilado_reenfoque_volver():
    return _respuesta_reenfoque(pausa_enfoque.enfocado)


@app.route('/apilado/reenfoque/cancelar', methods=["POST"])
def apilado_reenfoque_cancelar():
    return _respuesta_reenfoque(pausa_enfoque.cancelar)


@app.route('/apilado/reenfoque/descartar-aviso', methods=["POST"])
def apilado_reenfoque_descartar_aviso():
    """«Ahora no» al aviso del foco: no vuelve a salir hasta que las estrellas engorden otro tanto."""
    _aviso_foco.update(hora="", texto="")
    return jsonify({"ok": True, "reenfoque": _estado_reenfoque()})


# ─────────────────────────────────────────────────────────────────────────────
#  Dispositivos ASCOM
#
#  Cada dispositivo tiene su propio hilo (ver hardware.py). Las rutas Flask
#  NUNCA tocan el objeto COM directamente: envían una función al trabajador
#  con montura.ejecutar(lambda tel: ...) o camara.ejecutar(lambda cam: ...).
#  Así Flask puede atender varias peticiones a la vez (threaded=True) sin
#  los errores de COM entre hilos que obligaban a usar threaded=False.
# ─────────────────────────────────────────────────────────────────────────────

def limpiar_sincronizaciones(tel):
    """
    Borra en la app SynScan Pro las sincronizaciones y el modelo de apuntado de
    sesiones anteriores. Usa la acción ASCOM "ClearSyncTo" (driver SynScan App
    1.4+), la misma que emplea el script de alineación automática de Sky-Watcher.
    Tras esto la app vuelve al modelo por defecto; el primer centrado por plate
    solving de la noche crea el modelo nuevo. Devuelve (ok, mensaje).
    Debe ejecutarse en el hilo de la montura (vía montura.ejecutar).
    """
    try:
        tel.Action("ClearSyncTo", "")
        log.info("Sincronizaciones anteriores borradas en la app SynScan (ClearSyncTo)")
        return True, _("Sincronizaciones anteriores borradas")
    except Exception as e:
        from hardware import _mensaje_com
        msg = _("Este driver no admite ClearSyncTo o la app no respondió: {e}", e=_mensaje_com(e))
        log.warning("Este driver no admite ClearSyncTo o la app no respondió: %s", _mensaje_com(e))
        return False, msg


def _es_synscan(driver):
    """Driver de Sky-Watcher a través de la app SynScan Pro (ASCOM.SynScanMobile.Telescope y similares)."""
    return "synscan" in str(driver or "").lower()


def _desaparcar_si_hace_falta(tel):
    """Si la montura se aparcó (p. ej. desde SynScan Pro), se desaparca para poder moverla y seguir."""
    try:
        if not tel.AtPark:
            return
    except Exception:
        return          # driver sin aparcado
    try:
        tel.Unpark()
        _aparcado["resultado"] = None      # Apagar ya no debe decir «aparcada»
        log.warning("Montura aparcada (al conectar o antes de moverla): desaparcada")
        print("🅿️ La montura estaba aparcada: desaparcada")
    except Exception as e:
        from hardware import _mensaje_com
        log.warning("La montura está aparcada y no se pudo desaparcar: %s", _mensaje_com(e))


def _anotar_codificadores_al_conectar():
    """
    Deja en el log dónde están los motores al conectar. Justo tras encender la montura
    deben marcar 0x800000 (el cero que usa «Aparcar la montura»); sirve para comprobarlo.
    Justo al conectar SynScan Pro tiene ocupado el módulo wifi y no contesta a nadie más
    (12-oct-2026: tres fallos al conectar con 0,4 s de espera; la misma consulta con
    SynScan Pro ya tranquilo, 20/20 a 44 ms): se espera un poco y se reintenta.
    """
    def _leer():
        time.sleep(5)
        error = None
        for intento in range(1, 4):
            try:
                lector = aparcado.LectorCodificadores(*_conf_udp(), timeout_s=1.0)
                try:
                    crudos, d = lector.crudos(), lector.desfase()
                finally:
                    lector.cerrar()
                log.info("Codificadores al conectar: %06X / %06X (desfase del cero de los motores %+.3f° / %+.3f°, "
                         "intento %d)", crudos[0], crudos[1], d[0], d[1], intento)
                return
            except Exception as e:
                error = e
                time.sleep(3)
        log.info("Codificadores al conectar: no se pueden leer por UDP tras 3 intentos (%s)", error)
    threading.Thread(target=_leer, name="codificadores", daemon=True).start()


MODOS_MONTURA = {0: "altacimutal", 1: "ecuatorial", 2: "ecuatorial_alemana"}   # ASCOM AlignmentMode
_montura_info = {"modo": None}      # leído al conectar; no cambia mientras dura la conexión


def _activar_seguimiento(tel):
    # El driver SynScanMobile "conecta" con la app SynScan Pro aunque esta no tenga
    # enlace con la montura (apagada, sin WiFi): la conexión ASCOM tiene éxito y luego
    # cada orden falla con "Conversation timeout". Pasa lo mismo con otros drivers que
    # hablan con un programa intermedio (EQMOD, GSServer...): se comprueba antes que la
    # montura contesta; si no, la conexión se da por fallida con un aviso claro.
    synscan = _es_synscan(_dispositivos()["driver_telescopio"])
    try:
        tel.RightAscension
    except Exception as e:
        from hardware import _mensaje_com
        consejo = (_("comprueba que está encendida y que SynScan Pro tiene enlace con ella") if synscan else
                   _("comprueba que está encendida y conectada al PC, y que el driver está bien configurado "
                     "(puerto COM, dirección IP o el programa que necesite abierto)"))
        error = ErrorHardware(_("la montura no responde ({e}): {consejo}", e=_mensaje_com(e), consejo=consejo))
        error.consejo = "synscan" if synscan else "general"   # el asistente añade su ayuda según esto
        raise error from e
    _desaparcar_si_hace_falta(tel)
    if synscan:
        _anotar_codificadores_al_conectar()
    try:
        tel.Tracking = True
    except Exception as e:
        print(f"⚠️ No se pudo activar el seguimiento al conectar: {e}")
    # ¿La montura trabaja en J2000 o en JNow? Condiciona todos los GOTO y Sync.
    try:
        sistema = coordenadas.establecer_desde_ascom(tel.EquatorialSystem)
        print(f"🧭 Sistema de coordenadas de la montura: {sistema}")
    except Exception as e:
        print(f"⚠️ No se pudo leer EquatorialSystem de la montura ({e}); se asume J2000")
    # ¿Altacimutal o ecuatorial? La cabecera lo enseña junto al icono de la montura
    try:
        _montura_info["modo"] = MODOS_MONTURA.get(int(tel.AlignmentMode))
        log.info("Modo de la montura (AlignmentMode): %s", _montura_info["modo"])
    except Exception as e:
        _montura_info["modo"] = None
        log.info("Modo de la montura desconocido (AlignmentMode): %s", e)
    # Con una ecuatorial la cámara va fija respecto a AR/Dec: «Apunta aquí», el guiado y el
    # Sync por el disco rehacen su orientación respecto al horizonte (orientacion_camara.py)
    import orientacion_camara
    orientacion_camara.establecer_modo_montura(_montura_info["modo"])
    voz.decir(_("Telescopio conectado"))
    humor.decir("conexion_ok")
    # Al conectar NO se borran las sincronizaciones de SynScan Pro: si se apaga el equipo
    # para cambiar la batería, la alineación de la noche se conserva. Solo se borran al
    # iniciar la Alineación automática (opción de su pantalla) o con el botón de Configuración.

# El driver se lee de config.ini al conectar: cambiarlo en Configuración y pulsar
# "Reconectar equipo" basta, sin reiniciar la app.
montura = TrabajadorCOM("montura", lambda: _dispositivos()["driver_telescopio"], al_conectar=_activar_seguimiento)
camara = TrabajadorCOM("cámara", lambda: _dispositivos()["driver_camara"], al_conectar=lambda cam: (voz.decir(_("Cámara conectada")), humor.decir("conexion_ok")),
                       fabricas={camara_sdk.PREFIJO: camara_sdk.crear})    # SDK:<marca>: la cámara por su SDK, como en N.I.N.A.


def _enfocador_conectado(f):
    enfocador.preparar(f)          # absoluto y sin la compensación de temperatura del driver
    voz.decir(_("Enfocador conectado"))


# Enfocador motorizado (enfocador.py, [Enfocador] de config.ini). «SIMULADO» es el de ScopePower, sin ASCOM
enfocador_com = TrabajadorCOM("enfocador", lambda: enfocador.leer_config()["driver"], al_conectar=_enfocador_conectado,
                              fabricas={enfocador.PREFIJO_SIMULADO: enfocador.crear_simulado})
motor_enfoque = enfocador.Enfocador(enfocador_com)


def _asegurar_seguimiento(motivo):
    """Vigilante del seguimiento sidéreo antes de una foto de noche (ver vigilante_seguimiento.py).
    No actúa mientras el pad mueve los ejes: MoveAxis apaga el seguimiento a propósito."""
    return vigilante_seguimiento.vigilante.asegurar(
        montura, motivo, voz=voz, permitir=lambda: not _pad["activo"])


# El centrado hace sus propias fotos (centrado.py): mismo vigilante antes de cada una
centrado.trabajo_centrado.antes_de_foto = lambda: _asegurar_seguimiento("la foto del centrado")
puesta_estacion.trabajo_puesta_estacion.antes_de_foto = lambda: _asegurar_seguimiento("la foto de la puesta en estación")

# Objetivo del último GOTO (ra en horas, dec en grados): es lo que usa el
# centrado automático como referencia, no "donde la montura cree que está".
ULTIMO_GOTO = {}

# Última RA/Dec leída de la montura (en su sistema, JNow o J2000) al capturar: si en
# una toma la montura no contesta, la cabecera del FITS lleva esta en vez de perder la foto.
_ULTIMA_POSICION_MONTURA = {}

# Miniatura de la última toma individual (static/ultima_captura.jpg) y su
# versión, para que la web la refresque solo cuando haya una nueva.
RUTA_ULTIMA_CAPTURA = ruta_absoluta("static/ultima_captura.jpg")
ULTIMA_CAPTURA = {"version": 0, "hora": "", "exposicion": 0.0, "dark": False}
# Exposición, ganancia y binning de la última foto del bucle del apilado: con ellos se hacen los
# darks de «Pausar y hacer darks» (pausa_darks.py), para que casen con las fotos aunque el plan
# o el mosaico usen otros que los de config.ini
_PARAMETROS_BUCLE = {}

def _config_dithering():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    d = cfg["Dithering"] if "Dithering" in cfg else {}
    return {
        "activado": str(d.get("activado", "false")).lower() == "true",
        "cada_n_fotos": int(d.get("cada_n_fotos", 3)),
        "amplitud_px": float(d.get("amplitud_px", 15)),
        "velocidad_deg_s": _velocidad_dither(d.get("velocidad_deg_s", "")),
        "asentamiento_s": asentamiento_montura("Dithering"),
    }


def _velocidad_dither(texto):
    """°/s máximos por eje para el dither con MoveAxis; vacío = la de correccion_ejes, 0 = con GoTo."""
    try:
        v = float(texto) if str(texto).strip() else correccion_ejes.VELOCIDAD_DEFECTO
    except ValueError:
        v = correccion_ejes.VELOCIDAD_DEFECTO
    return max(0.0, min(4.0, v))


# Punto de partida del dithering y dónde quedó el último movimiento (dither.py)
estado_dither = dither.Dither()


def _config_deriva():
    """[Deriva] de config.ini: corrección periódica de la deriva del campo (deriva.py)."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    d = cfg["Deriva"] if "Deriva" in cfg else {}

    def num(clave, defecto):
        try:
            return float(d.get(clave, defecto))
        except (TypeError, ValueError):
            return float(defecto)
    return {
        "activado": str(d.get("activado", "true")).lower() == "true",
        "cada_min": max(0.0, num("cada_min", 1)),
        "umbral_px": max(1.0, num("umbral_px", 10)),
    }


def _escala_y_lugar():
    """Escala de placa ("/px) de la última captura y el lugar del observatorio."""
    pixel_um = ULTIMA_CAPTURA.get("pixel_um") or 3.76
    disp = _dispositivos()
    escala = 206.265 * pixel_um * disp["binning"] / max(1.0, disp["focal"])
    lugar = EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg, height=ALTITUD_OBSERVATORIO * u.m)
    return escala, lugar


def _rumbo(de, dn):
    rumbos = ["E", "NE", "N", N_("NO"), N_("O"), N_("SO"), "S", "SE"]     # oeste = O: en inglés W
    return rumbos[int(((math.degrees(math.atan2(dn, de)) + 22.5) % 360) // 45)]


def _correccion_deriva_pendiente(escala):
    conf = _config_deriva()
    if not conf["activado"]:
        return None
    return deriva.estado.pendiente(conf["umbral_px"] * escala, conf["cada_min"] * 60.0)


def preparar_foto_deriva(toca_dither):
    """
    Antes de cada foto del bucle del apilado (deriva.py): si algo ajeno ha movido la montura,
    la medida de la deriva empieza de nuevo; si no toca dither y la deriva medida ha sacado el
    encuadre más de [Deriva] umbral_px, se devuelve la montura a su sitio con MoveAxis (como el
    dither) y se espera a que se asiente. Devuelve la descripción de la corrección o None.
    """
    if not montura.esta_conectado() or _pad["activo"]:
        return None      # sin montura (o moviéndola a mano) no hay nada que comprobar ni corregir
    try:
        apuntado = montura.ejecutar(dither.apuntado_icrs, timeout=20)
    except Exception as e:
        log.debug("Deriva: no se pudo leer la montura (%s)", e)
        return None
    deriva.estado.comprobar_apuntado(apuntado)
    if toca_dither:
        return None      # la corrección, si toca, va dentro del dither
    escala, lugar = _escala_y_lugar()
    c = _correccion_deriva_pendiente(escala)
    if c is None:
        return None
    velocidad = _config_dithering()["velocidad_deg_s"]

    def corregir(tel):
        antes = dither.apuntado_icrs(tel)
        destino = antes.spherical_offsets_by(c[0] * u.arcsec, c[1] * u.arcsec)
        metodo = "goto"
        if velocidad > 0:
            tolerancia = max(dither.TOLERANCIA_MINIMA_ARCMIN, dither.TOLERANCIA_FRACCION * math.hypot(*c) / 60.0)
            try:
                correccion_ejes.ir_a(tel, destino, lugar, velocidad_max=velocidad, tolerancia_arcmin=tolerancia)
                metodo = "ejes"
            except correccion_ejes.ErrorCorreccion as e:
                log.warning("Deriva: movimiento por ejes fallido (%s); se hace con GoTo", e)
        if metodo == "goto":
            dither._goto(tel, destino, time.sleep)
        despues, movido = dither.medir_movimiento(tel, antes)
        return metodo, despues, movido

    metodo, despues, movido = montura.ejecutar(corregir, timeout=120)
    movido = movido or c
    estado_dither.desplazar_origen(c)          # que el dither no la tome por un movimiento ajeno
    deriva.estado.anotar_movimiento(movido, movido, despues)
    time.sleep(asentamiento_montura("Dithering"))
    log.info("Deriva corregida (%s): %.0f″ este, %.0f″ norte (movido %.0f″, %.0f″)", metodo, c[0], c[1], *movido)
    return _("{px} px ({arcsec}\") hacia el {rumbo}",
             px=round(math.hypot(*c) / escala), arcsec=round(math.hypot(*c)), rumbo=_(_rumbo(*c)))


def hacer_dither():
    """
    Lleva la montura a un punto al azar a hasta `amplitud_px` píxeles del punto de partida
    (dither.py: alrededor del mismo sitio, no un paso más desde el anterior; con MoveAxis y
    sin Sync) y espera a que se asiente. Se ejecuta desde el bucle de captura entre fotos.
    Devuelve una descripción tipo "12 px (38") hacia el NE, a 9 px del punto de partida".
    """
    conf = _config_dithering()
    escala, lugar = _escala_y_lugar()
    # La corrección de la deriva, si toca, va en este mismo movimiento (deriva.py)
    correccion = _correccion_deriva_pendiente(escala)
    habia_origen = estado_dither.origen is not None
    r = montura.ejecutar(lambda tel: estado_dither.mover(tel, conf["amplitud_px"] * escala, lugar,
                                                         velocidad=conf["velocidad_deg_s"],
                                                         correccion=correccion), timeout=120)
    if r["nuevo_origen"] and habia_origen:
        deriva.estado.reiniciar("la montura se ha movido fuera del dither")
    deriva.estado.anotar_movimiento(r["movido_real"], r["correccion"] or (0.0, 0.0), r["apuntado"])
    if r["correccion"]:
        c = r["correccion"]
        bucle.anotar_deriva(_("{px} px ({arcsec}\") hacia el {rumbo}, con el dither",
                              px=round(math.hypot(*c) / escala), arcsec=round(math.hypot(*c)), rumbo=_(_rumbo(*c))))
        log.info("Deriva corregida con el dither: %.0f″ este, %.0f″ norte", c[0], c[1])
    time.sleep(conf["asentamiento_s"])
    de, dn = r["movido"]
    arcsec = math.hypot(de, dn)
    rumbo = _rumbo(de, dn)
    log.info("Dither (%s%s): %.0f″ hacia el %s, queda a %.0f″ del punto de partida%s", r["metodo"],
             f", residuo {r['residuo_arcmin']:.2f}′" if r["residuo_arcmin"] is not None else "",
             arcsec, rumbo, math.hypot(*r["posicion"]), " (nuevo)" if r["nuevo_origen"] else "")
    return _("{px} px ({arcsec}\") hacia el {rumbo}, a {lejos} px del punto de partida",
             px=round(arcsec / escala), arcsec=round(arcsec), rumbo=_(rumbo),
             lejos=round(math.hypot(*r["posicion"]) / escala))


# Volteo de meridiano de una alemana durante el apilado (meridiano.py). Sin SideOfPier en el
# driver se recuerda adónde se volteó, para no repetirlo con el mismo objeto.
_volteo_meridiano = {"hecho_en": None}
SEPARACION_MISMO_OBJETO_DEG = 1.0


def _objetivo_volteo(actual):
    """
    Adónde volver tras el volteo o el reenfoque (SkyCoord ICRS): el encuadre de la primera foto del
    apilado (deriva.py), el último GoTo o el punto de partida del dither, el primero que esté a menos
    de 1° de donde apunta la montura, y si no, donde apunta ahora. El encuadre va antes que el GoTo
    porque el usuario pudo afinarlo después con «Apunta aquí» o con el pad, y antes que lo que dice
    la montura porque su idea de dónde apunta puede ir unos minutos de arco desviada.
    """
    candidatos = []
    encuadre = deriva.estado.encuadre(actual)
    if encuadre is not None:
        candidatos.append((encuadre, ULTIMO_GOTO.get("objeto") or ""))
    if ULTIMO_GOTO.get("ra") is not None:
        candidatos.append((SkyCoord(ra=float(ULTIMO_GOTO["ra"]) * u.hourangle, dec=float(ULTIMO_GOTO["dec"]) * u.deg),
                           ULTIMO_GOTO.get("objeto") or ""))
    if estado_dither.origen is not None:
        candidatos.append((estado_dither.origen, ""))
    for c, nombre in candidatos:
        if float(c.separation(actual).deg) < SEPARACION_MISMO_OBJETO_DEG:
            return c, nombre
    return actual, ""


def _recentrar_tras_volteo(objetivo, nombre, turno, conf):
    """
    Recentra con plate solving en `objetivo` (SkyCoord ICRS) tras un volteo. Devuelve el dict
    para el bucle (meridiano.py) con `accion`:
      None     centrado (o lo más cerca que llega la montura): se sigue apilando
      esperar  no resolvió (nubes, un árbol): queda pendiente y el apilado espera; se reintenta
               cada RecentradoPendiente.REINTENTO_S, sin límite, hasta que salga
      error    falló por otra causa: con [Meridiano] si_falla_recentrado = pausar el bucle se pausa
    y `texto` para el mensaje.
    """
    pendiente_r = meridiano.recentrado
    try:
        hilo = centrado.trabajo_centrado.iniciar(
            camara, montura, objetivo.ra.hour, objetivo.dec.deg, objeto=nombre or _("volteo de meridiano"),
            calcular_altitud=calcular_altitud, altura_minima=float(ALTURA_MINIMA), turno=turno)
        hilo.join(timeout=900)
    except RuntimeError as e:
        pendiente_r.limpiar()
        return {"accion": None, "texto": _("sin recentrar: {e}", e=e)}
    res = centrado.trabajo_centrado.estado()
    resultado = res.get("resultado") or ""
    texto = _("recentrado: {r}", r=res.get("detalle") or resultado or "?")
    if resultado == "error" and res.get("sin_resolver") and centrado.trabajo_centrado.turno_vigente(turno):
        pendiente_r.marcar(objetivo, nombre, turno)
        log.warning("Meridiano: el recentrado tras el volteo no resuelve (intento %d); el apilado espera y se "
                    "reintenta en %.0f s", pendiente_r.intentos, pendiente_r.REINTENTO_S)
        if pendiente_r.intentos == 1:
            voz.decir(_("No se puede recentrar tras el volteo: no se ven estrellas. El apilado espera y se reintenta cada dos minutos"))
        return {"accion": "esperar", "texto": texto}
    pendiente_r.limpiar()
    if resultado == "error":
        log.warning("Meridiano: el recentrado tras el volteo ha fallado (%s)", res.get("error_final") or res.get("detalle"))
        if conf["si_falla_recentrado"] == "pausar":
            return {"accion": "error", "texto": _("no se pudo recentrar tras el volteo: {e}", e=res.get("detalle") or "?")}
    elif resultado in ("centrado", "fuera_tolerancia", "sin_mejora"):
        # La montura se ha movido: el dither y la deriva parten del encuadre nuevo
        estado_dither.reiniciar()
        deriva.estado.reiniciar("recentrado tras el volteo")
        if resultado != "centrado":
            # Resuelve pero la montura no afina (holgura, se acaban las vueltas): repetir no suele
            # servir y no se pierde la noche por unos minutos de arco. Se sigue apilando y se avisa.
            log.warning("Meridiano: tras el volteo el objeto no queda dentro de la tolerancia (%s); se sigue apilando",
                        res.get("detalle"))
            voz.decir(_("Tras el volteo el objeto no ha quedado del todo centrado; sigue el apilado"))
    return {"accion": None, "texto": texto}


def vigilar_meridiano():
    """
    Antes de cada foto del bucle del apilado (bucle_captura.py): con una alemana, espera si la
    foto acabaría pasado el margen del meridiano y voltea cuando toca (meridiano.py), recentra
    con plate solving y deja el dither con un punto de partida nuevo.
    """
    conf = meridiano.leer_config()
    if not montura.esta_conectado() or not meridiano.aplica(conf, _montura_info["modo"]):
        return {"accion": "nada"}
    try:
        ra_m, dec_m, lado = montura.ejecutar(
            lambda tel: (tel.RightAscension, tel.Declination, meridiano.leer_lado(tel)), timeout=10)
    except ErrorHardware as e:
        log.warning("Meridiano: no se pudo leer la montura (%s)", e)
        return {"accion": "nada"}
    ra_i, dec_i = coordenadas.desde_montura(ra_m, dec_m)
    actual = SkyCoord(ra=ra_i * u.hourangle, dec=dec_i * u.deg)
    hecho = _volteo_meridiano["hecho_en"]
    volteado = hecho is not None and float(hecho.separation(actual).deg) < SEPARACION_MISMO_OBJETO_DEG
    pendiente_r = meridiano.recentrado
    if pendiente_r.pendiente():
        if (not centrado.trabajo_centrado.turno_vigente(pendiente_r.turno)
                or float(pendiente_r.objetivo.separation(actual).deg) >= SEPARACION_MISMO_OBJETO_DEG):
            log.info("Meridiano: la montura ya no está en el objeto del volteo; se deja de esperar al recentrado")
            pendiente_r.limpiar()
        elif calcular_altitud(pendiente_r.objetivo.ra.hour, pendiente_r.objetivo.dec.deg) < float(ALTURA_MINIMA):
            # Esperando a que se despeje, el objeto ha bajado de la altura mínima: ya no se va a
            # poder recentrar (y tapado por un árbol el centrado no lo vería, porque no resuelve)
            pendiente_r.limpiar()
            log.warning("Meridiano: el objeto ha bajado de la altura mínima esperando al recentrado tras el volteo")
            return {"accion": "error", "mensaje": _("el objeto ha bajado de la altura mínima sin poder recentrar tras el volteo")}
        else:
            faltan = pendiente_r.segundos_para_reintentar()
            if faltan > 0:
                return {"accion": "esperar",
                        "mensaje": _("recentrando tras el volteo: no se resuelve (intento {n}); se reintenta en {s} s",
                                     n=pendiente_r.intentos, s=round(faltan))}
            log.info("Meridiano: se reintenta el recentrado tras el volteo (intento %d)", pendiente_r.intentos + 1)
            r = _recentrar_tras_volteo(pendiente_r.objetivo, pendiente_r.nombre, pendiente_r.turno, conf)
            if r["accion"] == "esperar":
                return {"accion": "esperar", "mensaje": _("recentrando tras el volteo: {t}", t=r["texto"])}
            if r["accion"] == "error":
                return {"accion": "error", "mensaje": r["texto"]}
            voz.decir(_("Recentrado tras el volteo de meridiano; sigue el apilado"))
            return {"accion": "recentrado", "mensaje": _("Recentrado tras el volteo: {m}", m=r["texto"])}
    ha = meridiano.angulo_horario_h(ra_m, time.time(), LONGITUD_OBSERVATORIO)
    if ha < -0.1:
        _volteo_meridiano["hecho_en"] = None     # antes del meridiano: el volteo apuntado es de otra noche
        volteado = False
    exposicion = float(_PARAMETROS_BUCLE.get("exposicion") or EXPOSICION)
    accion = meridiano.decidir(ha, lado, exposicion, conf, volteado=volteado)
    minutos = meridiano.minutos_para_voltear(ha, conf)
    pendiente = lado != meridiano.LADO_ESTE if lado is not None else not volteado
    aviso = (_("volteo de meridiano en {n} min", n=max(0, round(minutos)))
             if pendiente and abs(ha) <= 6.0 and minutos <= 120 else "")
    if accion == meridiano.NADA:
        return {"accion": "nada", "aviso": aviso}
    if accion == meridiano.ESPERAR:
        return {"accion": "esperar", "aviso": aviso,
                "mensaje": _("volteo de meridiano en {n} min: no se empieza una foto que acabaría después",
                             n=max(1, round(minutos)))}

    objetivo, nombre = _objetivo_volteo(actual)
    turno = centrado.trabajo_centrado.turno_actual()     # un GoTo o un aparcado posterior anula el recentrado
    log.info("Meridiano: volteo con HA %+.2f h, lado %s, hacia %s", ha, lado, objetivo.to_string("hmsdms"))
    voz.decir(_("Volteo de meridiano: la montura gira al otro lado del pilar"))
    ra_t, dec_t = coordenadas.a_montura(objetivo.ra.hour, objetivo.dec.deg)
    try:
        r = montura.ejecutar(lambda tel: meridiano.voltear(tel, ra_t, dec_t), timeout=600)
    except (meridiano.ErrorVolteo, ErrorHardware) as e:
        return {"accion": "error", "mensaje": str(e)}
    _volteo_meridiano["hecho_en"] = objetivo
    _apuntado_cache["t"] = 0.0          # la orientación de la cámara cambia con el lado del pilar
    estado_dither.reiniciar()           # el dither arranca de nuevo alrededor del objeto recentrado
    deriva.estado.reiniciar("volteo de meridiano")   # campo girado 180° y otro lado del pilar: otra referencia
    time.sleep(asentamiento_montura())
    mensaje = _("Volteo de meridiano hecho{forzado}", forzado=_(" (forzado con SideOfPier)") if r["forzado"] else "")
    meridiano.recentrado.limpiar()
    if conf["recentrar"]:
        rc = _recentrar_tras_volteo(objetivo, nombre, turno, conf)
        mensaje += " · " + rc["texto"]
        if rc["accion"] == "error":
            log.info("Meridiano: %s", mensaje)
            return {"accion": "error", "mensaje": rc["texto"]}
        if rc["accion"] == "esperar":
            mensaje += " · " + _("el apilado espera hasta poder recentrar")
    if not meridiano.recentrado.pendiente():
        voz.decir(_("Volteo de meridiano hecho; sigue el apilado"))
    log.info("Meridiano: %s", mensaje)
    return {"accion": "volteado", "mensaje": mensaje}


# ¿Se ha ido el foco? (reenfoque.py) Antes de cada foto del apilado: si las estrellas han
# engordado, con enfocador motorizado se reenfoca solo en el sitio; sin él, se avisa por voz y
# en Apilado, que ofrece ir a una estrella brillante para enfocar con la Bahtinov y volver.
_aviso_foco = {"hora": "", "texto": ""}


def _reenfoque_automatico_posible():
    """El autoenfoque en el sitio necesita el enfocador motorizado y el vivo (cámara por SDK)."""
    return enfocador.configurado() and camara_sdk.es_sdk(_dispositivos()["driver_camara"])


def vigilar_foco():
    """True si el bucle no debe exponer ahora porque se acaba de lanzar un reenfoque automático."""
    conf = reenfoque.leer_config()
    vig = reenfoque.vigilante
    vig.poner_umbral(conf["umbral"])
    if not conf["aviso"] or pausa_enfoque.activo or pausa_darks.activo:
        return False
    if not vig.toca_avisar():
        return False
    e = vig.estado()
    if e["por_noche"]:
        # La deriva va repartida entre teselas u objetos: la referencia es la mejor de la noche
        e = dict(e, mejor=e["mejor_noche"], aumento=e["aumento_noche"])
    log.info("Foco perdido: las estrellas miden %.2f px frente a %.2f px de la mejor (+%.0f %%)",
             e["actual"], e["mejor"], e["aumento"])
    if (conf["automatico"] and _reenfoque_automatico_posible()
            and pausa_enfoque.puede_automatico(conf["minutos_entre_automaticos"])):
        try:
            pausa_enfoque.iniciar("auto", automatico=True)
            _aviso_foco.update(hora=datetime.now().strftime("%H:%M"), texto="")
            return True
        except (RuntimeError, ValueError) as ex:
            log.warning("Reenfoque automático: no se pudo empezar (%s)", ex)
    texto = _("Las estrellas han engordado un {p} % ({antes} → {ahora} px): parece que se ha ido el foco",
              p=round(e["aumento"]), antes=fmt_num(e["mejor"], 1), ahora=fmt_num(e["actual"], 1))
    _aviso_foco.update(hora=datetime.now().strftime("%H:%M"), texto=texto)
    voz.decir(_("Las estrellas han engordado: parece que se ha ido el foco. Reenfoca desde Apilado"))
    return False


# Bucle de captura del apilado en el servidor (ver bucle_captura.py). Se
# define aquí y se conecta a capturar_y_guardar más abajo, cuando exista.
from bucle_captura import BucleCaptura
bucle = BucleCaptura(
    capturar=lambda usar_dark: capturar_y_guardar(apilar=True, usar_dark=usar_dark,
                                                  generar_preview=False, descripcion=_("Apilado"), en_bucle=True),
    camara=camara,
    otros_trabajos=(darks.trabajo_darks, centrado.trabajo_centrado, foto_continua.trabajo_continuo),
    dither=hacer_dither,
    deriva=preparar_foto_deriva,
    meridiano=vigilar_meridiano,
    foco=vigilar_foco,
)
_cfg_dither = _config_dithering()
bucle.configurar_dithering(_cfg_dither["activado"], _cfg_dither["cada_n_fotos"])


def _parametros_pausa_darks():
    """Los de las fotos del apilado en curso; si aún no ha hecho ninguna, los de config.ini."""
    conf = _config_darks()
    p = {"exposicion": conf["exposicion"], "ganancia": conf["ganancia"], "binning": conf["binning"]}
    p.update(_PARAMETROS_BUCLE)
    p["numero_darks"] = conf["numero_darks"]
    return p


# «Pausar y hacer darks» a la temperatura actual del sensor sin cortar el apilado (pausa_darks.py)
from pausa_darks import PausaDarks
pausa_darks = PausaDarks(
    bucle=bucle, camara=camara, trabajo_darks=darks.trabajo_darks,
    pausar_apilado=pausar_apilado, reanudar_apilado=reanudar_apilado,
    parametros=_parametros_pausa_darks,
    cancelar_captura=lambda: estado_captura.cancelar.set(),
    captura_en_curso=lambda: estado_captura.como_dict()["en_curso"],
    decir=lambda texto: voz.decir(texto),
)


# Reenfocar sin cortar el apilado, el plan o el mosaico (reenfoque.py): en el sitio con el
# enfocador motorizado, o yendo a una estrella brillante para enfocar a mano con la Bahtinov
_enfoque_antes_del_reenfoque = {"activo": None}
_turno_reenfoque = {"turno": None}      # el del último movimiento del reenfoque (centrado.nuevo_goto)


def _posicion_para_volver():
    """(ra_h, dec_deg) J2000 del encuadre del apilado, adonde se vuelve y se recentra tras reenfocar."""
    objetivo, __ = _objetivo_volteo(montura.ejecutar(dither.apuntado_icrs, timeout=10))
    return float(objetivo.ra.hour), float(objetivo.dec.deg)


def _estrella_para_reenfocar(ra_h, dec_deg):
    return reenfoque.estrella_cercana(guia.ESTRELLAS_ENFOQUE, ra_h, dec_deg,
                                      altura=lambda r, d: calcular_altitud(ra=r, dec=d),
                                      altura_minima=max(25.0, float(ALTURA_MINIMA)))


def _vivo_para_reenfocar(campo):
    """Enciende el vivo de noche con «Enfoque: solo verde», como el botón En vivo de Cámara."""
    def iniciar():
        if not camara_sdk.es_sdk(_dispositivos()["driver_camara"]):
            raise RuntimeError(_("el modo en vivo necesita la cámara por SDK"))
        if _enfoque_antes_del_reenfoque["activo"] is None:
            _enfoque_antes_del_reenfoque["activo"] = enfoque.activo()
        enfoque.poner(True)
        vivo_dia.trabajo_vivo.iniciar(camara, "paisaje", campo, compensacion=_compensacion_foto_dia, voz=voz)
    return iniciar


def _parar_vivo_del_reenfoque():
    if vivo_dia.trabajo_vivo.en_curso:
        vivo_dia.trabajo_vivo.parar()
        vivo_dia.trabajo_vivo.esperar(20)
    if _enfoque_antes_del_reenfoque["activo"] is not None:
        enfoque.poner(_enfoque_antes_del_reenfoque["activo"])
        _enfoque_antes_del_reenfoque["activo"] = None


def _centrar_vuelta_reenfoque(ra, dec, nombre, cancelar):
    # La montura ha ido y vuelto: otra referencia para la deriva y otra orientación si cambió de lado
    deriva.estado.reiniciar("reenfoque")
    _apuntado_cache["t"] = 0.0
    time.sleep(asentamiento_montura())
    r = centrar_y_esperar(nombre, ra, dec, cancelar=cancelar, turno=_turno_reenfoque["turno"])
    return r.get("detalle") or r.get("centrado") or ""


def _mover_para_reenfocar(ra, dec, cancelar):
    if calcular_altitud(ra=ra, dec=dec) < float(ALTURA_MINIMA):
        raise RuntimeError(_("el destino está por debajo de la altura mínima"))
    _turno_reenfoque["turno"] = centrado.trabajo_centrado.nuevo_goto()
    try:
        mover_montura_y_esperar(ra, dec, cancelar)
    except ErrorHardware as e:
        raise RuntimeError(str(e))


def _iniciar_vivo_reenfoque():
    # Entero en el sitio (el autoenfoque mide las estrellas del campo); la mitad en la estrella brillante
    _vivo_para_reenfocar(1.0 if pausa_enfoque.modo == "auto" else 0.5)()
    # El autoenfoque empieza cuando el vivo ya da fotogramas (pasar la cámara al SDK tarda unos segundos)
    fin = time.time() + 40
    while time.time() < fin:
        e = vivo_dia.trabajo_vivo.estado()
        if not e.get("en_curso"):
            raise RuntimeError(e.get("error") or _("el modo en vivo no ha arrancado"))
        if e.get("fase") == "en vivo":
            return
        time.sleep(0.5)


def _iniciar_autoenfoque_reenfoque():
    autoenfoque.trabajo.iniciar(motor_enfoque, enfocador.leer_config(), metodo="curva", objetivo="paisaje", voz=voz,
                                vivo_activo=lambda: vivo_dia.trabajo_vivo.en_curso,
                                guardar_config=lambda valores: _guardar_en_config("Enfocador", valores),
                                volver_si_falla=True)


from reenfoque import PausaEnfoque
pausa_enfoque = PausaEnfoque(
    bucle=bucle, camara=camara, pausar_apilado=pausar_apilado, reanudar_apilado=reanudar_apilado,
    captura_en_curso=lambda: estado_captura.como_dict()["en_curso"],
    posicion_actual=_posicion_para_volver, estrella_cercana=_estrella_para_reenfocar,
    mover=_mover_para_reenfocar, centrar=_centrar_vuelta_reenfoque,
    vivo_iniciar=_iniciar_vivo_reenfoque, vivo_parar=_parar_vivo_del_reenfoque,
    autoenfoque_iniciar=_iniciar_autoenfoque_reenfoque, autoenfoque_estado=autoenfoque.trabajo.estado,
    autoenfoque_parar=autoenfoque.trabajo.parar,
    al_terminar=lambda enfocado: reenfoque.vigilante.reiniciar("reenfocado", noche=True),
    decir=lambda texto: voz.decir(texto),
)


def conectar_telescopio():
    """Conecta la montura si no lo está. Devuelve True si está disponible."""
    try:
        montura.ejecutar(lambda tel: None, timeout=30)
        return True
    except ErrorHardware as e:
        print(f"Error al conectar telescopio: {e}")
        voz.decir(_("No se ha podido conectar con el telescopio"))
        humor.decir("conexion_fallo")
        return False



#@app.before_request
#def verificar_autenticacion():
#    rutas_publicas = {'/login', '/static/', '/logout'}  # añadir más si hace falta
#    if request.path.startswith('/static/'):
#        return  # permitir archivos estáticos como CSS/JS

#    if 'usuario' not in session and request.path not in rutas_publicas:
#        return redirect(url_for('login'))
@app.before_request
def verificar_autenticacion():
    rutas_publicas = {
        '/login', '/logout', '/static/',
        '/bienvenida',   # alta del primer usuario; solo responde mientras no haya ninguno
        # Teselas del «Cielo real» del planetario: el motor las pide sin cookies (credentials: "omit")
        # y son imágenes públicas del DSS; la ruta solo admite teselas HiPS válidas
        '/planetario/dss/',
    }

    # Primera petición desde otro dispositivo: ya no hace falta anunciar la IP
    if request.remote_addr not in ("127.0.0.1", "::1", None):
        anunciador.marcar_conectado(request.remote_addr)

    if any(request.path.startswith(r) for r in rutas_publicas):
        return  # Permitir rutas públicas

    # Verificar sesión iniciada
    if 'usuario' not in session:
        return redirect(url_for('login'))



# Conexión automática al entrar: montura Y cámara, en segundo plano para no
# bloquear el login (la montura puede tardar 30 s en fallar). El botón
# Conectar/Reconectar del menú queda para reintentar o aplicar otro driver.
_conexion_auto = {"en_curso": False, "lock": threading.Lock()}


def _conectar_equipo_completo():
    """Stellarium + montura + cámara. Devuelve el mismo dict que /conectar-equipo."""
    resultado = {"montura": False, "camara": False, "errores": []}
    if usar_stellarium():
        try:
            lanzar_stellarium_si_no_esta_activo()
        except Exception as e:
            resultado["errores"].append(f"Stellarium: {e}")
    try:
        if montura.esta_conectado():
            montura.reconectar(timeout=30)
        else:
            montura.ejecutar(lambda tel: None, timeout=30)
        resultado["montura"] = True
    except ErrorHardware as e:
        resultado["errores"].append(_("Montura: {e}", e=e))
        voz.decir(_("No se ha podido conectar con el telescopio"))
        humor.decir("conexion_fallo")
    try:
        if camara.esta_conectado():
            camara.reconectar(timeout=30)
        else:
            camara.ejecutar(lambda cam: None, timeout=30)
        resultado["camara"] = True
    except ErrorHardware as e:
        resultado["errores"].append(_("Cámara: {e}", e=e))
        voz.decir(_("No se ha podido conectar con la cámara"))
        humor.decir("conexion_fallo")
    resultado["ok"] = resultado["montura"] and resultado["camara"]
    resultado["sistema"] = coordenadas.sistema() if resultado["montura"] else None
    resultado["modo_montura"] = _montura_info["modo"] if resultado["montura"] else None
    return resultado


def iniciar_conexion():
    """Tras el login: conectar todo el equipo sin hacer esperar al usuario."""
    with _conexion_auto["lock"]:
        if _conexion_auto["en_curso"]:
            return
        _conexion_auto["en_curso"] = True

    def _tarea():
        try:
            r = _conectar_equipo_completo()
            log.info("Conexión automática tras el login: montura=%s cámara=%s %s", r["montura"], r["camara"], r["errores"] or "")
        except Exception:
            log.exception("Error en la conexión automática")
        finally:
            with _conexion_auto["lock"]:
                _conexion_auto["en_curso"] = False

    threading.Thread(target=_tarea, name="conexion-auto", daemon=True).start()

@app.route("/")
def home():
    if 'usuario' not in session:
        return redirect(url_for('login'))
    return render_template("home.html")


import threading
import tempfile
import ctypes

@app.route('/salir')
def salir():
    # 1) Desconectar telescopio
    desconectar_telescopio()
    # 2) Reiniciar info GOTO
    eliminar_info_goto()
    # 3) Desconectar cámara si es posible
    desconectar_camara()
    # 4) Cerrar sesión
    session.pop('usuario', None)

    # 5) Intentar shutdown de Werkzeug (modo desarrollo)
    shutdown = request.environ.get('werkzeug.server.shutdown')
    if shutdown:
        shutdown()

    # 6) En 0.5 s liberamos la consola y matamos el proceso
    def kill_process():
        # Suelta la consola de Windows
        ctypes.windll.kernel32.FreeConsole()
        # Cierra el intérprete de Python inmediatamente
        os._exit(0)

    threading.Timer(0.5, kill_process).start()

    # 7) Renderiza la página de confirmación (después la consola desaparecerá)
    return render_template(
        'salir.html',
        mensaje=_("✅ Servidor detenido y proceso finalizado"),
        mostrar_volver=False
    )

# ─── Apagar o reiniciar el PC de campo desde el móvil ─────────────────────
# Windows programa el apagado con `shutdown` y deja unos segundos para
# cancelarlo (`shutdown /a`) por si se ha pulsado sin querer.
APAGADO_ESPERA_S = 15
_apagado = {"accion": None, "hasta": 0.0}


def _ejecutar_shutdown(argumentos):
    """Separado para poder sustituirlo en las pruebas."""
    return subprocess.run(["shutdown"] + argumentos, capture_output=True, text=True, timeout=15)


@app.route('/apagar')
def vista_apagar():
    return render_template('apagar.html', mostrar_volver=True, espera=APAGADO_ESPERA_S)


@app.route('/apagar/equipo', methods=['POST'])
def apagar_equipo():
    d = request.get_json(silent=True) or {}
    accion = d.get("accion")
    if accion not in ("apagar", "reiniciar"):
        return jsonify({"ok": False, "mensaje": _("Acción no válida")}), 400
    # Parar lo que haya en marcha y soltar el equipo antes de que Windows lo mate
    try:
        if bucle.activo:
            bucle.detener(_("Apagado del equipo"))
    except Exception:
        pass
    desconectar_telescopio()
    desconectar_camara()
    voz.decir(_("Apagando el equipo") if accion == "apagar" else _("Reiniciando el equipo"))
    humor.decir("apagado")
    args = ["/s" if accion == "apagar" else "/r", "/t", str(APAGADO_ESPERA_S), "/f",
            "/c", (_("ScopePower: apagado pedido desde el movil") if accion == "apagar"
                   else _("ScopePower: reinicio pedido desde el movil"))]
    try:
        r = _ejecutar_shutdown(args)
    except Exception as e:
        log.error("No se pudo programar el %s: %s", accion, e)
        return jsonify({"ok": False, "mensaje": (_("No se pudo programar el apagado: {e}", e=e) if accion == "apagar"
                                                 else _("No se pudo programar el reinicio: {e}", e=e))}), 500
    if r.returncode != 0:
        detalle = (r.stderr or r.stdout or "").strip()
        log.error("shutdown devolvió %s: %s", r.returncode, detalle)
        return jsonify({"ok": False, "mensaje": _("Windows no aceptó la orden: {detalle}", detalle=detalle or r.returncode)}), 500
    _apagado.update(accion=accion, hasta=time.time() + APAGADO_ESPERA_S)
    log.warning("%s del equipo programado en %s s", "Apagado" if accion == "apagar" else "Reinicio", APAGADO_ESPERA_S)
    return jsonify({"ok": True, "accion": accion, "espera": APAGADO_ESPERA_S})


@app.route('/apagar/cancelar', methods=['POST'])
def apagar_cancelar():
    try:
        r = _ejecutar_shutdown(["/a"])
    except Exception as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 500
    _apagado.update(accion=None, hasta=0.0)
    if r.returncode != 0:
        # 1116: no había ningún apagado en marcha (ya se canceló o ya pasó el plazo)
        return jsonify({"ok": False, "mensaje": _("No había ningún apagado pendiente")}), 409
    voz.decir(_("Apagado cancelado"))
    log.warning("Apagado del equipo cancelado desde el móvil")
    return jsonify({"ok": True})


# ─── Reiniciar solo ScopePower (el PC sigue encendido) ─────────────────────
# Si la app la arrancó lanzar_scopepower.bat (variable SCOPEPOWER_LANZADOR), basta
# con salir con código 3: el bat vuelve a arrancarla en la misma ventana. Si se
# lanzó a mano con python, se abre una consola nueva con la app y se sale.
CODIGO_SALIDA_REINICIO = 3


def _relanzar_a_mano():
    raiz = os.path.dirname(os.path.abspath(__file__))
    bat = os.path.join(raiz, "lanzar_scopepower.bat")
    if os.path.exists(bat):
        orden = f'ping -n 3 127.0.0.1 >nul & start "ScopePower" /D "{raiz}" "{bat}"'
    else:
        orden = f'ping -n 3 127.0.0.1 >nul & start "ScopePower" /D "{raiz}" "{sys.executable}" "{os.path.join(raiz, "ScopePower.py")}"'
    DETACHED = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(["cmd", "/c", orden], creationflags=DETACHED, close_fds=True)


def _terminar_para_reiniciar():
    try:
        ctypes.windll.kernel32.FreeConsole()
    except Exception:
        pass
    if os.environ.get("SCOPEPOWER_LANZADOR") == "1":
        os._exit(CODIGO_SALIDA_REINICIO)     # lanzar_scopepower.bat lo vuelve a arrancar
    try:
        _relanzar_a_mano()
    except Exception as e:
        log.error("No se pudo relanzar ScopePower: %s", e)
    os._exit(0)


@app.route('/reiniciar-app', methods=['POST'])
def reiniciar_app():
    try:
        if bucle.activo:
            bucle.detener(_("Reinicio de ScopePower"))
    except Exception:
        pass
    desconectar_telescopio()
    desconectar_camara()
    voz.decir(_("Reiniciando ScopePower"))
    log.warning("Reinicio de ScopePower pedido desde el móvil (%s)",
                "lo relanza lanzar_scopepower.bat" if os.environ.get("SCOPEPOWER_LANZADOR") == "1" else "se abre en una consola nueva")
    threading.Timer(0.8, _terminar_para_reiniciar).start()
    return jsonify({"ok": True, "espera": 8})


@app.route('/apagar/estado')
def apagar_estado():
    restante = max(0.0, _apagado["hasta"] - time.time()) if _apagado["accion"] else 0.0
    return jsonify({"accion": _apagado["accion"] if restante > 0 else None, "restante": round(restante)})


# ─── Actualizar ScopePower (Configuración) ─────────────────────────────────
# La consulta, la descarga y el pedido están en actualizar.py. La versión nueva se baja y se
# comprueba con la app en marcha; la copia de ficheros la hace actualizar_desde_github.bat con
# la app parada: aquí se cierra ScopePower con el código de salida 5 y lanzar_scopepower.bat
# ejecuta el .bat, que la vuelve a arrancar. Si la app se lanzó a mano con python, se deja un
# cmd aparte que hace lo mismo.
@app.route('/actualizar/estado')
def actualizar_estado():
    return jsonify(actualizar.estado())


# Para el Inicio: versión instalada y, si la consulta automática la ha visto, la nueva
@app.route('/actualizar/aviso')
def actualizar_aviso():
    return jsonify(actualizar.aviso())


@app.route('/actualizar/comprobar', methods=['POST'])
def actualizar_comprobar():
    return jsonify(actualizar.comprobar())


def _terminar_para_actualizar():
    try:
        ctypes.windll.kernel32.FreeConsole()
    except Exception:
        pass
    if os.environ.get("SCOPEPOWER_LANZADOR") == "1":
        os._exit(actualizar.CODIGO_SALIDA_ACTUALIZAR)     # lanzar_scopepower.bat actualiza y rearranca
    try:
        DETACHED = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(["cmd", "/c", actualizar.orden_actualizar_a_mano()], creationflags=DETACHED, close_fds=True)
    except Exception as e:
        log.error("No se pudo lanzar la actualización: %s", e)
    os._exit(0)


def _cerrar_para_actualizar():
    """Con la versión nueva ya descargada (o para volver a la anterior): suelta el equipo y cierra la app."""
    try:
        if bucle.activo:
            bucle.detener(_("Actualización de ScopePower"))
    except Exception:
        pass
    try:
        desconectar_telescopio()
        desconectar_camara()
    except Exception as e:
        log.warning("Al soltar el equipo antes de actualizar: %s", e)
    voz.decir(_("Actualizando ScopePower. Vuelvo en un par de minutos."))
    threading.Timer(0.8, _terminar_para_actualizar).start()


@app.route('/actualizar/aplicar', methods=['POST'])
def actualizar_aplicar():
    d = request.get_json(silent=True) or {}
    destino = d.get("destino", "release")
    if destino == "release":
        # Descarga en segundo plano: la web sigue el avance en /actualizar/estado y la app solo
        # se cierra (con _cerrar_para_actualizar) cuando la versión nueva está bajada y comprobada
        ok, mensaje = actualizar.empezar(_cerrar_para_actualizar)
        return jsonify({"ok": ok, "mensaje": mensaje, "espera": 600}), (200 if ok else 409)
    ok, mensaje = actualizar.pedir(destino)
    if not ok:
        return jsonify({"ok": False, "mensaje": mensaje}), 409
    _cerrar_para_actualizar()
    # La web sondea /estado-conexion hasta que la app vuelve: pip puede tardar varios minutos
    return jsonify({"ok": True, "mensaje": mensaje, "espera": 600})


# ─── Aparcar la montura antes de apagarla (cambio de batería) ─────────────
# Para el seguimiento y lleva la montura al cero de sus motores (ver aparcado.py): al
# encenderla de nuevo los codificadores vuelven a 0x800000 en esa misma posición y SynScan
# Pro, que al reconectar carga solo su último modelo de apuntado, sigue alineado. En una
# altacimutal no se usa Park (la «Hibernación» de SynScan Pro pregunta en la ventana del mini
# PC al reconectar). Sin acceso UDP a la montura (otro driver, simulador) se queda en altura 0 /
# acimut 0.
# Una ecuatorial (AlignmentMode, también la AZ-GTi en modo EQ) se aparca con el Park del driver,
# que la lleva a su posición de inicio (contrapesos abajo, mirando al polo): el cero de los
# motores en altura/acimut no tiene sentido en ella (el 19-nov la llevó al horizonte norte).
APARCAR_TIMEOUT_S = 600
_aparcado = {"en_curso": False, "fase": "", "resultado": None, "lector": None, "sin_udp_hasta": 0.0}


def _conf_udp():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    return (cfg.get("Seguimiento", "udp_host", fallback="192.168.4.1") or "192.168.4.1",
            cfg.getint("Seguimiento", "udp_puerto", fallback=11880))


def _lector_codificadores():
    """LectorCodificadores reutilizado entre consultas (lee los pasos por vuelta una vez)."""
    if _aparcado["lector"] is None:
        # Sin respuesta hace poco (otro driver, montura apagada): no esperar otra vez en cada consulta
        if time.time() < _aparcado["sin_udp_hasta"]:
            raise ErrorHardware(_("la montura no contesta por UDP"))
        host, puerto = _conf_udp()
        try:
            _aparcado["lector"] = aparcado.LectorCodificadores(host, puerto, timeout_s=0.4)
        except Exception:
            _aparcado["sin_udp_hasta"] = time.time() + 30
            raise
    return _aparcado["lector"]


def _soltar_lector():
    lector, _aparcado["lector"] = _aparcado["lector"], None
    if lector is not None:
        try:
            lector.cerrar()
        except Exception:
            pass


def _esperar_quieta(tel, maximo_s, que):
    inicio = time.time()
    time.sleep(0.5)
    while tel.Slewing:
        if time.time() - inicio > maximo_s:
            try:
                tel.AbortSlew()
            except Exception:
                pass
            raise ErrorHardware(_("la montura no terminó {que} en {s} s", que=que, s=round(maximo_s)))
        time.sleep(0.5)


def _mover_altaz(tel, az, alt, esperar_quieta):
    """
    GoTo a una altura/acimut. Si el driver no admite SlewToAltAz, se convierte a AR/Dec
    con la hora y el lugar de ahora (como «Apunta aquí») y se apaga el seguimiento al llegar.
    """
    if getattr(tel, "CanSlewAltAz", False):
        aparcado.mover_altaz(tel, az, alt, esperar_quieta)
        return
    marco = AltAz(obstime=Time.now(), location=EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg,
                                                               height=ALTITUD_OBSERVATORIO * u.m))
    destino = SkyCoord(az=(az % 360.0) * u.deg, alt=alt * u.deg, frame=marco).icrs
    ra, dec = coordenadas.a_montura(float(destino.ra.hour), float(destino.dec.deg))
    tel.Tracking = True           # ASCOM exige seguimiento para un GoTo en AR/Dec
    try:
        if getattr(tel, "CanSlewAsync", False):
            tel.SlewToCoordinatesAsync(ra, dec)
        else:
            tel.SlewToCoordinates(ra, dec)
        esperar_quieta(tel, 180, _("el movimiento"))
    finally:
        tel.Tracking = False


def _es_ecuatorial(tel):
    """True si el driver dice que la montura trabaja en ecuatorial (AlignmentMode 1 o 2)."""
    try:
        return MODOS_MONTURA.get(int(tel.AlignmentMode)) in ("ecuatorial", "ecuatorial_alemana")
    except Exception:
        return False


def _aparcar_ecuatorial(tel):
    """
    Ecuatorial: Park del driver, que la deja en su posición de inicio y para el seguimiento.
    Sin Park, solo se para el seguimiento: llevarla a casa a mano. Hilo de la montura.
    """
    if not getattr(tel, "CanPark", False):
        if getattr(tel, "CanFindHome", False):
            _aparcado["fase"] = _("Llevando la montura ecuatorial a su posición de inicio...")
            tel.FindHome()
            _esperar_quieta(tel, 180, _("el movimiento"))
        try:
            tel.Tracking = False
        except Exception:
            pass
        if getattr(tel, "AtHome", False):
            return {"ok": True, "ecuatorial": True, "park": False, "en_cero": True, "sin_udp": True, "desfase": None,
                    "avisos": [], "alt": float(tel.Altitude), "az": float(tel.Azimuth)}
        return {"ok": True, "ecuatorial": True, "park": False, "en_cero": False, "sin_udp": True, "desfase": None,
                "avisos": [_("el driver de la montura no sabe aparcar: el seguimiento está parado, "
                             "pero lleva el tubo a la posición de inicio a mano antes de apagar")],
                "alt": float(tel.Altitude), "az": float(tel.Azimuth)}
    _aparcado["fase"] = _("Aparcando la montura ecuatorial en su posición de inicio...")
    try:
        if getattr(tel, "AtPark", False):
            tel.Unpark()        # aparcada de antes: se repite el Park para dejarla donde toca
    except Exception:
        pass
    tel.Park()
    # Park es síncrono en ASCOM, pero algunos drivers vuelven antes de llegar
    inicio = time.time()
    while time.time() - inicio < 180:
        try:
            if tel.AtPark and not tel.Slewing:
                break
        except Exception:
            break
        time.sleep(0.5)
    en_casa = bool(getattr(tel, "AtPark", False))
    avisos = [] if en_casa else [_("el driver no confirma que la montura haya llegado a la posición de aparcado")]
    return {"ok": True, "ecuatorial": True, "park": True, "en_cero": en_casa, "sin_udp": True, "desfase": None,
            "avisos": avisos, "alt": float(tel.Altitude), "az": float(tel.Azimuth)}


def _aparcar(tel):
    """Se ejecuta en el hilo de la montura. Devuelve un dict con lo que se ha hecho."""
    from hardware import _mensaje_com
    if _es_ecuatorial(tel):
        return _aparcar_ecuatorial(tel)
    avisos = []
    try:
        if tel.AtPark:      # aparcada desde SynScan Pro: hay que desaparcar para poder moverla
            tel.Unpark()
    except Exception:
        pass
    tel.Tracking = False          # ASCOM exige el seguimiento apagado para SlewToAltAz

    _aparcado["sin_udp_hasta"] = 0.0          # al aparcar se intenta siempre
    try:
        lector = _lector_codificadores()
    except Exception as e:
        lector = None
        _soltar_lector()
        avisos.append(_("no se pueden leer los motores por la wifi de la montura ({e}): "
                        "queda en altura 0 / acimut 0, que no es exactamente el cero de los motores", e=e))
        log.warning("Aparcar: sin lectura UDP de los codificadores: %s", e)

    if lector is None:
        _aparcado["fase"] = _("Llevando el tubo a altura 0°, acimut 0°...")
        _mover_altaz(tel, 0.0, 0.0, _esperar_quieta)
        return {"ok": True, "en_cero": False, "sin_udp": True, "avisos": avisos,
                "alt": float(tel.Altitude), "az": float(tel.Azimuth), "desfase": None}

    signos = aparcado.leer_signos()
    try:
        r = aparcado.ir_al_cero(tel, lector, _esperar_quieta, signos=signos, mover=_mover_altaz,
                                fase=lambda texto: _aparcado.update(fase=texto))
    except Exception:
        _soltar_lector()
        raise
    if None not in r["signos"] and r["signos"] != signos:
        aparcado.guardar_signos(r["signos"])
    if not r["en_cero"]:
        avisos.append(_("no ha llegado del todo al cero de los motores (desfase {az}′ en acimut, {alt}′ en altura)",
                        az=fmt_num(r['desfase'][0] * 60, 1), alt=fmt_num(r['desfase'][1] * 60, 1)))
    try:
        tel.Tracking = False
    except Exception:
        pass
    r.update(ok=True, sin_udp=False, avisos=avisos)
    return r


def _trabajo_aparcar():
    try:
        try:
            if bucle.activo:
                bucle.detener(_("Aparcar la montura"))
        except Exception:
            pass
        centrado.trabajo_centrado.nuevo_goto()      # el centrado que esperaba tras un GoTo no la saca del aparcado
        _pad_parar("aparcar la montura")
        r = montura.ejecutar(_aparcar, timeout=APARCAR_TIMEOUT_S)
        log.warning("Montura aparcada: %s", r)
        if r["en_cero"]:
            voz.decir(_("Montura aparcada. Ya puedes apagarla"))
        elif r.get("ecuatorial"):
            voz.decir(_("Seguimiento parado, pero la montura no está aparcada"))
        else:
            voz.decir(_("Seguimiento parado, pero la montura no ha llegado al cero de los motores"))
    except Exception as e:
        log.error("No se pudo aparcar la montura: %s", e)
        voz.decir(_("No se ha podido aparcar la montura"))
        r = {"ok": False, "mensaje": str(e)}
    _aparcado.update(en_curso=False, fase="", resultado=r)


# ─── Acabar la noche solo (fin_noche.py): foto guardada y montura detenida ─────────────

def _deps_fin_noche():
    """Las piezas de ScopePower que necesita el vigilante del fin de la noche."""
    from types import SimpleNamespace

    def situacion():
        plan, mosa, b = plan_sesion.trabajo_plan, mosaico.trabajo_mosaico, bucle.estado()
        return {"bucle": b["activo"], "pausado": b["pausado"], "motivo_pausa": b["motivo_pausa"], "mensaje": b["mensaje"],
                "errores": bucle.detenido_por_errores,
                "plan": plan.en_curso, "plan_pausado": plan.pausado, "plan_fase": plan.fase,
                "plan_resultado": plan.resultado, "plan_mensaje": plan.mensaje,
                "mosaico": mosa.en_curso, "mosaico_pausado": mosa.pausado, "mosaico_resultado": mosa.resultado,
                "mosaico_mensaje": mosa.mensaje,
                "atendido": pausa_darks.activo or pausa_enfoque.activo, "ocupado": bool(_trabajos_en_curso()),
                "sin_espacio": bool(_sin_espacio_en_disco()), "turno": centrado.trabajo_centrado.turno_actual(),
                "archivo": GUARDADO["archivo"]}

    def leer_montura():
        if not montura.esta_conectado():
            return None
        try:
            ra_m, dec_m, moviendose, siguiendo, lado = montura.ejecutar(
                lambda tel: (tel.RightAscension, tel.Declination, bool(tel.Slewing), bool(tel.Tracking), meridiano.leer_lado(tel)),
                timeout=10, conectar=False)
        except Exception as e:
            log.warning("Fin de la noche: no se pudo leer la montura (%s)", e)
            return None
        if moviendose:
            return None
        ra, dec = coordenadas.desde_montura(ra_m, dec_m)
        tras_volteo = None
        conf = meridiano.leer_config()
        if meridiano.aplica(conf, _montura_info["modo"]):
            ha = meridiano.angulo_horario_h(ra_m, time.time(), LONGITUD_OBSERVATORIO)
            hecho = _volteo_meridiano["hecho_en"]
            volteado = hecho is not None and fin_noche.separacion_deg((hecho.ra.hour, hecho.dec.deg), (ra, dec)) < SEPARACION_MISMO_OBJETO_DEG
            if 0 < ha <= 6.0 and (lado != meridiano.LADO_ESTE if lado is not None else not volteado):
                tras_volteo = -meridiano.minutos_para_voltear(ha, conf)
        return {"ra": float(ra), "dec": float(dec), "alt": float(calcular_altitud(ra, dec)), "siguiendo": siguiendo,
                "tras_volteo_min": tras_volteo}

    def esperar(condicion, segundos):
        fin = time.time() + segundos
        while not condicion() and time.time() < fin:
            time.sleep(0.5)

    def detener_todo(motivo):
        plan, mosa = plan_sesion.trabajo_plan, mosaico.trabajo_mosaico
        plan.detener(motivo)
        mosa.detener(motivo)
        bucle.detener(motivo)
        pausar_apilado()
        centrado.trabajo_centrado.cancelar()         # también el centrado en marcha o el que espera tras un GoTo
        if estado_captura.como_dict()["en_curso"]:
            estado_captura.cancelar.set()
        bucle.esperar_fin(90)
        # El plan y el mosaico guardan lo que llevan; el reenfoque y los darks a medias se dan por terminados
        esperar(lambda: not plan.en_curso and not mosa.en_curso, 1800)
        esperar(lambda: not pausa_enfoque.activo and not _trabajos_en_curso(), 200)

    def parar_montura(reconectar=False):
        if reconectar:
            montura.reconectar(timeout=60)
        _pad_parar("fin de la noche")

        def _parar(tel):
            # Aparcada o ya quieta no se toca: con AtPark muchos drivers rechazan hasta Tracking = False
            try:
                if bool(tel.AtPark) and not bool(tel.Slewing):
                    return True
            except Exception:
                pass
            try:
                if tel.Slewing:
                    tel.AbortSlew()
            except Exception:
                pass
            tel.Tracking = False
            time.sleep(0.5)
            return not bool(tel.Tracking) and not bool(tel.Slewing)
        return montura.ejecutar(_parar, timeout=30)

    def home():
        """
        El mismo movimiento que «Aparcar la montura», pero la montura no queda aparcada: se desaparca
        al llegar y sigue detenida, para poder continuar con un GoTo (también el de un plan) sin
        hacer nada antes. Si falla, el vigilante vuelve a pararla.
        """
        def _ir(tel):
            r = _aparcar(tel)
            _desaparcar_si_hace_falta(tel)
            try:
                if tel.Tracking:            # algunos drivers reanudan el seguimiento al desaparcar
                    tel.Tracking = False
            except Exception as e:
                log.warning("Fin de la noche: al parar el seguimiento en la posición de inicio: %s", e)
            return r
        if _aparcado["en_curso"]:
            raise RuntimeError(_("Ya se está aparcando la montura"))
        _aparcado.update(en_curso=True, fase=_("Parando el seguimiento..."), resultado=None)
        try:
            return montura.ejecutar(_ir, timeout=APARCAR_TIMEOUT_S)
        finally:
            _aparcado.update(en_curso=False, fase="", resultado=None)

    def guardar(archivo_antes, con_mosaico):
        esperar(lambda: not apilado.obtener_estado_apilado().get("procesando"), 120)
        esperar_guardado(900)
        mosa = mosaico.trabajo_mosaico
        total = int(apilado.obtener_estado_apilado().get("total") or 0)
        if (con_mosaico and mosa.resultado in ("detenido", "error") and not mosa.archivo_galeria
                and any(t.get("estado") == "hecha" for t in mosa.teselas)):
            g = guardar_mosaico_en_galeria()
            que = mosa.nombre
        elif total:
            g = guardar_apilado_en_galeria()
            que = ngettext("{objeto}, {n} foto", "{objeto}, {n} fotos", total, objeto=apilado.nombre_objeto_goto())
        elif GUARDADO["archivo"] and GUARDADO["archivo"] != archivo_antes:
            g, que = dict(GUARDADO), ""          # ya lo guardó el plan o el mosaico
        else:
            return {"ok": False, "texto": _("No había ninguna foto apilada que guardar")}
        if g.get("en_curso"):
            g = esperar_guardado(900)
            if con_mosaico and g.get("ok") and not total and que:
                mosa.anotar_galeria(g.get("archivo"))
        archivo = g.get("archivo") or ""
        ruta = os.path.join("static", "fotos", archivo)
        if not g.get("ok") or g.get("en_curso") or not archivo or not os.path.exists(ruta) or not os.path.getsize(ruta):
            return {"ok": False, "texto": _("La foto no se ha guardado bien: {e}", e=g.get("error") or g.get("mensaje") or "?")}
        return {"ok": True, "texto": (_("Guardado en la galería: {que} ({archivo})", que=que, archivo=archivo) if que else
                                      _("Lo último guardado en la galería: {archivo}", archivo=archivo))}

    def sol():
        alt, az = montura.ejecutar(lambda tel: (float(tel.Altitude), float(tel.Azimuth)), timeout=10, conectar=False)
        return fin_noche.paso_del_sol(alt, az, LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO)

    return SimpleNamespace(
        situacion=situacion, leer_montura=leer_montura, detener_todo=detener_todo, parar_montura=parar_montura,
        home=home, guardar=guardar, sol=sol, es_de_dia=lambda: es_de_dia(), altura_general=lambda: float(ALTURA_MINIMA),
        montura_conectada=montura.esta_conectado,
        seguir_plan=lambda motivo: plan_sesion.trabajo_plan.seguir_con_otro(motivo), decir=voz.decir)


vigilante_fin_noche = fin_noche.Vigilante(_deps_fin_noche())


@app.route('/fin-noche', methods=['GET', 'POST'])
def fin_noche_ajustes():
    """GET: ajustes y resumen de la última noche. POST: cambiar activado, altura_minima o montura."""
    if request.method == 'POST':
        d = request.get_json(silent=True) or {}
        valores = {}
        if "activado" in d:
            valores["activado"] = "true" if d["activado"] else "false"
        if "altura_minima" in d:
            try:
                valores["altura_minima"] = f"{max(0.0, min(80.0, float(d['altura_minima']))):g}"
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": _("La altura tiene que ser un número")}), 400
        if d.get("montura") in ("detener", "home"):
            valores["montura"] = d["montura"]
        if valores:
            _guardar_en_config("FinNoche", valores)
    return jsonify(dict(vigilante_fin_noche.estado(), ok=True))


@app.route('/fin-noche/visto', methods=['POST'])
def fin_noche_visto():
    vigilante_fin_noche.visto()
    return jsonify({"ok": True})


@app.route('/montura/aparcar', methods=['POST'])
def montura_aparcar():
    if _aparcado["en_curso"]:
        return jsonify({"ok": False, "mensaje": _("Ya se está aparcando la montura")}), 409
    for nombre, trabajo in ((N_("centrado"), centrado.trabajo_centrado), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "mensaje": _("Hay un trabajo de {nombre} en marcha; páralo antes de aparcar",
                                                      nombre=_(nombre))}), 409
    if _plan_en_marcha():
        return jsonify({"ok": False, "mensaje": _("El plan de la noche está en marcha; páralo antes de aparcar")}), 409
    if not montura.esta_conectado():
        return jsonify({"ok": False, "mensaje": _("La montura no está conectada")}), 409
    _aparcado.update(en_curso=True, fase=_("Parando el seguimiento..."), resultado=None)
    threading.Thread(target=_trabajo_aparcar, name="aparcar", daemon=True).start()
    return jsonify({"ok": True})


@app.route('/montura/aparcar/estado')
def montura_aparcar_estado():
    """
    Estado del aparcado y, si se puede leer por UDP, si la montura está ahora en el cero
    de los motores (en_cero: True/False; None si no se sabe). Lo usa Cerrar o apagar para
    avisar antes de apagar el equipo con la montura fuera del cero.
    """
    en_cero = desfase = None
    # El modo leído al conectar: preguntar al driver aquí esperaría detrás del Park en curso
    ecuatorial = montura.esta_conectado() and _montura_info["modo"] in ("ecuatorial", "ecuatorial_alemana")
    if montura.esta_conectado() and not _aparcado["en_curso"]:
        if ecuatorial:
            # Ecuatorial: aparcada = AtPark del driver (el cero de los motores no cuenta)
            try:
                en_cero = bool(montura.ejecutar(lambda tel: tel.AtPark, timeout=3, conectar=False))
            except Exception:
                en_cero = None
        else:
            try:
                d = _lector_codificadores().desfase()
                desfase = [round(d[0], 3), round(d[1], 3)]
                en_cero = max(abs(d[0]), abs(d[1])) <= aparcado.TOLERANCIA_GRADOS * 2
            except Exception:
                _soltar_lector()
    return jsonify({"en_curso": _aparcado["en_curso"], "fase": _aparcado["fase"],
                    "resultado": _aparcado["resultado"], "conectada": montura.esta_conectado(),
                    "en_cero": en_cero, "desfase": desfase, "ecuatorial": ecuatorial})


@app.route('/montura/reanudar', methods=['POST'])
def montura_reanudar():
    """Seguir observando sin apagar después de aparcar: desaparca (si hizo Park) y vuelve a poner el seguimiento."""
    def _reanudar(tel):
        _desaparcar_si_hace_falta(tel)
        tel.Tracking = True
    try:
        montura.ejecutar(_reanudar, timeout=30)
    except ErrorHardware as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 503
    _aparcado["resultado"] = None
    voz.decir(_("Seguimiento en marcha"))
    return jsonify({"ok": True})


RUTA_INFO_GOTO = "static/info_objeto_goto.txt"


def eliminar_info_goto():
    with open(RUTA_INFO_GOTO, "w", encoding="utf-8") as f:
        f.write("ℹ️ No hay datos del objeto GOTO disponibles en esta sesión.\n")
    print("📄 info_objeto_goto.txt reiniciado.")


def guardar_info_goto(nombre, info=None, ra=None, dec=None, fuente=""):
    """
    Escribe static/info_objeto_goto.txt, de donde el apilado saca el nombre del
    objeto para el rótulo de la firma y el nombre del archivo en la galería.
    Se llama en TODOS los GoTo (página GoTo, planetario, Esta noche, recorrido),
    tengan o no ficha de Stellarium; `info` es la ficha (Stellarium o cuerpos
    menores) y puede faltar.
    """
    info = info or {}
    with open(RUTA_INFO_GOTO, "w", encoding="utf-8") as f:
        f.write(f"Nombre: {nombre}\n")
        if info.get("type"):
            f.write(f"Tipo: {info['type']}\n")
        constelacion = info.get("constellation") or info.get("iauConstellation")
        if constelacion:
            f.write(f"Constelación: {constelacion}\n")
        mag = info.get("vmag") or info.get("mag") or info.get("vmage")
        if mag is not None:
            f.write(f"Magnitud: {mag:.2f}\n")
        if ra is not None and dec is not None:
            ra_str, dec_str = formatear_ra_dec(float(ra), float(dec))
            f.write(f"RA: {ra_str}\nDEC: {dec_str}\n")
        if info.get("alt") is not None:
            f.write(f"Altitud: {info['alt']:.2f}°\n")
        if info.get("az") is not None:
            f.write(f"Azimut: {info['az']:.2f}°\n")
        if info.get("distance") is not None:
            f.write(f"Distancia: {info['distance']:.2f} AU\n")
        if info.get("phase") is not None:
            f.write(f"Fase: {info['phase'] * 100:.1f}%\n")
        if info.get("illumination") is not None:
            f.write(f"Iluminación: {info['illumination'] * 100:.1f}%\n")
        if fuente:
            f.write(f"Fuente: {fuente}\n")
        f.write(f"\n📅 Fecha y hora UTC: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n")
    # El apilado en tiempo real carga el preset de procesado de la familia del
    # objeto (Galaxias, Nebulosas, Cúmulos...) si existe uno con ese nombre
    tipo = ""
    try:
        import procesado
        tipo = apilado.tipo_objeto_goto(nombre)
        cargado = procesado.aplicar_preset_por_tipo(tipo)
        if cargado:
            print(f"🎨 Preset «{cargado}» cargado para {nombre} ({tipo})")
    except Exception as e:
        print(f"⚠️ No se pudo cargar el preset del tipo de objeto: {e}")
    try:
        _modo_camara_por_objeto(tipo)
    except Exception as e:
        log.warning("No se pudo ajustar el modo de Cámara al objeto del GoTo: %s", e)


def _modo_camara_por_objeto(tipo):
    """
    Cámara se pone sola en «Sol, Luna y paisaje» (preferencia modo_dia) al hacer GoTo a la Luna o al
    Sol, con ese objetivo: grabar la Luna de noche pedía activar a mano un modo que se llamaba «Modo
    día» (26-nov). Con un GoTo a otra cosa, si el modo estaba puesto para el Sol o la Luna se quita y
    la montura vuelve a seguimiento sidéreo (el vivo la deja en lunar o solar), como al apagarlo a mano.
    El Sol sigue pidiendo en Cámara la confirmación del filtro solar antes de exponer.
    """
    pref = _leer_preferencias()
    if tipo in ("Luna", "Sol"):
        objetivo = "luna" if tipo == "Luna" else "sol"
        if pref.get("modo_dia") != "on" or pref.get("foto_dia_objetivo") != objetivo:
            _guardar_en_config("Interfaz", {"modo_dia": "on", "foto_dia_objetivo": objetivo})
            log.info("Cámara en «Sol, Luna y paisaje» con %s por el GoTo", objetivo)
    elif pref.get("modo_dia") == "on" and pref.get("foto_dia_objetivo") in ("sol", "luna"):
        _guardar_en_config("Interfaz", {"modo_dia": "off"})
        log.info("Cámara sale de «Sol, Luna y paisaje» por el GoTo a otro objeto")
        if montura.esta_conectado():
            threading.Thread(target=_sidereo_tras_goto, daemon=True, name="sidereo-tras-goto").start()


def _sidereo_tras_goto(espera_max=180.0):
    """Seguimiento sidéreo cuando la montura termina el GoTo (no se cambia la velocidad en pleno movimiento)."""
    limite = time.time() + espera_max
    while time.time() < limite:
        try:
            if not montura.ejecutar(lambda tel: bool(tel.Slewing), timeout=10):
                break
        except Exception:
            break
        time.sleep(2)
    foto_dia.poner_seguimiento(montura, "sidereo")


def cambiar_nombre_objeto_goto(nombre):
    """Sustituye solo la línea «Nombre:» del fichero (edición manual desde el apilado)."""
    lineas = []
    if os.path.isfile(RUTA_INFO_GOTO):
        with open(RUTA_INFO_GOTO, "r", encoding="utf-8", errors="replace") as f:
            lineas = [l for l in f if not l.lower().startswith("nombre:")]
    if not lineas or lineas[0].startswith("ℹ️"):
        lineas = ["\n", f"📅 Fecha y hora UTC: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"]
    with open(RUTA_INFO_GOTO, "w", encoding="utf-8") as f:
        f.write(f"Nombre: {nombre}\n")
        f.writelines(lineas)

def desconectar_telescopio():
    if montura.esta_conectado():
        montura.desconectar()
        print("🔌 Telescopio desconectado.")

def desconectar_camara():
    if camara.esta_conectado():
        camara.desconectar()
        print("🔌 Cámara desconectada.")


def ejecutar_astap(ruta_fits_mono, timeout=90):
    """
    Lanza ASTAP sobre un FITS monocromo. Borra los .ini/.wcs anteriores para
    no leer una solución vieja si ASTAP falla, y no bloquea más de `timeout` s.
    Devuelve True si ASTAP terminó (haya resuelto o no), False si se colgó.
    """
    base = os.path.splitext(ruta_fits_mono)[0]
    for antiguo in (base + ".ini", base + ".wcs"):
        try:
            if os.path.exists(antiguo):
                os.remove(antiguo)
        except Exception:
            pass
    comando_astap = f'"{config_inicial.ruta_astap()}" -f "{ruta_fits_mono}" -solve -r 50'
    try:
        subprocess.run(comando_astap, shell=True, capture_output=True, text=True, timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        print(f"⏱️ ASTAP no terminó en {timeout} s; se cancela la resolución.")
        return False



# SynScan Pro no hace GoTo por encima de su "Upper Go To Limit" (Settings > Altitude Limit),
# 75° de serie en Alt-Az: el driver ASCOM solo dice "Invalid response". Así falló M57 a 79°
# el 8-oct-2026 (M31 a 34° un minuto después, bien). El límite se puede cambiar en SynScan Pro.
ALTURA_GOTO_DUDOSA = 75.0


def separacion_grados(ra1_h, dec1, ra2_h, dec2):
    """Distancia en el cielo entre dos posiciones (RA en horas, Dec en grados)."""
    a1, d1, a2, d2 = (math.radians(ra1_h * 15.0), math.radians(dec1),
                      math.radians(ra2_h * 15.0), math.radians(dec2))
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(a1 - a2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def comprobar_que_llego(tel, ra_m, dec_m, tolerancia=1.0):
    """
    Tras un GoTo sin error: si la montura sigue lejos del destino es que no ha hecho
    caso de la orden (la app decía "apuntando" y el centrado fallaba sin explicación).
    """
    lejos = separacion_grados(tel.RightAscension, tel.Declination, ra_m, dec_m)
    if lejos > tolerancia:
        raise ErrorHardware(_("la montura no se ha movido: sigue a {g}° del objetivo", g=round(lejos)))


def motivo_goto_fallido(e, altitud):
    """Mensaje del GoTo rechazado, con la pista del cenit si el objeto está muy alto."""
    texto = str(e)
    if altitud is not None and altitud >= ALTURA_GOTO_DUDOSA:
        texto = _("{e}. El objeto está a {alt}° de altura: si pasa del límite de SynScan Pro "
                  "(Settings > Altitude Limit > Upper Go To Limit, 75° de serie) no hace el GoTo; "
                  "espera a que baje o sube ese límite si el tubo no choca con la base", e=texto, alt=round(altitud))
    return texto


def calcular_altitud( ra=None, dec=None):

    observatorio = EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg, height=ALTITUD_OBSERVATORIO * u.m)
    tiempo_actual = Time.now()

    coordenadas_equatoriales = SkyCoord(ra=ra * u.hourangle, dec=dec * u.deg, frame='icrs')
    coordenadas_altaz = coordenadas_equatoriales.transform_to(AltAz(obstime=tiempo_actual, location=observatorio))

    return coordenadas_altaz.alt.deg


# GoTo cerca del Sol: sin filtro solar el Sol quema el sensor de la cámara en segundos.
# SynScan Pro solo protege su propia pantalla (probado el 22-sep-2026 con la AZ GoTo real:
# por ASCOM aceptó el GoTo al Sol con "Observe Sun" desactivado), así que la barrera es esta.
SEPARACION_SOLAR_MINIMA = 10.0   # grados: a menos de esto del Sol se pide confirmar el filtro
ALTURA_SOL_DE_DIA = -6.0         # grados: con el Sol por encima no hay estrellas para el plate solving

def posicion_del_sol():
    """(SkyCoord del Sol ahora, altura en grados) desde el observatorio; (None, None) si falla."""
    try:
        ubicacion = EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg,
                                  height=ALTITUD_OBSERVATORIO * u.m)
        ahora = Time.now()
        sol = get_body("sun", ahora, ubicacion)
        return sol, float(sol.transform_to(AltAz(obstime=ahora, location=ubicacion)).alt.deg)
    except Exception as e:
        print(f"⚠️ No se pudo calcular la posición del Sol: {e}")
        return None, None

def es_de_dia():
    """True con el Sol por encima de ALTURA_SOL_DE_DIA: el centrado por plate solving no tiene
    estrellas que resolver (y al Sol o la Luna con filtro, menos aún)."""
    __, altura_sol = posicion_del_sol()
    return altura_sol is not None and altura_sol > ALTURA_SOL_DE_DIA

def aviso_solar(nombre_objeto, ra, dec):
    """Si el GoTo va al Sol, o a un objeto a menos de SEPARACION_SOLAR_MINIMA del Sol con el
    Sol sobre el horizonte, devuelve los datos del aviso que la interfaz debe confirmar antes
    de mover la montura; None si no hay peligro."""
    es_sol = nombre_objeto in ("sol", "sun")
    sol, altura_sol = posicion_del_sol()
    if sol is not None:
        separacion = float(sol.separation(SkyCoord(ra=ra * u.hourangle, dec=dec * u.deg)).deg)
    else:
        if not es_sol:
            return None
        separacion = 0.0
    if not es_sol and (altura_sol is None or altura_sol < 0 or separacion > SEPARACION_SOLAR_MINIMA):
        return None
    return {"es_sol": es_sol, "separacion_deg": round(separacion, 1),
            "altura_sol_deg": None if altura_sol is None else round(altura_sol, 1)}


# Confirmación del filtro solar. Quien la da es siempre una persona (el aviso a pantalla completa del
# GoTo, la pregunta de Cámara o el primer paso de la guía); el PC la recuerda unas horas para no preguntar
# en cada foto, y sin ella no hace fotos del Sol: antes solo lo comprobaba el navegador.
FILTRO_SOLAR_VALE_S = 4 * 3600
_filtro_solar = {"hora": 0.0}


def filtro_solar_confirmado():
    return time.time() - _filtro_solar["hora"] < FILTRO_SOLAR_VALE_S


def confirmar_filtro_solar(confirmado=True):
    if confirmado and not filtro_solar_confirmado():
        log.info("Filtro solar confirmado por el usuario (vale %d h)", FILTRO_SOLAR_VALE_S // 3600)
    _filtro_solar["hora"] = time.time() if confirmado else 0.0


def _falta_filtro_solar(datos, objetivo):
    """
    Para las rutas que fotografían en modo día: None si se puede seguir, o la respuesta 409 que pide
    confirmar el filtro solar. Con "filtro_solar": true en la petición, la confirmación viene con ella.
    """
    if objetivo != "sol":
        return None
    if datos.get("filtro_solar"):
        confirmar_filtro_solar()
    if filtro_solar_confirmado():
        return None
    return jsonify({"ok": False, "error": _("Confirma antes que el filtro solar está puesto."),
                    "confirmar_filtro_solar": {"es_sol": True, "objeto": _("Sol"), "texto": _("Vas a fotografiar el Sol.")}}), 409


@app.route('/filtro-solar', methods=['GET', 'POST'])
def filtro_solar_ruta():
    """GET: {confirmado, hora}. POST {"confirmado": true|false}: lo que ha contestado el usuario al aviso."""
    if request.method == 'POST':
        datos = request.get_json(silent=True) or {}
        confirmar_filtro_solar(bool(datos.get("confirmado", True)))
    return jsonify({"confirmado": filtro_solar_confirmado(),
                    "hora": datetime.fromtimestamp(_filtro_solar["hora"]).strftime("%H:%M") if filtro_solar_confirmado() else None})


def generar_fits_monocromo_para_platesolve(ruta_rgb, ruta_monocromo):
    from astropy.io import fits
    with fits.open(ruta_rgb) as hdul:
        original = hdul[0]
        data = original.data.astype(np.float32)

        if data.ndim == 3 and data.shape[0] == 3:
            gris = np.mean(data, axis=0)
        else:
            gris = data

        gris = np.clip(gris, 0, 65535).astype(np.uint16)

        # Copiar cabecera
        header = original.header.copy()

        fits.PrimaryHDU(gris, header=header).writeto(ruta_monocromo, overwrite=True)


def _sexagesimal(valor, decimales=1):
    """(entero, minutos, segundos) de un valor positivo, con los segundos redondeados a
    `decimales` y el acarreo hecho: nunca sale «59 60.0» ni «60 00.0»."""
    total = int(round(valor * 3600 * 10 ** decimales))          # décimas de segundo
    seg = total % (60 * 10 ** decimales) / 10 ** decimales
    minutos_totales = total // (60 * 10 ** decimales)
    return minutos_totales // 60, minutos_totales % 60, seg


def formatear_ra_dec(ra_horas, dec_grados):
    """RA en horas → 'HH MM SS.S'; Dec en grados → '±DD MM SS.S'. El redondeo de los
    segundos se acarrea a los minutos y a las horas o grados (antes, 59,97″ salía como
    «60.0» y 23h 59m 59,97s como «23 59 60.0»)."""
    horas, minutos_ra, segundos_ra = _sexagesimal(float(ra_horas) % 24)
    horas %= 24
    signo = '+' if dec_grados >= 0 else '-'
    grados, minutos_dec, segundos_dec = _sexagesimal(abs(float(dec_grados)))
    ra_str = f"{horas:02d} {minutos_ra:02d} {segundos_ra:04.1f}"
    dec_str = f"{signo}{grados:02d} {minutos_dec:02d} {segundos_dec:04.1f}"
    return ra_str, dec_str

def aplicar_flat_maestro(imagen_fits, ruta_flat):
    """
    Aplica un flat maestro a una imagen FITS RGB (formato (3, H, W)).
    Devuelve la imagen corregida y un booleano que indica si se aplicó.
    """
    if not ruta_flat or not os.path.exists(ruta_flat):
        print("ℹ️ No se encontró flat maestro.")
        return imagen_fits, False

    try:
        with fits.open(ruta_flat) as hdul_flat:
            flat_data = hdul_flat[0].data.astype(np.float32)

        if flat_data.shape != imagen_fits.shape:
            print("⚠️ Tamaño del flat no coincide con la imagen. Saltando corrección.")
            return imagen_fits, False

        # El flat de flats.py ya viene normalizado por canal Bayer a media 1 (así no
        # altera el balance de color). Un flat antiguo en ADU se normaliza aquí por
        # su media global. Se limita por abajo para no amplificar el ruido de las
        # esquinas muy viñeteadas.
        media_flat = float(np.mean(flat_data))
        if media_flat > 10:
            flat_data = flat_data / media_flat
        flat_data = np.clip(flat_data, 0.2, 5.0)
        imagen_corr = imagen_fits.astype(np.float32) / flat_data
        imagen_corr = np.clip(imagen_corr, 0, 65535).astype(np.uint16)

        print(f"📸 Flat maestro aplicado correctamente: {ruta_flat}")
        return imagen_corr, True

    except Exception as e:
        print(f"❌ Error al aplicar flat: {e}")
        return imagen_fits, False


import csv

import requests


_estado_stellarium_previo = {"ok": None}


def usar_stellarium():
    """
    [General] lanzar_stellarium_al_arrancar. Desde sep-2026 el GoTo resuelve los
    nombres con el catálogo local (catalogo_offline.py, los mismos datos que el
    planetario), así que Stellarium ya no hace falta y por defecto no se lanza:
    en un mini PC sin ventilador su renderizado continuo era el mayor consumo de
    la noche. Si está abierto (a mano o por esta opción) se sigue usando como
    fuente adicional de coordenadas.
    """
    return config["General"].get("lanzar_stellarium_al_arrancar", "false").strip().lower() == "true"


def estado_stellarium():
    try:
        url = "http://localhost:8090/api/objects/info?name=Polaris&format=json"
        r = requests.get(url, timeout=2)
        # Sin print: la pantalla GoTo pregunta cada 10 s y llenaba el log.
        # Solo se anota cuando cambia el estado.
        ok = r.status_code == 200 and "found" in r.json()
    except Exception:
        ok = False
    if ok != _estado_stellarium_previo.get("ok"):
        log.info("Stellarium %s", "responde" if ok else "no responde")
        _estado_stellarium_previo["ok"] = ok
    # No se lanza desde aquí: la pantalla GoTo pregunta cada 10 s y relanzarlo en
    # cada consulta lo mantenía siempre abierto. Solo arranca al iniciar la app o al
    # conectar el equipo, y solo si [General] lanzar_stellarium_al_arrancar = true.
    return ok

def lanzar_stellarium_si_no_esta_activo():
    try:
        # Verificar si ya está en ejecución
        tareas = subprocess.check_output('tasklist', shell=True, encoding='cp1252')  # ← Aquí está el cambio
        if "stellarium.exe" in tareas.lower():
            return          # ya está (o está arrancando): sin mensaje, se llama cada 10 s desde GoTo

        ruta_stellarium = config["General"].get("RUTA_STELLARIUM", "")
        if not os.path.exists(ruta_stellarium):
            print(f"❌ Stellarium no encontrado en: {ruta_stellarium}")
            return

        # Lanzar Stellarium en segundo plano
        #subprocess.Popen([ruta_stellarium], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.startfile(ruta_stellarium)
        print("🚀 Stellarium lanzado automáticamente.")

    except Exception as e:
        print(f"❌ Error al lanzar Stellarium: {e}")

import requests

def obtener_coords_desde_stellarium(nombre_objeto):
    try:
        url = f"http://localhost:8090/api/objects/info?name={nombre_objeto}&format=json"
        r = requests.get(url, timeout=3)
        data = r.json()
        if not data.get("found"):
            print(f"🔍 Stellarium no encontró '{nombre_objeto}'")
            return None

        info = {
            "ra": (data.get("raJ2000", 0) % 360) / 15,  #"ra": data.get("raJ2000", 0) / 15,
            "dec": data.get("decJ2000", 0),
            "alt": data.get("altitude"),
            "az": data.get("azimuth"),
            "mag": data.get("magnitude"),
            "vmag": data.get("vmag"),             # Añadir esto 👈
            "vmage": data.get("vmage"),           # Añadir esto 👈
            "type": data.get("type"),
            "name": data.get("name") or (data.get("designations") or "").split("-")[0].strip(),  #designation para M 106
            "constellation": data.get("constellation"),
            "iauConstellation": data.get("iauConstellation"),  # Por si acaso
            "distance": data.get("distance"),
            "phase": data.get("phase"),
            "illumination": data.get("illumination"),
        }

        print(f"✅ Stellarium info: {info}")
        return info
    except Exception as e:
        print(f"❌ Error al consultar Stellarium: {e}")
        return None

def obtener_coords_cometa(nombre_cometa):
    try:
        ahora = Time.now()
        nombre_cometa = nombre_cometa.upper().strip()
        obj = Horizons(id=nombre_cometa, location='500', epochs=ahora.jd, id_type='smallbody')
        eph = obj.ephemerides()
        ra = eph['RA'][0] / 15  # Convertir a horas
        dec = eph['DEC'][0]
        return ra, dec
    except Exception as e:
        print(f"Error al obtener coordenadas de JPL Horizons: {e}")
        return None, None

@app.route('/control')
def control_telescopio():
    return render_template('control.html', mostrar_volver=True)

@app.route('/estado-conexion')
def estado_conexion():
    """Estado de conexión de montura y cámara (menú principal)."""
    return jsonify({
        "conectado": montura.esta_conectado(),
        "conectando": _conexion_auto["en_curso"],
        "montura": montura.esta_conectado(),
        "camara": camara.esta_conectado(),
        "sistema": coordenadas.sistema() if montura.esta_conectado() else None,
        "modo_montura": _montura_info["modo"] if montura.esta_conectado() else None,
        "error_montura": montura.ultimo_error,
        "error_camara": camara.ultimo_error,
        # Hora del PC: el móvil la compara con la suya y avisa si difieren (sin Internet el reloj del PC puede irse)
        "hora_utc_ms": int(time.time() * 1000),
        "hora_local": datetime.now().strftime("%H:%M:%S"),
        # Espacio libre en el disco de las fotos: la cabecera avisa si baja del umbral
        "disco": espacio_disco.vigilante.estado(),
        # Si la voz del PC no suena (sin salida de audio), la cabecera lo enseña en el botón de la voz
        "voz": voz.locutor.resumen(),
        # Dark de las últimas fotos lejos de la temperatura del sensor: chip en la cabecera
        "dark_temperatura": darks.aviso_temperatura.estado(),
        # Con el apilado en marcha el chip lleva a Apilado, a «Pausar y hacer darks»
        "apilado_activo": bucle.activo,
        # Ubicación guardada: el móvil la compara con su GPS y, si está lejos, ofrece cambiarla con un chip
        "observatorio": {"latitud": LATITUD_OBSERVATORIO, "longitud": LONGITUD_OBSERVATORIO,
                         "altitud": ALTITUD_OBSERVATORIO},
        # Si el móvil puede mandar ya su hora y su posición sin que nadie lo pida, y si no, por qué
        "sincronizar_movil": _estado_sincronizar_movil(),
    })


# ───────────────────────── Espacio en disco ─────────────────────────
# El vigilante (espacio_disco.py) avisa por voz y en el log; el móvil lo ve en la cabecera
# y en Configuración. Umbral en config.ini: [Disco] umbral_aviso_pct.
if "Disco" in config:
    espacio_disco.vigilante.configurar(config["Disco"].get("umbral_aviso_pct", espacio_disco.UMBRAL_POR_DEFECTO))
# Nivel de humor de la voz (humor.py): [Humor] nivel; frases en frases_humor.csv
humor.humorista.cargar_nivel(config)


def _sin_espacio_en_disco():
    """Motivo para no empezar ni reanudar capturas (menos de 1 GB libre), o None."""
    e = espacio_disco.vigilante.estado()
    if e.get("sin_espacio"):
        return _("El disco está casi lleno ({libre} GB libres, hace falta al menos {minimo} GB). "
                 "Libera espacio en el PC para seguir capturando.", libre=fmt_num(e['libre_gb']), minimo=round(e['minimo_gb']))
    return None


def _pausar_por_disco_lleno(e):
    """
    La llama el vigilante cada 30 s mientras queden menos de 1 GB libres: pausa el plan de la
    noche y el apilado (la exposición en curso termina y se guarda). Si alguien reanuda sin
    liberar espacio, las rutas de reanudar lo impiden; y si se colara, aquí se vuelve a pausar.
    Una pausa puesta por el usuario se respeta tal cual.
    """
    motivo = _("Disco casi lleno: quedan {libre} GB. Libera espacio y reanuda.", libre=fmt_num(e['libre_gb']))
    pausado = False
    plan = plan_sesion.trabajo_plan
    if plan.en_curso and not plan.pausado:
        plan.pausar()
        pausado = True
    if bucle.activo and (pausado or not bucle.pausado):
        pausar_apilado()
        bucle.pausar(motivo)
        pausado = True
    if pausado:
        log.warning("Apilado pausado por falta de espacio en %s: %.2f GB libres", e["unidad"], e["libre_gb"])
        voz.decir(_("Apilado pausado: queda menos de un giga libre en el disco."))


@app.route('/disco', methods=['GET', 'POST'])
def espacio_en_disco():
    if request.method == 'POST':
        datos = request.get_json(silent=True) or {}
        try:
            umbral = int(round(float(datos["umbral_pct"])))
        except (KeyError, TypeError, ValueError):
            return jsonify({"ok": False, "error": _("Indica el porcentaje")}), 400
        if not 1 <= umbral <= 90:
            return jsonify({"ok": False, "error": _("El aviso debe estar entre 1 y 90 %")}), 400
        espacio_disco.vigilante.configurar(umbral)
        _guardar_en_config("Disco", {"umbral_aviso_pct": umbral})
        log.info("Aviso de disco: por debajo del %d %% libre", umbral)
        e = espacio_disco.vigilante.comprobar()
    else:
        e = espacio_disco.vigilante.estado()
    if request.args.get("carpetas") or request.method == 'POST':
        e["carpetas"] = espacio_disco.vigilante.carpetas()
    return jsonify(e)


# ───────────────────────── Nivel de humor (humor.py) ─────────────────────────
# Botón «Humor» de la barra (templates/_modal_humor.html, static/js/humor.js). Las
# confirmaciones y la prueba suenan aunque los avisos por voz estén apagados, como /voz/probar.

def _con_voz_forzada(funcion):
    activada = voz.locutor.config["activada"]
    voz.locutor.config["activada"] = True
    try:
        return funcion()
    finally:
        voz.locutor.config["activada"] = activada


@app.route('/humor', methods=['GET', 'POST'])
def nivel_humor():
    """GET: estado. POST {"activado": bool} habilita o esconde el humor (casilla discreta en
    Avisos por voz de Configuración); POST {"nivel": 0-100} cambia el nivel y el PC lo confirma por voz."""
    if request.method == 'POST':
        datos = request.get_json(silent=True) or {}
        if "activado" in datos:
            activado = humor.humorista.fijar_activado(bool(datos["activado"]))
            _guardar_en_config("Humor", {"activado": "true" if activado else "false"})
            return jsonify({"ok": True, **humor.humorista.estado()})
        try:
            nivel = int(round(float(datos["nivel"])))
        except (KeyError, TypeError, ValueError):
            return jsonify({"ok": False, "error": _("Indica el nivel de humor")}), 400
        if not 0 <= nivel <= 100:
            return jsonify({"ok": False, "error": _("El nivel de humor va de 0 a 100 %")}), 400
        frase = _con_voz_forzada(lambda: humor.humorista.fijar_nivel(nivel))
        _guardar_en_config("Humor", {"nivel": nivel})
        log.info("Nivel de humor cambiado al %d %% (%s)", nivel, datos.get("origen") or "web")
        return jsonify({"ok": True, "frase": frase, **humor.humorista.estado()})
    return jsonify({"ok": True, **humor.humorista.estado()})


@app.route('/humor/probar', methods=['POST'])
def probar_humor():
    frase = _con_voz_forzada(humor.humorista.probar)
    return jsonify({"ok": True, "frase": frase})


# ───────────────────────── Ubicación del observatorio ─────────────────────────
# Latitud, longitud y altitud viven en config.ini ([Observatorio]) y en las constantes
# de este módulo. Se pueden cambiar desde Configuración, a mano o con el GPS del móvil; con
# [Observatorio] sincronizar_auto (activado de serie) el móvil las manda solo (/sincronizar-movil).
_sinc_movil = {"ubicacion_a_mano": False,     # escrita a mano desde que arrancó la app
               "hora_cambiada": False,        # el reloj ya se ha corregido solo una vez
               "error_hora": "",              # Windows no deja cambiar la hora: no se insiste
               # De qué móvil es la ubicación guardada: {"equipo", "precision", "t" (monotonic)}, o None
               "gps": None}
GPS_DE_OTRO_S = 12 * 3600               # pasado esto, la ubicación que mandó otro móvil ya es de otra sesión
# La montura se ha sincronizado con el cielo desde que arrancó la app (foto, disco o «Apunta aquí»)
_montura_sincronizada = {"si": False}
HORA_VIGENCIA_MIN_MS = 1735689600000    # 1-ene-2025: un móvil con una fecha anterior no está en hora
DESFASE_HORA_AUTO_S = 60                # el mismo límite que el aviso del reloj de la cabecera


def _guardar_observatorio(datos, hablar=True, stellarium=True):
    """
    Valida y guarda latitud, longitud, altitud (y autor/firma si vienen). Lo usan
    Configuración y el asistente de configuración inicial (que no espera a Stellarium
    si no se usa: sin él la petición tarda unos 4 s en fallar).
    Devuelve (None, stellarium) si va bien o (mensaje de error, None).
    """
    global LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO
    try:
        lat = float(datos["latitud"])
        lon = float(datos["longitud"])
        alt = float(datos.get("altitud", ALTITUD_OBSERVATORIO))
    except (KeyError, TypeError, ValueError):
        return _("Latitud y longitud deben ser números"), None
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180) or not (-500 <= alt <= 9000):
        return _("Valores fuera de rango"), None
    origen = str(datos.get("origen", "manual"))
    if (round(lat, 4), round(lon, 4)) != (round(LATITUD_OBSERVATORIO, 4), round(LONGITUD_OBSERVATORIO, 4)):
        # Escrita a mano (p. ej. para planear otro sitio): el GPS no la cambia solo hasta que se
        # reinicie la app o se vuelva a usar la del móvil
        _sinc_movil["ubicacion_a_mano"] = not origen.startswith("gps")
    elif origen.startswith("gps"):
        _sinc_movil["ubicacion_a_mano"] = False
    if origen == "gps":
        # Pedida con el botón o el chip: manda sobre lo que otro móvil envíe solo (precisión inmejorable)
        _sinc_movil["gps"] = {"equipo": str(datos.get("equipo") or ""), "precision": 0.0, "t": time.monotonic()}
    LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO = round(lat, 6), round(lon, 6), int(round(alt))
    valores = {"latitud_observatorio": LATITUD_OBSERVATORIO,
               "longitud_observatorio": LONGITUD_OBSERVATORIO,
               "altitud_observatorio": ALTITUD_OBSERVATORIO}
    if "autor" in datos:   # autor de las fotos, para la firma
        valores["autor"] = str(datos["autor"]).strip()[:60]
    _guardar_en_config("Observatorio", valores)
    if "firma" in datos:
        _guardar_en_config("Apilado", {"firma": "true" if datos["firma"] else "false"})
    log.info("Ubicación del observatorio cambiada: %.5f, %.5f, %d m (%s)", lat, lon, ALTITUD_OBSERVATORIO, origen)
    if hablar:
        voz.decir(_("Ubicación del observatorio actualizada"))
    if not stellarium:
        return None, None
    return None, _stellarium_poner_ubicacion(LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO)


@app.route('/observatorio', methods=['GET', 'POST'])
def observatorio():
    if request.method == 'POST':
        error, stellarium = _guardar_observatorio(request.get_json(silent=True) or {})
        if error:
            return jsonify({"ok": False, "error": error}), 400
    else:
        stellarium = None
    obs = firma.datos_observatorio()
    return jsonify({"ok": True, "latitud": LATITUD_OBSERVATORIO, "longitud": LONGITUD_OBSERVATORIO,
                    "altitud": ALTITUD_OBSERVATORIO, "autor": obs["autor"], "firma": obs["activa"],
                    "sincronizar_auto": _sincronizar_auto(),
                    "hora_utc_ms": int(time.time() * 1000),
                    "hora_local": datetime.now().strftime("%H:%M:%S"),
                    "zona_horaria": time.strftime("%Z"), "stellarium": stellarium})


@app.route('/observatorio/diagnostico', methods=['POST'])
def observatorio_diagnostico():
    """
    La ubicación se pide en el navegador del móvil y el PC solo se enteraba si llegaba a
    guardarse: cuando fallaba (27-sep-2026, la petición se quedó colgada) el log no decía
    nada. La página de Configuración anota aquí cada paso: permiso, error o posición.
    """
    datos = request.get_json(silent=True) or {}
    evento = " ".join(str(datos.get("evento", "")).split())[:200]
    segura = "https o dirección segura" if datos.get("segura") else "http NO seguro"
    donde = "app instalada" if datos.get("app") else "pestaña de Chrome"
    log.info("Ubicación desde el móvil %s (%s, %s, %s): %s", request.remote_addr,
             str(datos.get("origen", ""))[:60], segura, donde, evento)
    return jsonify({"ok": True})


def _stellarium_poner_ubicacion(lat, lon, alt):
    """Misma ubicación en Stellarium (si está abierto), para que sus alturas y acimuts coincidan."""
    try:
        r = requests.post("http://localhost:8090/api/location/setlocationfields",
                          data={"latitude": lat, "longitude": lon, "altitude": int(alt), "name": "ScopePower", "planet": "Earth"},
                          timeout=3)
        ok = r.status_code == 200
        log.info("Ubicación enviada a Stellarium: %s", "ok" if ok else f"respuesta {r.status_code}")
        return ok
    except Exception as e:
        log.info("Stellarium no disponible para actualizar la ubicación: %s", e)
        return False


def _sincronizar_auto():
    cfg = config_ini.leer()
    return cfg.get("Observatorio", "sincronizar_auto", fallback="true").strip().lower() == "true"


def _espera_ubicacion_auto():
    """
    Motivo para no cambiar ahora la ubicación sin que lo pida nadie, o "". Con el apilado en marcha sí
    se cambia: las fotos se alinean por las estrellas, el GoTo va en AR/Dec (la montura tiene su propia
    ubicación) y así la firma sale bien aunque el GPS tarde. No se cambia a mitad de un trabajo que
    compara posiciones respecto al horizonte.
    """
    if _sinc_movil["ubicacion_a_mano"]:
        return _("la ubicación se ha escrito a mano")
    trabajo = _trabajos_en_curso()
    if trabajo:
        return _("hay un trabajo de {nombre} en marcha", nombre=trabajo)
    if mosaico.trabajo_mosaico.en_curso:
        return _("hay un mosaico en marcha")
    if disco.guiado.activo:
        return _("se está guiando por el disco")
    return ""


def _rechazo_gps_de_otro(datos):
    """
    Con dos móviles abiertos a la vez y lejos uno de otro (o uno con mala posición), cada uno pondría la
    suya cada 15 s. Se queda la del primero, y otro solo la cambia sin que nadie lo pida si es más
    precisa: así nunca van y vienen. Motivo del rechazo, o "".
    """
    ultima = _sinc_movil["gps"]
    if (ultima is None or str(datos.get("equipo") or "") == ultima["equipo"]
            or time.monotonic() - ultima["t"] > GPS_DE_OTRO_S or _precision_gps(datos) < ultima["precision"]):
        return ""
    return _("otro móvil ya ha dado una ubicación igual o más precisa")


def _precision_gps(datos):
    try:
        return max(1.0, float(datos.get("precision_m")))
    except (TypeError, ValueError):
        return float("inf")


def _espera_hora_auto():
    """
    Motivo para no cambiar ahora el reloj sin que lo pida nadie, o "". Es más estricto que con la
    ubicación: las esperas y los nombres de las fotos usan el reloj, y SynScan Pro corre en este PC y
    calcula con él dónde está cada estrella (un minuto son 15′), así que con la montura ya alineada
    un salto desplazaría el GoTo.
    """
    if _sinc_movil["error_hora"]:
        return _sinc_movil["error_hora"]
    if _sinc_movil["hora_cambiada"]:
        return _("el reloj ya se ha corregido una vez desde que arrancó la app")
    if _conexion_auto["en_curso"]:
        return _("se está conectando el equipo")
    if bucle.activo or plan_sesion.trabajo_plan.en_curso:
        return _("el apilado está en marcha")
    trabajo = _trabajos_en_curso()
    if not trabajo:
        for nombre, t in ((N_("foto de día"), foto_dia.trabajo_foto_dia), (N_("timelapse"), foto_dia.trabajo_timelapse)):
            if t.en_curso:
                trabajo = _(nombre)
    if trabajo:
        return _("hay un trabajo de {nombre} en marcha", nombre=trabajo)
    if mosaico.trabajo_mosaico.en_curso:
        return _("hay un mosaico en marcha")
    if disco.guiado.activo:
        return _("se está guiando por el disco")
    if GUARDADO["en_curso"] or _pad["activo"] or _apagado["accion"]:
        return _("el equipo está ocupado")
    # Lo apuntado con fecha futura es de antes de que el reloj se atrasara: no dice nada de esta noche
    hechos = guia.hechos()
    if (ULTIMO_GOTO or _montura_sincronizada["si"] or centrado.trabajo_centrado.terminado or alineacion.trabajo_alineacion.terminado
            or puesta_estacion.trabajo_puesta_estacion.terminado
            or any(hechos.get(k, float("inf")) <= time.time() for k in ("alineacion", "puesta_estacion"))):
        return _("la montura ya está alineada o ha hecho un GoTo, y un salto del reloj lo desplazaría")
    return ""


def _estado_sincronizar_movil():
    """Lo que necesita el móvil para decidir si manda su hora y su posición (ubicacion_movil.js)."""
    if not _sincronizar_auto():
        return {"activado": False, "espera_hora": "", "espera_ubicacion": ""}
    return {"activado": True, "espera_hora": _espera_hora_auto(), "espera_ubicacion": _espera_ubicacion_auto()}


@app.route('/sincronizar-movil', methods=['POST'])
def sincronizar_movil():
    """
    Hora y posición que manda sola la app del móvil ({"hora_utc_ms"} y/o {"latitud", "longitud",
    "altitud", "precision_m", "equipo"}), o {"activado": bool} para encender o apagar la sincronización
    automática. Aquí se vuelve a mirar si se puede: entre que el móvil lo ve y lo manda puede haber
    empezado un trabajo. Devuelve qué se ha cambiado.
    """
    datos = request.get_json(silent=True) or {}
    if "activado" in datos:
        _guardar_en_config("Observatorio", {"sincronizar_auto": "true" if datos["activado"] else "false"})
        if datos["activado"]:
            _sinc_movil.update(ubicacion_a_mano=False, hora_cambiada=False, error_hora="", gps=None)
        log.info("Sincronización automática con el móvil: %s", "activada" if datos["activado"] else "desactivada")
        return jsonify(dict(_estado_sincronizar_movil(), ok=True))
    salida = {"ok": True, "hora": False, "ubicacion": False}
    if not _sincronizar_auto():
        return jsonify(salida)
    if "hora_utc_ms" in datos and not _espera_hora_auto():
        import hora_sistema
        try:
            hora_ms = float(datos["hora_utc_ms"])
            if hora_ms >= HORA_VIGENCIA_MIN_MS and abs(hora_sistema.desfase_s(hora_ms)) >= DESFASE_HORA_AUTO_S:
                hora_sistema.poner_en_hora(hora_ms)
                _sinc_movil["hora_cambiada"] = salida["hora"] = True
                session.modified = True     # la galleta lleva la hora: con el reloj cambiado, la vieja no valdría
                voz.decir(_("Reloj del ordenador puesto en hora"))
        except (TypeError, ValueError):
            pass
        except hora_sistema.SinPermisoHora as e:
            _sinc_movil["error_hora"] = str(e)
            log.warning("El reloj no se puede poner en hora solo: %s", e)
        except Exception as e:
            _sinc_movil["error_hora"] = _("No se pudo cambiar la hora: {e}", e=e)
            log.exception("No se pudo poner el PC en hora con el móvil")
    if "latitud" in datos and not _espera_ubicacion_auto():
        salida["rechazo_ubicacion"] = _rechazo_gps_de_otro(datos)
    if salida.get("rechazo_ubicacion") == "":
        error, __ = _guardar_observatorio({k: datos[k] for k in ("latitud", "longitud", "altitud") if k in datos}
                                         | {"origen": "gps automático"}, stellarium=usar_stellarium())
        salida["ubicacion"] = error is None
        if error is None:
            _sinc_movil["gps"] = {"equipo": str(datos.get("equipo") or ""), "precision": _precision_gps(datos),
                                  "t": time.monotonic()}
    salida.update(latitud=LATITUD_OBSERVATORIO, longitud=LONGITUD_OBSERVATORIO, altitud=ALTITUD_OBSERVATORIO)
    return jsonify(salida)


@app.route('/hora', methods=['POST'])
def poner_pc_en_hora():
    """Pone el reloj del PC con la hora del móvil (milisegundos UTC, como Date.now())."""
    import hora_sistema
    datos = request.get_json(silent=True) or {}
    try:
        hora_ms = float(datos["hora_utc_ms"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Falta la hora del móvil")}), 400
    try:
        antes = hora_sistema.poner_en_hora(hora_ms)
    except hora_sistema.SinPermisoHora as e:
        return jsonify({"ok": False, "error": str(e), "sin_permiso": True}), 403
    except Exception as e:
        log.exception("No se pudo poner el PC en hora")
        return jsonify({"ok": False, "error": _("No se pudo cambiar la hora: {e}", e=e)}), 500
    _sinc_movil["error_hora"] = ""
    session.modified = True     # la galleta lleva la hora: con el reloj cambiado, la vieja no valdría
    voz.decir(_("Reloj del ordenador puesto en hora"))
    return jsonify({"ok": True, "corregido_s": round(-antes, 1), "hora_utc_ms": int(time.time() * 1000),
                    "hora_local": datetime.now().strftime("%H:%M:%S"), "zona_horaria": time.strftime("%Z")})


@app.route('/conectar-equipo', methods=['POST'])
def conectar_equipo():
    """
    Botón Conectar/Reconectar del menú: montura y cámara (y Stellarium).
    Reconecta de verdad (desconectar + conectar) para aplicar un cambio de driver.
    """
    return jsonify(_conectar_equipo_completo())


@app.route('/ascom-drivers')
def ascom_drivers():
    """Drivers ASCOM registrados (Telescope o Camera) sin abrir el diálogo Chooser en el PC."""
    tipo = request.args.get("tipo", "Telescope")
    drivers = []
    # De una en una: el asistente pide las dos listas a la vez y dos hilos leyendo el perfil de
    # ASCOM al mismo tiempo cierran la app con una violación de acceso (ver perfil_ascom.py)
    with perfil_ascom.CANDADO:
        try:
            drivers = perfil_ascom.drivers_registrados(tipo)
        except Exception as e:
            log.warning("No se pudo leer el perfil ASCOM (%s): %s", tipo, e)
        if tipo == "Camera":
            # Las cámaras que se pueden usar sin ASCOM, por el SDK de su marca (camara_sdk.py), primero.
            # La marca de la cámara abierta ahora (conectada o en el modo en vivo) no se vuelve a sondear.
            no_tocar = ()
            if camara.esta_conectado() or camara.reservado_por:
                try:
                    no_tocar = (camara_sdk.leer_driver(_dispositivos()["driver_camara"])[0],)
                except ValueError:
                    pass
            try:
                drivers = camara_sdk.detectar_camaras(no_tocar=no_tocar) + drivers
            except Exception as e:
                log.warning("No se pudieron buscar cámaras por SDK: %s", e)
    return jsonify({"drivers": drivers})


@app.route('/montura/limpiar-sync', methods=["POST"])
def montura_limpiar_sync():
    """Borra a mano las sincronizaciones/modelo de apuntado guardados en la app SynScan."""
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "mensaje": _("Pausa o detén el apilado antes de borrar las sincronizaciones")}), 409
    try:
        ok, msg = montura.ejecutar(limpiar_sincronizaciones, timeout=20)
    except ErrorHardware as e:
        return jsonify({"ok": False, "mensaje": _("Montura no disponible: {e}", e=e)}), 503
    voz.decir(_("Sincronizaciones anteriores borradas") if ok else _("No se han podido borrar las sincronizaciones"))
    return jsonify({"ok": ok, "mensaje": msg})


@app.route('/montura/asentamiento', methods=["GET", "POST"])
def montura_asentamiento():
    """
    Segundos de asentamiento de la montura ([Montura] asentamiento_s): espera entre el
    final de un movimiento y la siguiente foto. GET lo devuelve; POST {segundos} lo guarda.
    """
    if request.method == "POST":
        datos = request.get_json(silent=True) or {}
        try:
            segundos = float(datos.get("segundos"))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "mensaje": _("Indica un número de segundos")}), 400
        if not 0 <= segundos <= 60:
            return jsonify({"ok": False, "mensaje": _("El asentamiento debe estar entre 0 y 60 s")}), 400
        with config_ini.editar() as cfg:
            if "Montura" not in cfg:
                cfg["Montura"] = {}
            cfg["Montura"]["asentamiento_s"] = f"{segundos:g}"
            # Las secciones con su propio valor mandarían sobre este: se vacían para que
            # el ajuste de la web sea el que se aplica en todos los movimientos.
            for sec in ("Centrado", "Alineacion", "PuestaEnEstacion", "Dithering"):
                if sec in cfg and cfg[sec].get("asentamiento_s", "").strip():
                    cfg[sec]["asentamiento_s"] = ""
        log.info("Asentamiento de la montura: %.1f s", segundos)
        return jsonify({"ok": True, "segundos": asentamiento_montura(), "mensaje": _("Asentamiento guardado: {s} s", s=fmt_num(segundos))})
    return jsonify({"ok": True, "segundos": asentamiento_montura()})


@app.route('/reconectar-telescopio')
def reconectar_telescopio():
    try:
        montura.reconectar()
    except ErrorHardware as e:
        return _("❌ Error: {e}", e=e)
    return _("✅ Telescopio reconectado correctamente")

@app.route('/move')
def move():
    direction = request.args.get('dir')
    speed = float(request.args.get('speed', 0.5))

    def _mover(telescope):
        # Guardar estado previo de Tracking
        estaba_tracking = telescope.Tracking

        if direction == 'N' and telescope.CanMoveAxis(1):
            telescope.MoveAxis(1, speed)
        elif direction == 'S' and telescope.CanMoveAxis(1):
            telescope.MoveAxis(1, -speed)
        elif direction == 'E' and telescope.CanMoveAxis(0):
            telescope.MoveAxis(0, speed)
        elif direction == 'W' and telescope.CanMoveAxis(0):
            telescope.MoveAxis(0, -speed)
        else:
            return _("❌ Movimiento no permitido por el driver (CanMoveAxis = False)")

        # Restaurar el estado de Tracking si era True
        if estaba_tracking and not telescope.Tracking:
            telescope.Tracking = True

        return "Moving"

    try:
        return montura.ejecutar(_mover, timeout=10)
    except ErrorHardware as e:
        return f"❌ {e}"



@app.route('/stop')
def stop():
    def _parar(telescope):
        # Detener movimiento
        telescope.MoveAxis(0, 0)
        telescope.MoveAxis(1, 0)
        telescope.Tracking = True #Esto es para que mantenga el tranking funcionando despues de mover el telescopio, si no se queda parado
        # Reactivar seguimiento
        if not telescope.Tracking:
            telescope.Tracking = True
            print("✅ Seguimiento reactivado después de parar.")
        return "Stopped"

    try:
        return montura.ejecutar(_parar, timeout=10)
    except ErrorHardware as e:
        return f"❌ {e}"


# ─── Pad de movimiento (joystick virtual) ─────────────────────────────────
# El navegador manda la velocidad de cada eje en grados/segundo cuando cambia
# (escalones fijos: los mismos de las flechas, 0,1 / 0,5 / 1 / 3 °/s) y la
# repite cada 500 ms como latido. Si deja de mandar (se pierde el toque, se cae
# la red, se cierra la pestaña) un vigilante para los ejes al segundo: un
# MoveAxis sin su parada dejaría la montura girando. Las velocidades se pasan
# al driver tal cual, igual que hace /move con las flechas.
_pad = {"activo": False, "ultimo": 0.0, "vx": 0.0, "vy": 0.0, "lock": threading.Lock()}
PAD_TIMEOUT_S = 1.2


# Las velocidades se pasan al driver con montura_ejes.mover_ejes_ascom (la misma
# lógica que usa el seguimiento de objetos); AxisRates se anota en el log una vez.
_rangos_axisrates = montura_ejes.rangos_axisrates
_anotar_axisrates = montura_ejes.anotar_axisrates


def _pad_aplicar(vx, vy):
    return montura.ejecutar(lambda tel: montura_ejes.mover_ejes_ascom(tel, vx, vy), timeout=10)


def _pad_parar(motivo=""):
    with _pad["lock"]:
        estaba = _pad["activo"]
        _pad["activo"] = False
        _pad["vx"] = _pad["vy"] = 0.0
    if estaba:
        try:
            _pad_aplicar(0.0, 0.0)
            if motivo:
                log.warning("Pad: ejes parados por %s", motivo)
        except ErrorHardware as e:
            log.error("Pad: no se pudo parar la montura: %s", e)


def _pad_vigilante():
    while True:
        time.sleep(0.3)
        with _pad["lock"]:
            caducado = _pad["activo"] and (time.time() - _pad["ultimo"] > PAD_TIMEOUT_S)
        if caducado:
            _pad_parar(f"silencio de más de {PAD_TIMEOUT_S} s")


threading.Thread(target=_pad_vigilante, name="pad-vigilante", daemon=True).start()


@app.route('/pad/mover', methods=['POST'])
def pad_mover():
    """JSON {vx, vy} en °/s (signo = sentido; eje 0 = acimut/AR, eje 1 = altura/DEC)."""
    d = request.get_json(silent=True) or {}
    try:
        vx = max(-20.0, min(20.0, float(d.get("vx", 0))))
        vy = max(-20.0, min(20.0, float(d.get("vy", 0))))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "mensaje": _("Velocidades no válidas")}), 400
    if vx == 0 and vy == 0:
        _pad_parar()
        return jsonify({"ok": True, "parado": True})
    if seguimiento.trabajo_seguimiento.en_curso:
        return jsonify({"ok": False, "mensaje": _("El seguimiento de objetos lleva la montura; páralo antes")}), 409
    with _pad["lock"]:
        # Latido con la misma velocidad: basta refrescar el vigilante, sin molestar a la montura
        repetido = _pad["activo"] and _pad["vx"] == vx and _pad["vy"] == vy
        _pad.update(activo=True, ultimo=time.time(), vx=vx, vy=vy)
    if repetido:
        return jsonify({"ok": True, "repetido": True})
    try:
        _pad_aplicar(vx, vy)
        return jsonify({"ok": True})
    except ErrorHardware as e:
        _pad_parar()
        return jsonify({"ok": False, "mensaje": str(e)}), 409


@app.route('/pad/parar', methods=['POST'])
def pad_parar():
    _pad_parar()
    return jsonify({"ok": True})


# Ruta para capturar una imagen con la cámara ASCOM
import numpy as np
from astropy.io import fits

def revelar_foto_noche(imagen_fits, patron_bayer):
    """
    Foto de noche revelada como en la vista de Cámara: debayer a 16 bits con el patrón
    de la cabecera, auto-stretch STF y la saturación de Configuración. Devuelve BGR/gris uint8.
    """
    # imagen_fits es un array 2D (raw CFA de la cámara). Se debayeriza directamente a
    # 16 bits; nunca reducir a 8 bits antes de este paso.
    if imagen_fits.ndim == 2 and patron_bayer in ('RGGB', 'BGGR', 'GRBG', 'GBRG'):
        rgb = debayer_rgb(imagen_fits, patron_bayer)
    else:
        # Sensor mono (o patrón no Bayer): mostrar en escala de grises
        rgb = imagen_fits
    imagen_mtf = apply_stf_color(rgb)
    nuevo_config = configparser.ConfigParser(strict=False)
    nuevo_config.read("config.ini")
    intensidad_color = float(nuevo_config["Dispositivos"].get("color_intensity", 1.0))
    imagen_mtf = aumentar_saturacion(imagen_mtf, factor=intensidad_color)
    # cv2 espera BGR
    return cv2.cvtColor(imagen_mtf, cv2.COLOR_RGB2BGR) if imagen_mtf.ndim == 3 else imagen_mtf


# Nombre en la web de cada paso del procesado (procesado.SUBFASES)
FASES_REVELADO = {"gradiente": N_("Quitando el gradiente"), "estirando": N_("Estirando"), "ruido": N_("Reduciendo el ruido"),
                  "nitidez": N_("Afilando (deconvolución)"), "contraste": N_("Contraste local"), "color": N_("Color")}


def revelar_foto_noche_apilado(imagen_fits, patron_bayer, escala=0.5, progreso=None, encuadre=None):
    """
    La misma foto de noche revelada como si fuera un apilado de una sola foto: debayer a
    16 bits, el recorte de zoom de Configuración (zoom_preview) y el procesado multiescala
    de procesado.py con el preset de Apilado ([Procesado] de config.ini). Tarda bastante
    más que revelar_foto_noche (la reducción de ruido manda), por eso se llama desde un
    hilo. `escala`: 0.5 para la vista de Cámara, 1.0 para la galería. `encuadre`: el giro
    de Cámara (giro_camara), que se aplica con el zoom sobre la imagen lineal. Devuelve BGR uint8.
    """
    import procesado
    if imagen_fits.ndim == 2 and patron_bayer in ('RGGB', 'BGGR', 'GRBG', 'GBRG'):
        rgb = debayer_rgb(imagen_fits, patron_bayer)
    elif imagen_fits.ndim == 2:
        rgb = np.repeat(imagen_fits[:, :, None], 3, axis=2)       # sensor mono: los tres canales iguales
    else:
        rgb = imagen_fits
    rgb = np.asarray(rgb, dtype=np.float32)
    e = encuadre or giro_camara.SIN_GIRO
    balance = procesado.balance_estrellas(rgb)                 # color: con las estrellas del campo completo
    rgb, __ = procesado.girar_campo(rgb, procesado.fraccion_campo(), e.get("giro", 0.0),
                                   zona=(0, 0, rgb.shape[1], rgb.shape[0]), espejo=bool(e.get("espejo")))
    rgb8 = procesado.procesar(rgb, 1, procesado.leer_config(), escala=escala, progreso=progreso, balance=balance)
    return cv2.cvtColor(rgb8, cv2.COLOR_RGB2BGR)


def _escala_revelado_vista():
    """Como la vista previa del apilado: media resolución salvo con el zoom al 50 % o menos."""
    import procesado
    return 0.5 if procesado.fraccion_campo() > 0.5 else 1.0


def capturar_y_guardar(apilar=False, usar_dark=True, generar_preview=True, descripcion=None, ganancia=None, copia=None,
                       exposicion=None, en_bucle=False):
    """
    Expone, calibra (dark/flat), escribe static/captura.fits y, si `apilar`,
    una copia en capturas/ que recoge el apilador. Devuelve un dict:
      {"ok": True, "mensaje": ..., "ruta": ...}  o
      {"ok": False, "mensaje": ..., "cancelada": bool}
    No usa `request`: sirve tanto para la ruta web como para el bucle del servidor.
    `ganancia`, `exposicion`: solo para esta captura (Cámara); si son None, las de config.ini.
    Con una exposición distinta se resta el dark de esa exposición, si lo hay.
    `copia`: None o {"carpeta", "formato" ("fits" | "jpg"), "nombre"} para guardar además
    esta foto en una carpeta (modo continuo). El FITS es el mismo que static/captura.fits;
    el JPG es la foto revelada a resolución completa. Su ruta vuelve en "archivo".
    `en_bucle`: la llama el bucle del apilado; sus avisos de cada foto se pueden callar
    con [Voz] silenciar_bucle_apilado.
    """
    descripcion = descripcion or _("Captura")     # se enseña en la cabecera de Apilado y Cámara
    # Si la cámara ya está exponiendo, no encolar otra captura detrás
    if camara.ocupado:
        return {"ok": False, "mensaje": _("⏳ Ya hay una captura en curso"), "ocupada": True}
    if foto_dia.trabajo_timelapse.en_curso:
        return {"ok": False, "mensaje": _("⏳ Hay un timelapse en marcha; páralo antes desde Cámara"), "ocupada": True}

    # Antes de exponer: que la montura siga el cielo (si algo apagó el seguimiento, se reactiva y queda en el log)
    _asegurar_seguimiento(descripcion.lower() if descripcion else "la foto")

    nuevo_config = configparser.ConfigParser(strict=False)
    nuevo_config.read("config.ini")
    EXPOSICION = float(nuevo_config["Dispositivos"].get("exposicion_captura", 10)) if exposicion is None else float(exposicion)
    disp = _dispositivos()
    BINNING, FOCAL_LEN = disp["binning"], disp["focal"]     # valores en vivo, no los de arranque
    GANANCIA = disp["ganancia"] if ganancia is None else int(ganancia)

    if en_bucle:
        _PARAMETROS_BUCLE.update({"exposicion": EXPOSICION, "ganancia": GANANCIA, "binning": BINNING})

    # En el bucle del apilado estos avisos se repiten en cada foto: se pueden callar aparte
    categoria_voz = ("capturas", "bucle_apilado") if en_bucle else "capturas"

    def _exponer(cam):
        print(f"📸 Iniciando exposición de {EXPOSICION} segundos...")
        voz.decir(ngettext("Empieza exposición de {n} segundo", "Empieza exposición de {n} segundos", round(EXPOSICION)),
                  categoria=categoria_voz)
        frame = capturar_frame(cam, EXPOSICION, BINNING, descripcion=descripcion, ganancia=GANANCIA)
        temperatura = darks.leer_temperatura(cam)     # recién descargada: la del dark se lee en el mismo momento
        print("✅ Exposición finalizada.")
        voz.decir(_("Exposición terminada"), categoria=categoria_voz)
        return frame, cam.SensorType, cam.PixelSizeX, cam.PixelSizeY, leer_ganancia(cam)["actual"], temperatura

    try:
        imagen_fits, sensor_type, pixel_size_x, pixel_size_y, ganancia_real, temperatura = camara.ejecutar(
            _exponer, timeout=EXPOSICION + 90)
    except CapturaCancelada:
        voz.decir(_("Captura cancelada"))
        humor.decir("cancelado")
        return {"ok": False, "mensaje": _("⏹️ Captura cancelada"), "cancelada": True}
    except ErrorHardware as e:
        voz.decir(_("Error de cámara"))
        humor.decir("error_camara")
        return {"ok": False, "mensaje": _("Error: {e}", e=e)}

    # RA/Dec solo van a la cabecera del FITS (OBJCTRA/OBJCTDEC). Si la montura no
    # contesta (SynScan sin enlace, wifi caído) la foto sigue siendo buena: se usa la
    # última posición conocida y se avisa, en vez de tirar la toma y parar el bucle.
    estado_captura.poner_fase(_("Leyendo la posición de la montura"))
    try:
        ra_actual, dec_actual = montura.ejecutar(
            lambda tel: (tel.RightAscension, tel.Declination), timeout=10)
        _ULTIMA_POSICION_MONTURA.update({"ra": ra_actual, "dec": dec_actual})
    except ErrorHardware as e:
        if _ULTIMA_POSICION_MONTURA:
            ra_actual, dec_actual = _ULTIMA_POSICION_MONTURA["ra"], _ULTIMA_POSICION_MONTURA["dec"]
            log.warning("Montura sin respuesta al leer RA/Dec (%s): la cabecera lleva la última posición conocida", e)
        elif ULTIMO_GOTO:
            ra_actual, dec_actual = coordenadas.a_montura(ULTIMO_GOTO["ra"], ULTIMO_GOTO["dec"])
            log.warning("Montura sin respuesta al leer RA/Dec (%s): la cabecera lleva el destino del último GoTo", e)
        else:
            estado_captura.poner_fase("")
            return {"ok": False, "mensaje": _("Error: {e}", e=e)}

    try:
        estado_captura.poner_fase(_("Restando el dark y el flat"))
        # ───── Aplicar dark maestro (el de la biblioteca que casa con exposición, ganancia y binning, y más cercano en temperatura) ─────
        eleccion_dark = darks.elegir_dark(EXPOSICION, GANANCIA, BINNING, temperatura) if usar_dark else None
        dark_aplicado = False
        if eleccion_dark:
            print(f"🌑 Aplicando dark maestro: {eleccion_dark['ruta']} ({eleccion_dark['temperatura']} °C; sensor a {temperatura} °C)")
            with fits.open(eleccion_dark["ruta"]) as hdul_dark:
                dark_data = hdul_dark[0].data.astype(np.float32)

                if dark_data.shape == imagen_fits.shape:
                    imagen_fits = imagen_fits.astype(np.float32) - dark_data
                    imagen_fits = np.clip(imagen_fits, 0, 65535).astype(np.uint16)
                    dark_aplicado = True
                else:
                    print(f"⚠️ Tamaño del dark no coincide. Saltando corrección.")
        elif usar_dark:
            print(f"ℹ️ No hay dark maestro para {EXPOSICION:.2f} s, ganancia {GANANCIA}, binning {BINNING}.")
        # Para los textos de Apilado y Cámara
        info_temperatura = {"temperatura": temperatura,
                            "dark_temperatura": eleccion_dark["temperatura"] if dark_aplicado else None,
                            "dark_diferencia": eleccion_dark["diferencia"] if dark_aplicado else None,
                            "dark_lejos": bool(dark_aplicado and eleccion_dark["lejos"])}
        # Si el sensor se aleja del dark a lo largo de la sesión, se dice una vez (y otra al volver); la cabecera lo enseña
        cambio = darks.aviso_temperatura.registrar(temperatura, eleccion_dark if dark_aplicado else None)
        if cambio == "empieza":
            aviso = _("El sensor está a {sensor} grados y el dark más cercano a {dark}: conviene hacer darks a esta temperatura",
                      sensor=round(temperatura), dark=round(eleccion_dark["temperatura"]))
            log.warning("Dark lejos de la temperatura del sensor: %s (%s)", aviso, eleccion_dark["nombre"])
            voz.decir(aviso)
        elif cambio == "termina":
            log.info("El dark vuelve a estar cerca de la temperatura del sensor (%s)", eleccion_dark["nombre"])
            voz.decir(_("El dark vuelve a estar cerca de la temperatura del sensor"))

        # ───── Aplicar flat maestro (el del binning actual) ─────
        ruta_flat = flats.buscar_flat(BINNING)
        imagen_fits, flat_aplicado = aplicar_flat_maestro(imagen_fits, ruta_flat)


        # ───── Crear FITS ─────
        hdu = fits.PrimaryHDU(imagen_fits)
        # Mapa de enum → nombre
        _map = {2: 'RGGB', 3: 'CMYG', 4: 'CMYG2', 5: 'LRGB'}
        patron_bayer = _map.get(sensor_type, 'Mono/Colour')
        hdu.header['BAYERPAT'] = (patron_bayer, 'Patron Bayer segun ASCOM SensorType')
        hdu.header['XBAYROFF'] = (0, 'Desplazamiento X del patron Bayer')
        hdu.header['YBAYROFF'] = (0, 'Desplazamiento Y del patron Bayer')

        hdu.header['BZERO'] = 32768
        hdu.header['BSCALE'] = 1
        hdu.header['COMMENT'] = f"Imagen capturada con binning {BINNING}x{BINNING}"
        ra_str, dec_str = formatear_ra_dec(ra_actual, dec_actual)
        hdu.header['OBJCTRA'] = ra_str
        hdu.header['OBJCTDEC'] = dec_str
        hdu.header['XPIXSZ'] = pixel_size_x * BINNING
        hdu.header['YPIXSZ'] = pixel_size_y * BINNING
        hdu.header['FOCALLEN'] = FOCAL_LEN
        hdu.header['XBINNING'] = BINNING
        hdu.header['YBINNING'] = BINNING
        hdu.header['IMAGETYP'] = 'LIGHT'
        hdu.header['EXPTIME'] = (float(EXPOSICION), 'Exposicion (s)')
        hdu.header['EXPOSURE'] = (float(EXPOSICION), 'Exposicion (s)')
        if ganancia_real is not None:
            hdu.header['GAIN'] = (ganancia_real, 'Ganancia de la camara')
        hdu.header['DATE-OBS'] = time.strftime("%Y%m%d_%H%M%S")
        if temperatura is not None:
            hdu.header['CCD-TEMP'] = (round(temperatura, 2), 'Temperatura del sensor al descargar (C)')
        hdu.header['DARKCORR'] = ('T' if dark_aplicado else 'F', 'Dark master aplicado')
        if dark_aplicado:
            hdu.header['DARKFILE'] = (eleccion_dark["nombre"], 'Archivo dark utilizado')
            if eleccion_dark["temperatura"] is not None:
                hdu.header['DARKTEMP'] = (round(eleccion_dark["temperatura"], 2), 'Temperatura del dark utilizado (C)')
        hdu.header['FLATCORR'] = ('T' if flat_aplicado else 'F', 'Flat master aplicado')
        if flat_aplicado:
            hdu.header['FLATFILE'] = (os.path.basename(ruta_flat), 'Archivo flat utilizado')
        if en_bucle and apilar:
            # Lo que la app ha movido la montura a propósito hasta esta foto: con ello el
            # apilador mide la deriva del campo (deriva.py)
            for clave, valor in deriva.estado.cabecera(EXPOSICION).items():
                hdu.header[clave] = valor

        estado_captura.poner_fase(_("Guardando la foto"))
        hdu.writeto(RUTA_IMAGEN, overwrite=True)
        ruta_guardada = RUTA_IMAGEN

        # ───── Copia de esta foto en la carpeta de la serie (modo continuo) ─────
        archivo_copia = None
        if copia and copia.get("formato") == "fits":
            os.makedirs(copia["carpeta"], exist_ok=True)
            archivo_copia = os.path.join(copia["carpeta"], copia["nombre"] + ".fits")
            hdu.writeto(archivo_copia, overwrite=True)

        # ───── Guardar para apilado si se solicita ─────
        if apilar:
            os.makedirs("capturas", exist_ok=True)
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            ruta_destino = os.path.join("capturas", f"img_{timestamp}.fits")
            hdu.writeto(ruta_destino, overwrite=True)
            ruta_guardada = ruta_destino

        # ───── Miniatura rápida de esta toma (superpíxel, ~0,2 s) ─────
        try:
            mini = miniatura_cfa_rgb(imagen_fits, patron_bayer, ancho=600) if imagen_fits.ndim == 2 \
                else apply_stf_color(cv2.resize(imagen_fits, (600, int(imagen_fits.shape[0] * 600 / imagen_fits.shape[1]))))
            cv2.imwrite(RUTA_ULTIMA_CAPTURA, cv2.cvtColor(mini, cv2.COLOR_RGB2BGR) if mini.ndim == 3 else mini,
                        [cv2.IMWRITE_JPEG_QUALITY, 80])
            ULTIMA_CAPTURA.update({"version": ULTIMA_CAPTURA["version"] + 1,
                                   "hora": time.strftime("%H:%M:%S"),
                                   "exposicion": EXPOSICION, "dark": dark_aplicado,
                                   "ganancia": ganancia_real, "pixel_um": float(pixel_size_x), **info_temperatura})
        except Exception as e:
            log.warning("No se pudo generar la miniatura de la captura: %s", e)

        if not generar_preview:
            return {"ok": True, "mensaje": _("Captura de {s} s guardada", s=fmt_num(EXPOSICION)), "ruta": ruta_guardada,
                    "dark": dark_aplicado, "ganancia": ganancia_real, "exposicion": EXPOSICION, "archivo": archivo_copia,
                    "hora": ULTIMA_CAPTURA.get("hora"), **info_temperatura}

        # ───   Revelado (debayer, STF, saturación) y versión reducida para la web   ───
        estado_captura.poner_fase(_("Revelando la foto"))
        sin_girar = revelar_foto_noche(imagen_fits, patron_bayer)
        imagen_web, encuadre = giro_camara.girar(sin_girar)      # el giro de Cámara; el FITS queda sin girar
        info_enfoque = None
        if enfoque.activo() and imagen_fits.ndim == 2:
            # Modo enfoque (enfoque.py): solo el verde en gris, con la estrella más brillante ampliada
            try:
                rgb_lineal = debayer_rgb(imagen_fits, patron_bayer).astype(np.float32)
                imagen_web, encuadre, info_enfoque = enfoque.imagen_foto_noche(rgb_lineal, giro_camara.girar)
                print(f"🔍 Enfoque: {enfoque.texto_info(info_enfoque)}")
                if info_enfoque.get("aviso"):
                    voz.decir(enfoque.texto_aviso(info_enfoque["aviso"]))
                    guia.enfoque_detectado(info_enfoque["aviso"])     # la guía sabrá que ya se ha enfocado
            except Exception as e:
                log.warning("Modo enfoque: %s", e)
        guardar_jpg_web(RUTA_IMAGEN_WEB, imagen_web)
        # La foto que se ve ahora en Cámara está en static/captura.fits (para "Apunta aquí" y la galería)
        foto_actual.registrar("noche", imagen_fits.shape[1], imagen_fits.shape[0], BINNING,
                              exposicion=EXPOSICION, ganancia=ganancia_real, encuadre=encuadre, sin_girar=sin_girar)
        if copia and copia.get("formato") == "jpg":
            # La foto revelada entera (no la reducida de la web), para tener la serie sin el peso del FITS
            os.makedirs(copia["carpeta"], exist_ok=True)
            archivo_copia = os.path.join(copia["carpeta"], copia["nombre"] + ".jpg")
            cv2.imwrite(archivo_copia, imagen_web, [cv2.IMWRITE_JPEG_QUALITY, 92])

        return {"ok": True, "mensaje": _("Captura de {s} s guardada", s=fmt_num(EXPOSICION)), "ruta": ruta_guardada,
                "dark": dark_aplicado, "ganancia": ganancia_real, "exposicion": EXPOSICION, "archivo": archivo_copia,
                "hora": ULTIMA_CAPTURA.get("hora"), "enfoque": info_enfoque, **info_temperatura}

    except Exception as e:
        log.exception("Error al procesar la captura")
        return {"ok": False, "mensaje": _("❌ Error al capturar la imagen: {e}", e=e)}
    finally:
        estado_captura.poner_fase("")


def _exposicion_pedida(valor):
    """Exposición opcional de una foto de Cámara (segundos, 0.001–3600); None = la de config.ini."""
    try:
        exposicion = float(str(valor if valor is not None else "").strip().replace(",", "."))
    except ValueError:
        return None
    return exposicion if 0.001 <= exposicion <= 3600 else None


# Función para capturar imagen y mostrarla en la web
@app.route('/capturar-imagen')
def capturar_imagen():
    apilar = request.args.get("apilar", "0") == "1"
    usar_dark = request.args.get("dark", "1") != "0"   # ?dark=0: no restar dark aunque exista
    quiere_json = request.args.get("json", "0") == "1"
    try:
        ganancia = int(request.args["ganancia"]) if request.args.get("ganancia", "").strip() else None
    except ValueError:
        ganancia = None
    exposicion = _exposicion_pedida(request.args.get("exposicion"))
    resultado = capturar_y_guardar(apilar=apilar, usar_dark=usar_dark, ganancia=ganancia, exposicion=exposicion)
    if quiere_json:
        codigo = 200 if resultado["ok"] else (409 if resultado.get("ocupada") else 500)
        return jsonify(resultado), codigo
    if not resultado["ok"]:
        if resultado.get("ocupada"):
            return resultado["mensaje"], 409
        return resultado["mensaje"]
    if apilar:
        return resultado["mensaje"]
    return _pagina_camara(hay_foto=True)

@app.route('/imagen-capturada')
def imagen_capturada():
    if not os.path.exists(RUTA_IMAGEN_WEB):
        return send_file("static/esperando.png", mimetype="image/png")
    response = send_file(RUTA_IMAGEN_WEB, mimetype='image/jpeg')
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.route('/buscar-objetos')
def buscar_objetos():
    """
    Sugerencias para el GoTo: ?q=patrón. '*' vale por cualquier texto y '?'
    por un carácter ("*tsuchinshan*", "c/2023*", "12p*"); sin comodines
    busca que lo contenga. Mira en cometas y asteroides (listas del MPC) y
    en el catálogo de Esta noche. Devuelve nombre exacto, tipo, magnitud y,
    para los del catálogo, coordenadas para ir directo.
    """
    q = request.args.get("q", "").strip()
    if len(q.replace("*", "").replace("?", "").strip()) < 2:
        return jsonify({"resultados": []})
    resultados = []
    try:
        rx = cuerpos_menores._patron_a_regex(q)
        for o in esta_noche.cargar_catalogo():
            # Cada nombre por separado: "*31" debe encajar con "M 31", no con un
            # texto pegado donde "NGC 6531" del nombre alternativo acabe en 31
            if not rx:
                break
            principal = any(rx.search(cuerpos_menores._normalizar(x)) for x in (o["id"], o["nombre"]) if x)
            if not principal:
                # El nombre en el otro idioma («Heart Nebula» con la app en español, y al revés)
                principal = any(rx.search(cuerpos_menores._normalizar(x))
                                for x in [o.get("nombre_es", "")] + catalogo_offline.nombres(o["id"]) if x)
            por_alt = (not principal) and bool(o["nombre_alt"]) and bool(rx.search(cuerpos_menores._normalizar(o["nombre_alt"])))
            if principal or por_alt:
                # Si encaja por el nombre alternativo (p. ej. "NGC 6531" de M21), mostrarlo para que se entienda
                detalle = f"{o['id']}" + (f" · {o['nombre_alt']}" if por_alt else "") + f" · {o['tipo']}" + (f" · mag {o['mag']}" if o["mag"] is not None else "")
                resultados.append({"nombre": o["nombre"], "detalle": detalle, "tipo": o["tipo"], "mag": o["mag"],
                                   "ra": o["ra_h"], "dec": o["dec_deg"], "_orden": 1 if por_alt else 0})
    except Exception as e:
        log.warning("Búsqueda en el catálogo: %s", e)
    try:
        for c in cuerpos_menores.buscar_patron(q, maximo=40):
            mag = None
            try:
                __, __, info = cuerpos_menores.coordenadas(c["nombre"], LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO)
                mag = info["mag"]
            except Exception:
                pass
            resultados.append({"nombre": c["nombre"], "detalle": (_("Cometa") if c["tipo"] == "cometa" else _("Asteroide")) + (f" · mag {mag}" if mag is not None else ""),
                               "tipo": c["tipo"], "mag": mag, "_orden": 0})
    except Exception as e:
        log.warning("Búsqueda en cuerpos menores: %s", e)
    # Después, el catálogo completo del planetario (OpenNGC y estrellas): lo que no
    # está en Esta noche, p. ej. "ngc 7331" o "albireo"
    try:
        ya = [o["id"] for o in esta_noche.cargar_catalogo()]
        for f in catalogo_offline.buscar_patron(q, maximo=15, excluir_ids=ya):
            detalle = f["id"]
            if f["name_catalogo"] not in (f["id"], f["name"]):
                detalle += f" · {f['name_catalogo']}"
            detalle += f" · {f['type']}" + (f" · mag {f['mag']}" if f["mag"] is not None else "")
            resultados.append({"nombre": f["name"], "detalle": detalle, "tipo": f["type"], "mag": f["mag"],
                               "ra": f["ra"], "dec": f["dec"], "_orden": 2})
    except Exception as e:
        log.warning("Búsqueda en el catálogo local: %s", e)
    # Primero los de Esta noche (por nombre, luego por el alternativo), después cometas y
    # asteroides, y al final el catálogo completo; dentro de cada grupo, los más brillantes
    resultados.sort(key=lambda r: (r.pop("_orden", 0), r["mag"] is None, r["mag"] if r["mag"] is not None else 99))
    return jsonify({"resultados": resultados[:40]})


@app.route('/cuerpos-menores/estado')
def cuerpos_menores_estado():
    e = cuerpos_menores.estado()
    try:
        n = len(cuerpos_menores.cargar())
    except Exception:
        n = 0
    return jsonify({"edad_cometas_dias": e["cometas"], "edad_asteroides_dias": e["asteroides"], "cuerpos": n})


@app.route('/cuerpos-menores/actualizar', methods=['POST'])
def cuerpos_menores_actualizar():
    n, msg = cuerpos_menores.actualizar(forzar=True)
    return jsonify({"ok": n > 0, "mensaje": msg, **cuerpos_menores.estado()})


@app.route('/esta-noche')
def vista_esta_noche():
    return render_template('esta_noche.html', mostrar_volver=True)


@app.route('/planetario')
def vista_planetario():
    """Mapa del cielo offline (Celestia Atlas, static/atlas): tocar un objeto y hacer GOTO."""
    return render_template('planetario.html', mostrar_volver=True)


# Geometría del sensor (px y tamaño de píxel) para dibujar el encuadre de la
# cámara sobre el mapa. Se lee una sola vez de la cámara cuando está libre.
_geometria_camara = {}
# Última vez que la montura no contestó: hasta cuándo no volver a leerla y por qué
_montura_sin_respuesta = {"hasta": 0.0, "error": ""}


_campo_cache = {"hasta": 0.0, "focal": None, "campo": None}


def _campo_planetario():
    """mosaico.campo_camara() para el rectángulo del planetario, como mucho una vez por minuto (lee cabeceras FITS)."""
    focal = _dispositivos()["focal"]
    if time.time() < _campo_cache["hasta"] and _campo_cache["focal"] == focal:
        return _campo_cache["campo"]
    try:
        c = mosaico.campo_camara(focal)
        campo = {"ancho_deg": c["ancho_deg"], "alto_deg": c["alto_deg"], "origen": c.get("origen", "")}
    except Exception as e:
        log.debug("Campo de la cámara para el planetario no disponible: %s", e)
        campo = None
    _campo_cache.update({"hasta": time.time() + 60, "focal": focal, "campo": campo})
    return campo


@app.route('/planetario/estado')
def planetario_estado():
    """
    Lo que el planetario necesita del PC en cada refresco: observador y hora,
    dónde apunta la montura (J2000), el encuadre de la cámara y cómo va el centrado.
    """
    montura_info = {"conectada": False}
    if not montura.esta_conectado():
        pass
    elif time.time() < _montura_sin_respuesta["hasta"]:
        # El driver está conectado pero la montura no contesta (SynScan sin enlace, montura
        # apagada): no insistir cada 2 s, que cada intento tarda y deja un error en el log.
        montura_info = {"conectada": False, "error": _montura_sin_respuesta["error"]}
    else:
        try:
            ra_m, dec_m, slewing = montura.ejecutar(
                lambda tel: (tel.RightAscension, tel.Declination, bool(tel.Slewing)),
                timeout=5, conectar=False)
            ra_h, dec_deg = coordenadas.desde_montura(ra_m, dec_m)
            montura_info = {"conectada": True, "ra_h": ra_h, "dec_deg": dec_deg, "slewing": slewing}
        except Exception as e:   # ErrorHardware o driver que no responde: el mapa sigue sin marcador
            _montura_sin_respuesta.update({"hasta": time.time() + 20, "error": str(e)})
            montura_info = {"conectada": False, "error": str(e)}
    if not _geometria_camara and camara.esta_conectado() and not camara.ocupado:
        try:
            ancho, alto, px = camara.ejecutar(
                lambda cam: (int(cam.CameraXSize), int(cam.CameraYSize), float(cam.PixelSizeX)),
                timeout=5, conectar=False)
            _geometria_camara.update({"ancho_px": ancho, "alto_px": alto, "pixel_um": px})
        except Exception as e:
            log.debug("Geometría de la cámara no disponible aún: %s", e)
    return jsonify({
        "observador": {"latitud": LATITUD_OBSERVATORIO, "longitud": LONGITUD_OBSERVATORIO,
                       "altitud": ALTITUD_OBSERVATORIO},
        "hora_utc_ms": int(time.time() * 1000),
        "altura_minima": float(ALTURA_MINIMA),
        "focal_mm": _dispositivos()["focal"],   # la de ahora, no la del arranque
        "camara": dict(_geometria_camara),
        # Sin cámara conectada, el campo de la última foto o resolución (para planificar en casa)
        "campo": _campo_planetario(),
        "montura": montura_info,
        "ultimo_goto": ({"objeto": ULTIMO_GOTO.get("objeto", ""), "ra_h": ULTIMO_GOTO.get("ra"),
                         "dec_deg": ULTIMO_GOTO.get("dec")} if ULTIMO_GOTO else None),
        "centrar_tras_goto": bool(centrado.leer_config().get("centrar_tras_goto", True)),
        "centrado": centrado.trabajo_centrado.estado(),
        # Giro de la cámara (CROTA2 del último plate solving), para dibujar el encuadre real
        "rotacion_camara": rotacion_camara.leer(),
    })


@app.route('/esta-noche/objetos')
def esta_noche_objetos():
    try:
        datos = esta_noche.obtener(LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO,
                                   altura_minima=float(ALTURA_MINIMA))
    except Exception as e:
        log.exception("Error calculando Esta noche")
        return jsonify({"error": str(e)}), 500
    # El lugar va para la gráfica de altura que pinta el móvil (sin tocar lo que guarda esta_noche)
    return jsonify(dict(datos, lugar={"lat": LATITUD_OBSERVATORIO, "lon": LONGITUD_OBSERVATORIO, "alt": ALTITUD_OBSERVATORIO}))


@app.route('/foto-prueba')
def foto_prueba():
    """Página de foto de prueba: no dispara nada al abrirse; el botón de dentro captura."""
    return _pagina_camara(hay_foto=os.path.exists(RUTA_IMAGEN_WEB))


def _pagina_camara(hay_foto):
    """La página Cámara (imagen.html) con todo lo que necesita su script, venga de la ruta que venga."""
    return render_template('imagen.html', mostrar_volver=True, hay_foto=hay_foto,
                           niveles_dia={k: v["nivel"] for k, v in foto_dia.OBJETIVOS.items()},
                           camara_sdk=camara_sdk.es_sdk(_dispositivos()["driver_camara"]))


def sincronizar_con_ultima_foto():
    """
    Resuelve la última foto de prueba con ASTAP y sincroniza la montura con
    esas coordenadas (un punto, sin mover el telescopio). Devuelve un dict
    con ok, mensaje y, si se resolvió, el error que tenía la montura en
    minutos de arco.
    """
    if not os.path.exists(RUTA_IMAGEN):
        return {"ok": False, "mensaje": _("No hay ninguna foto que resolver; haz una foto primero.")}
    if bucle.activo and not bucle.pausado:
        return {"ok": False, "mensaje": _("El apilado está capturando; páusalo antes de sincronizar.")}
    try:
        ra_m, dec_m = montura.ejecutar(lambda tel: (tel.RightAscension, tel.Declination), timeout=10)
    except ErrorHardware as e:
        return {"ok": False, "mensaje": _("Montura no disponible: {e}", e=e)}

    ruta_mono = os.path.splitext(RUTA_IMAGEN)[0] + "_mono.fits"
    generar_fits_monocromo_para_platesolve(RUTA_IMAGEN, ruta_mono)
    if not ejecutar_astap(ruta_mono):
        return {"ok": False, "mensaje": _("ASTAP no respondió a tiempo.")}
    coords_res = extraer_coordenadas_ini(RUTA_INI)
    if coords_res is None:
        return {"ok": False, "mensaje": _("ASTAP no ha podido resolver la foto (¿pocas estrellas, desenfoque, nubes?).")}
    ra_deg, dec_deg = coords_res
    ra_h = float(ra_deg) / 15.0
    if calcular_altitud(ra_h, dec_deg) < float(ALTURA_MINIMA):
        return {"ok": False, "mensaje": _("La foto apunta por debajo de la altura mínima; no se sincroniza.")}

    # Error que tenía la montura (comparado en J2000)
    ra_i, dec_i = coordenadas.desde_montura(ra_m, dec_m)
    error = float(SkyCoord(ra=ra_i * u.hourangle, dec=dec_i * u.deg).separation(
        SkyCoord(ra=ra_h * u.hourangle, dec=dec_deg * u.deg)).arcmin)

    ra_s, dec_s = coordenadas.a_montura(ra_h, dec_deg)
    try:
        montura.ejecutar(lambda tel: tel.SyncToCoordinates(ra_s, dec_s), timeout=20)
    except ErrorHardware as e:
        return {"ok": False, "mensaje": _("Error al sincronizar: {e}", e=e)}
    _montura_sincronizada["si"] = True
    ra_str, dec_str = formatear_ra_dec(ra_h, dec_deg)
    voz.decir(ngettext("Telescopio sincronizado. Se equivocaba {n} minuto de arco",
                       "Telescopio sincronizado. Se equivocaba {n} minutos de arco", round(error)))
    humor.decir("sincronizado")
    log.info("Sincronizado con la foto de prueba: RA %s DEC %s (error previo %.1f')", ra_str, dec_str, error)
    return {"ok": True, "mensaje": _("Sincronizado con la foto: RA {ra}, DEC {dec}. La montura se equivocaba {error}′.",
                                     ra=ra_str, dec=dec_str, error=fmt_num(error, 1)),
            "ra": ra_h, "dec": dec_deg, "error_arcmin": round(error, 2)}


@app.route('/sincronizar-foto', methods=['POST'])
def sincronizar_foto():
    resultado = sincronizar_con_ultima_foto()
    return jsonify(resultado), (200 if resultado["ok"] else 409)


def _wcs_ultima_foto():
    """
    WCS de la última foto de prueba. Reutiliza la solución de ASTAP si ya se
    resolvió esta misma foto (p. ej. al sincronizar); si no, la resuelve.
    Devuelve (wcs, ancho, alto) o un texto con el motivo del fallo.
    """
    import anotaciones
    with fits.open(RUTA_IMAGEN) as hdul:
        alto, ancho = hdul[0].data.shape[-2:]
    res = None
    if os.path.exists(RUTA_INI) and os.path.getmtime(RUTA_INI) >= os.path.getmtime(RUTA_IMAGEN):
        res = anotaciones.wcs_desde_ini(RUTA_INI)
    if res is None:
        ruta_mono = os.path.splitext(RUTA_IMAGEN)[0] + "_mono.fits"
        generar_fits_monocromo_para_platesolve(RUTA_IMAGEN, ruta_mono)
        if not ejecutar_astap(ruta_mono):
            return _("ASTAP no respondió a tiempo.")
        res = anotaciones.wcs_desde_ini(RUTA_INI)
    if res is None:
        return _("ASTAP no ha podido resolver la foto (¿pocas estrellas, desenfoque, nubes?).")
    return res[0], ancho, alto


def apuntar_a_punto_de_la_foto(fx, fy):
    """
    Centra el telescopio en el punto (fx, fy) de la última foto de prueba, dado
    como fracción del ancho y del alto (0,5, 0,5 es el centro). Resuelve la
    foto con ASTAP, convierte el píxel a RA/DEC, sincroniza la montura con el
    centro real de la foto y mueve al punto elegido. Devuelve un dict con ok y
    mensaje (y, si fue bien, las coordenadas y la distancia recorrida).
    """
    if not os.path.exists(RUTA_IMAGEN):
        return {"ok": False, "mensaje": _("No hay ninguna foto; haz una foto primero.")}
    if bucle.activo and not bucle.pausado:
        return {"ok": False, "mensaje": _("El apilado está capturando; páusalo antes de mover el telescopio.")}
    if centrado.trabajo_centrado.en_curso:
        return {"ok": False, "mensaje": _("Hay un centrado automático en marcha; espera a que termine.")}
    res = _wcs_ultima_foto()
    if isinstance(res, str):
        return {"ok": False, "mensaje": res}
    wcs, ancho, alto = res
    # El toque viene sobre la foto como se ve (con el giro de Cámara): a la imagen del FITS
    fx, fy = giro_camara.original(fx, fy, ancho, alto, (_foto_en_pantalla() or {}).get("encuadre"))
    # Fracción de la imagen -> píxel (origen 0 en la esquina superior izquierda,
    # como el JPG de la web, que es la misma imagen reducida)
    px, py = fx * ancho - 0.5, fy * alto - 0.5
    cx, cy = (ancho - 1) / 2.0, (alto - 1) / 2.0
    try:
        ra_obj, dec_obj = (float(v) for v in wcs.all_pix2world([[px, py]], 0)[0])
        ra_cen, dec_cen = (float(v) for v in wcs.all_pix2world([[cx, cy]], 0)[0])
    except Exception as e:
        return {"ok": False, "mensaje": _("No se pudo convertir el punto a coordenadas: {e}", e=e)}
    if not all(np.isfinite([ra_obj, dec_obj, ra_cen, dec_cen])):
        return {"ok": False, "mensaje": _("El punto elegido cae fuera de la proyección de la foto.")}
    ra_obj_h, ra_cen_h = ra_obj / 15.0, ra_cen / 15.0
    if calcular_altitud(ra_obj_h, dec_obj) < float(ALTURA_MINIMA):
        return {"ok": False, "mensaje": _("El punto elegido está por debajo de la altura mínima; no se mueve el telescopio.")}
    salto = float(SkyCoord(ra=ra_cen * u.deg, dec=dec_cen * u.deg).separation(
        SkyCoord(ra=ra_obj * u.deg, dec=dec_obj * u.deg)).arcmin)

    # Como en la primera vuelta del centrado automático: Sync con el centro real
    # de la foto y Slew al punto elegido; así el movimiento es exacto aunque la
    # montura estuviera desalineada.
    ra_sync, dec_sync = coordenadas.a_montura(ra_cen_h, dec_cen)
    ra_dest, dec_dest = coordenadas.a_montura(ra_obj_h, dec_obj)

    def _mover(tel):
        tel.SyncToCoordinates(ra_sync, dec_sync)
        _montura_sincronizada["si"] = True
        tel.Tracking = True
        if getattr(tel, "CanSlewAsync", False):
            tel.SlewToCoordinatesAsync(ra_dest, dec_dest)
        else:
            tel.SlewToCoordinates(ra_dest, dec_dest)
        inicio = time.time()
        time.sleep(0.5)
        while tel.Slewing:
            if time.time() - inicio > 120:
                raise ErrorHardware(_("La montura no terminó el movimiento en 120 s"))
            time.sleep(0.5)

    try:
        montura.ejecutar(_mover, timeout=150)
    except ErrorHardware as e:
        return {"ok": False, "mensaje": _("Error al mover el telescopio: {e}", e=e)}
    time.sleep(asentamiento_montura())   # asentamiento antes de la siguiente foto
    ra_str, dec_str = formatear_ra_dec(ra_obj_h, dec_obj)
    log.info("Apuntado al punto (%.3f, %.3f) de la foto de prueba: RA %s DEC %s (salto %.1f')", fx, fy, ra_str, dec_str, salto)
    voz.decir(_("Telescopio centrado en el punto elegido"))
    return {"ok": True, "mensaje": _("Telescopio centrado en RA {ra}, DEC {dec} (se ha movido {salto}′).",
                                     ra=ra_str, dec=dec_str, salto=fmt_num(salto, 1)),
            "ra": ra_obj_h, "dec": dec_obj, "salto_arcmin": round(salto, 2)}


@app.route('/apuntar-foto', methods=['POST'])
def apuntar_foto():
    """Centra el telescopio en el punto de la última foto de prueba que marcó el usuario ({x, y} en 0–1)."""
    datos = request.get_json(silent=True) or {}
    try:
        fx, fy = float(datos.get("x")), float(datos.get("y"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "mensaje": _("Punto no válido.")}), 400
    if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
        return jsonify({"ok": False, "mensaje": _("El punto tiene que estar dentro de la foto.")}), 400
    resultado = apuntar_a_punto_de_la_foto(fx, fy)
    return jsonify(resultado), (200 if resultado["ok"] else 409)


# ───────────────────────── Apunta aquí sin plate solving (modo día) ─────────────────────────
def _foto_en_pantalla():
    """La foto que enseña ahora Cámara (foto_actual.py); tras reiniciar, la de static/captura.fits."""
    f = foto_actual.actual()
    if f is None and os.path.exists(RUTA_IMAGEN):
        f = foto_actual.desde_fits(RUTA_IMAGEN)
        if f is not None and not f.get("instante"):
            f["instante"] = os.path.getmtime(RUTA_IMAGEN)
        if f is not None:
            f["encuadre"] = giro_camara.leer()      # el JPG que quedó en disco se hizo con el giro de config.ini
    if f is not None and not f.get("encuadre"):
        f["encuadre"] = dict(giro_camara.SIN_GIRO)
    return f


def _revelar_captura_en_disco():
    """La foto de static/captura.fits revelada otra vez como la enseña Cámara, sin girar; None si no hay."""
    f = foto_actual.desde_fits(RUTA_IMAGEN) if os.path.exists(RUTA_IMAGEN) else None
    if f is None:
        return None
    with fits.open(RUTA_IMAGEN) as hdul:
        datos = np.asarray(hdul[0].data)
        patron = str(hdul[0].header.get("BAYERPAT") or "").strip().upper()
    if f["modo"] == "dia":
        return foto_dia.revelar(foto_dia.recortar_centro(datos, f["campo"]), foto_dia.sensor_type_de_patron(patron),
                                f.get("objetivo"), balance=f.get("balance"), negro=f.get("negro"), aprender=False,
                                ev=f.get("ev") or 0.0)[0]
    return revelar_foto_noche(datos, patron)


@app.route('/camara/giro')
def camara_giro():
    """Giro y espejo con que Cámara enseña y guarda las fotos (giro_camara.py)."""
    import orientacion_camara
    return jsonify(dict(giro_camara.leer(), cenit=orientacion_camara.ultima() is not None))


@app.route('/camara/giro', methods=['POST'])
def camara_giro_guardar():
    """
    {giro, espejo}: los guarda y vuelve a girar la foto que hay en pantalla (sin repetir la
    captura). Con el modo en vivo o el continuo en marcha se ve en el fotograma siguiente.
    """
    datos = request.get_json(silent=True) or {}
    try:
        encuadre = giro_camara.guardar(float(datos.get("giro", 0) or 0), bool(datos.get("espejo")))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "mensaje": _("Giro no válido.")}), 400
    regenerada = False
    try:
        f = foto_actual.actual()
        if f is None:
            base = _revelar_captura_en_disco()          # tras reiniciar o al parar el modo en vivo
        else:
            base = f.get("sin_girar") if f.get("modo") in ("noche", "dia") else None
        if base is not None:
            guardar_jpg_web(RUTA_IMAGEN_WEB, giro_camara.aplicar(base, encuadre))
            foto_actual.actualizar(encuadre=encuadre)
            regenerada = True
    except Exception as e:
        log.exception("No se pudo volver a girar la foto de Cámara")
        return jsonify({"ok": False, "mensaje": _("Giro guardado, pero no se pudo volver a girar la foto: {e}", e=e), **encuadre}), 500
    log.info("Giro de Cámara: %g°%s", encuadre["giro"], " con espejo" if encuadre["espejo"] else "")
    return jsonify({"ok": True, "regenerada": regenerada, **encuadre})


@app.route('/camara/giro/cenit')
def camara_giro_cenit():
    """Giro y espejo que dejan la foto como se ve a simple vista (cénit arriba), con la orientación de la cámara."""
    import orientacion_camara
    orientacion = orientacion_camara.ultima()
    cenit = giro_camara.cenit_arriba(orientacion)
    if cenit is None:
        return jsonify({"ok": False, "mensaje": _("Aún no hay ningún plate solving con esta cámara: haz uno de noche "
                                                  "(centrado, alineación, apilado o sincronizar la foto) y luego se podrá calcular.")}), 409
    return jsonify({"ok": True, "giro": cenit[0] % 360.0, "espejo": cenit[1],
                    "orientacion": apuntado_teorico.describir_orientacion(orientacion)})


def _montura_ocupada():
    """Motivo por el que no se debe mover la montura ahora, o None."""
    motivo_plan = _plan_en_marcha()
    if motivo_plan:
        return motivo_plan
    if bucle.activo and not bucle.pausado:
        return _("El apilado está capturando; páusalo antes de mover el telescopio.")
    for nombre, trabajo in ((N_("centrado"), centrado.trabajo_centrado), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return _("Hay un trabajo de {nombre} en marcha; espera a que termine.", nombre=_(nombre))
    return None


def _observatorio():
    return (LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO)


_apuntado_cache = {"t": 0.0, "valor": None}


def _apuntado_para_orientacion():
    """
    Dónde apunta la montura (ICRS en grados) y su lado del pilar, para la orientación de la
    cámara con una ecuatorial (orientacion_camara.establecer_apuntado). Se guarda 5 s: el
    guiado y las páginas lo piden a menudo y la dirección cambia muy despacio.
    """
    if time.time() - _apuntado_cache["t"] < 5.0:
        return _apuntado_cache["valor"]
    valor = None
    if montura.esta_conectado():
        def _leer(tel):
            lado = None
            try:
                lado = int(tel.SideOfPier)
                lado = lado if lado in (0, 1) else None      # -1 = desconocido
            except Exception:
                pass
            return tel.RightAscension, tel.Declination, lado
        try:
            ra_m, dec_m, lado = montura.ejecutar(_leer, timeout=3, conectar=False)
            ra_i, dec_i = coordenadas.desde_montura(ra_m, dec_m)
            valor = {"ra": float(ra_i) * 15.0, "dec": float(dec_i), "lado": lado}
        except Exception as e:
            log.debug("Orientación: no se pudo leer la posición de la montura (%s)", e)
    _apuntado_cache.update(t=time.time(), valor=valor)
    return valor


def _registrar_apuntado_orientacion():
    import orientacion_camara
    orientacion_camara.establecer_apuntado(_apuntado_para_orientacion)


_registrar_apuntado_orientacion()


def mover_relativo_horizonte(du, dv):
    """
    Mueve el apuntado (du, dv) grados en el plano tangente horizontal (Δaz·cos alt,
    Δalt) desde donde está la montura: GoTo corto en AR/Dec calculado con la misma
    hora y lugar, así es un movimiento relativo aunque la montura esté mal alineada.
    Devuelve la altura de partida; lanza ErrorHardware si falla.
    """
    ra_m, dec_m = montura.ejecutar(lambda tel: (tel.RightAscension, tel.Declination), timeout=10)

    # Desplazamiento en acimut/altura desde donde apunta la montura, y de vuelta a AR/Dec
    # con la misma hora y lugar: el GoTo resultante es un movimiento relativo
    ra_i, dec_i = coordenadas.desde_montura(ra_m, dec_m)
    marco = AltAz(obstime=Time.now(), location=EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg,
                                                               height=ALTITUD_OBSERVATORIO * u.m))
    ahora = SkyCoord(ra=ra_i * u.hourangle, dec=dec_i * u.deg).transform_to(marco)
    az_d, alt_d = apuntado_teorico.mover_en_horizonte(float(ahora.az.deg), float(ahora.alt.deg), du, dv)
    destino = SkyCoord(az=az_d * u.deg, alt=alt_d * u.deg, frame=marco).icrs
    ra_dest, dec_dest = coordenadas.a_montura(float(destino.ra.hour), float(destino.dec.deg))

    def _mover(tel):
        # ASCOM exige seguimiento para un GoTo en AR/Dec; en paisaje estaba apagado y se vuelve a apagar
        seguia = bool(tel.Tracking)
        if not seguia:
            tel.Tracking = True
        try:
            if getattr(tel, "CanSlewAsync", False):
                tel.SlewToCoordinatesAsync(ra_dest, dec_dest)
            else:
                tel.SlewToCoordinates(ra_dest, dec_dest)
            inicio = time.time()
            time.sleep(0.5)
            while tel.Slewing:
                if time.time() - inicio > 120:
                    raise ErrorHardware(_("La montura no terminó el movimiento en 120 s"))
                time.sleep(0.5)
        finally:
            if not seguia:
                tel.Tracking = False

    montura.ejecutar(_mover, timeout=150)
    time.sleep(asentamiento_montura())
    return float(ahora.alt.deg)


def apuntar_sin_plate_solving(fx, fy):
    """
    Centra el telescopio en el punto (fx, fy) de la foto que se ve (fracciones 0–1)
    con la orientación y la escala de la cámara del último plate solving, sin
    resolver la foto (ver apuntado_teorico.py). Devuelve un dict con ok y mensaje.
    """
    import orientacion_camara
    ocupada = _montura_ocupada()
    if ocupada:
        return {"ok": False, "mensaje": ocupada}
    orientacion = orientacion_camara.ultima()
    try:
        du, dv = apuntado_teorico.desplazamiento(fx, fy, _foto_en_pantalla(), orientacion)
    except apuntado_teorico.SinDatos as e:
        return {"ok": False, "mensaje": str(e)}
    salto = math.hypot(du, dv) * 60.0
    if salto < 0.2:
        return {"ok": True, "mensaje": _("El punto ya está en el centro; no hace falta mover."), "salto_arcmin": 0.0, "movido": False}
    try:
        altura = mover_relativo_horizonte(du, dv)
    except ErrorHardware as e:
        return {"ok": False, "mensaje": _("Error al mover el telescopio: {e}", e=e)}
    disco.guiado.nueva_referencia()      # si se está guiando por el disco, su sitio es el nuevo
    log.info("Apuntado sin plate solving al punto (%.3f, %.3f): Δaz·cos(alt) %+.1f', Δalt %+.1f' (alt %.1f°)",
             fx, fy, du * 60, dv * 60, altura)
    voz.decir(_("Telescopio centrado en el punto elegido"))
    return {"ok": True, "movido": True, "salto_arcmin": round(salto, 2),
            "mensaje": _("Telescopio movido {salto}′ ({az}′ en acimut, {alt}′ en altura) "
                         "con la orientación de la cámara, sin plate solving.",
                         salto=fmt_num(salto, 1), az=fmt_num(abs(du) * 60, 1), alt=fmt_num(abs(dv) * 60, 1))}


@app.route('/apuntar-foto-dia', methods=['POST'])
def apuntar_foto_dia():
    """"Apunta aquí" de día: {x, y} en 0–1 sobre la foto que se ve; sin ASTAP."""
    datos = request.get_json(silent=True) or {}
    try:
        fx, fy = float(datos.get("x")), float(datos.get("y"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "mensaje": _("Punto no válido.")}), 400
    if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
        return jsonify({"ok": False, "mensaje": _("El punto tiene que estar dentro de la foto.")}), 400
    resultado = apuntar_sin_plate_solving(fx, fy)
    return jsonify(resultado), (200 if resultado["ok"] else 409)


@app.route('/apuntar-foto-dia/info')
def apuntar_foto_dia_info():
    """De dónde sale la orientación de la cámara y cuánto cielo abarca la foto que se ve (para el puntero)."""
    import orientacion_camara
    orientacion = orientacion_camara.ultima()
    if not orientacion:
        return jsonify({"ok": False, "mensaje": _("Aún no hay ningún plate solving con esta cámara: haz uno de noche "
                                                  "(centrado, alineación, apilado o sincronizar la foto) y luego funcionará también de día.")})
    salida = {"ok": True, "orientacion": apuntado_teorico.describir_orientacion(orientacion)}
    vista = _foto_en_pantalla()
    if vista and vista.get("ancho"):
        ancho, alto = apuntado_teorico.campo_visible_grados(vista, orientacion)
        salida.update({"campo_ancho_deg": round(ancho, 4), "campo_alto_deg": round(alto, 4)})
    return jsonify(salida)


# ───────────────────────── Sol y Luna: sincronizar y guiar por el disco (disco.py) ─────────────────────────
def _leer_captura():
    with fits.open(RUTA_IMAGEN) as hdul:
        return np.asarray(hdul[0].data), hdul[0].header.copy()


def _medir_disco(foto, objetivo=None):
    import orientacion_camara
    objetivo = objetivo or (foto or {}).get("objetivo")
    # Con una ecuatorial la orientación depende del instante y de la dirección: las de la foto y el astro
    instante = float((foto or {}).get("instante") or time.time())
    apuntado = None
    if objetivo in disco.RADIO_KM:
        try:
            apuntado = disco.direccion_astro(objetivo, instante, *_observatorio())
        except Exception as e:
            log.debug("Guiado por el disco: sin la dirección de %s (%s)", objetivo, e)
    orientacion = orientacion_camara.ultima(instante=instante, apuntado=apuntado)
    if orientacion is None:
        raise disco.SinDisco(_("Todavía no se conoce la orientación de la cámara: hace falta un plate solving de noche."))
    return disco.localizar(foto, orientacion, objetivo, _observatorio(), leer_fits=_leer_captura)


def sincronizar_con_disco(centrar=False):
    """
    Sincroniza la montura con el Sol o la Luna de la foto que se ve: el centro de la foto
    apunta a la posición del astro menos lo descentrado que esté el disco. Si `centrar`,
    después lleva el disco al centro con un movimiento corto.
    """
    f = _foto_en_pantalla()
    objetivo = (f or {}).get("objetivo")
    if objetivo not in disco.RADIO_KM:
        return {"ok": False, "mensaje": _("Haz antes una foto de día del Sol o de la Luna (o pon el continuo o el modo en vivo).")}
    ocupada = _montura_ocupada()
    if ocupada:
        return {"ok": False, "mensaje": ocupada}
    try:
        d = _medir_disco(f, objetivo)
        ra_c, dec_c, alt_astro = disco.centro_de_la_foto(objetivo, d, _observatorio())
        ra_m, dec_m = montura.ejecutar(lambda tel: (tel.RightAscension, tel.Declination), timeout=10)
    except disco.SinDisco as e:
        return {"ok": False, "mensaje": str(e)}
    except ErrorHardware as e:
        return {"ok": False, "mensaje": _("Montura no disponible: {e}", e=e)}
    if alt_astro < 0:
        return {"ok": False, "mensaje": (_("El Sol está bajo el horizonte según las efemérides: revisa la hora del PC y la ubicación.")
                                         if objetivo == "sol" else
                                         _("La Luna está bajo el horizonte según las efemérides: revisa la hora del PC y la ubicación."))}
    ra_i, dec_i = coordenadas.desde_montura(ra_m, dec_m)
    error = float(SkyCoord(ra=ra_i * u.hourangle, dec=dec_i * u.deg).separation(
        SkyCoord(ra=ra_c * u.hourangle, dec=dec_c * u.deg)).arcmin)
    ra_s, dec_s = coordenadas.a_montura(ra_c, dec_c)

    def _sincronizar(tel):
        # Primero se borra el modelo de apuntado de sesiones anteriores (ClearSyncTo): si no, SynScan Pro
        # pregunta en su ventana del mini PC qué hacer con la muestra nueva («Add to existing model...»)
        # y, sin nadie que conteste allí, el Sync se queda sin aplicar (visto el 17-oct-2026)
        if _es_synscan(_dispositivos()["driver_telescopio"]):
            limpiar_sincronizaciones(tel)
        tel.SyncToCoordinates(ra_s, dec_s)
        _montura_sincronizada["si"] = True
        time.sleep(0.5)
        return tel.RightAscension, tel.Declination

    try:
        ra_t, dec_t = montura.ejecutar(_sincronizar, timeout=30)
    except ErrorHardware as e:
        return {"ok": False, "mensaje": _("La montura no ha aceptado la sincronización: {e}", e=e)}
    # Comprobar que la montura se ha quedado con la posición nueva (si una app intermedia
    # la ignora o la deja pendiente de confirmar, aquí se ve)
    residuo = float(SkyCoord(ra=ra_t * u.hourangle, dec=dec_t * u.deg).separation(
        SkyCoord(ra=ra_s * u.hourangle, dec=dec_s * u.deg)).arcmin)
    if residuo > max(5.0, 0.1 * error):
        log.warning("Sincronización con el disco no aplicada: tras el Sync la montura sigue a %.1f' de la posición enviada "
                    "(se equivocaba %.1f')", residuo, error)
        return {"ok": False, "mensaje": _("La montura no ha aplicado la sincronización: sigue a {d}′ de la posición "
                                          "enviada. Si usas SynScan Pro, mira si pregunta algo en su ventana y desactiva "
                                          "«Interactively confirm SyncTo samples» en sus ajustes.", d=fmt_num(residuo, 1))}
    nombre = disco.NOMBRE[objetivo]
    log.info("Sincronizado con el disco de %s: centro de la foto AR %.4f h Dec %.3f° (disco a %.1f', ajuste %.0f %%%s); "
             "la montura se equivocaba %.1f'", nombre, ra_c, dec_c, d["desvio_arcmin"], 100 * d["ajuste"],
             ", cortado por el borde" if d["toca_borde"] else "", error)
    mensaje = (_("Montura sincronizada con el Sol: se equivocaba {error}′.", error=fmt_num(error, 1)) if objetivo == "sol" else
               _("Montura sincronizada con la Luna: se equivocaba {error}′.", error=fmt_num(error, 1)))
    if d["toca_borde"]:
        mensaje += " " + _("El disco salía cortado por el borde: la medida es algo menos precisa.")
    movido = False
    if centrar and d["desvio_arcmin"] >= 0.2:
        try:
            mover_relativo_horizonte(d["du"], d["dv"])
            movido = True
            disco.guiado.nueva_referencia()
            mensaje += " " + _("Disco centrado (estaba a {d}′).", d=fmt_num(d['desvio_arcmin'], 1))
        except ErrorHardware as e:
            mensaje += " " + _("No se pudo centrar: {e}", e=e)
    voz.decir(_("Montura sincronizada con el Sol") if objetivo == "sol" else _("Montura sincronizada con la Luna"))
    humor.decir("sincronizado")
    return {"ok": True, "mensaje": mensaje, "error_arcmin": round(error, 2), "desvio_arcmin": round(d["desvio_arcmin"], 2),
            "movido": movido}


@app.route('/disco/sincronizar', methods=['POST'])
def disco_sincronizar():
    datos = request.get_json(silent=True) or {}
    resultado = sincronizar_con_disco(centrar=bool(datos.get("centrar")))
    return jsonify(resultado), (200 if resultado["ok"] else 409)


def _pad_en_uso():
    with _pad["lock"]:
        return bool(_pad["activo"]) or time.time() - float(_pad.get("ultimo") or 0) < disco.PAUSA_PAD_S


def _umbral_guiado_disco():
    """Minutos de arco que puede apartarse el disco antes de corregir ([FotoDia] guiado_umbral_arcmin; 2′ si no está)."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    try:
        umbral = float(cfg.get("FotoDia", "guiado_umbral_arcmin", fallback=disco.UMBRAL_DEFECTO_ARCMIN))
    except ValueError:
        umbral = disco.UMBRAL_DEFECTO_ARCMIN
    return max(disco.UMBRAL_MINIMO_ARCMIN, umbral)


def _velocidad_guiado_disco():
    """°/s máximos por eje para corregir con MoveAxis ([FotoDia] guiado_velocidad_deg_s); 0 = corregir con GoTo."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    try:
        v = float(cfg.get("FotoDia", "guiado_velocidad_deg_s", fallback=correccion_ejes.VELOCIDAD_DEFECTO))
    except ValueError:
        v = correccion_ejes.VELOCIDAD_DEFECTO
    return max(0.0, min(4.0, v))


def _aplazar_guiado_disco():
    """Motivo por el que el guiado por el disco debe esperar para corregir, o None."""
    try:
        if vivo_dia.trabajo_vivo.estado().get("grabacion"):
            return _("se está grabando un vídeo")
    except Exception:
        pass
    return None


def mover_relativo_guiado(du, dv):
    """
    Corrección del guiado por el disco: (du, dv) grados en el plano tangente horizontal.
    Con MoveAxis a velocidad baja (correccion_ejes.py), porque un GoTo corto hace que la
    AZ GoTo se pase unos 25′ y vuelva (medido el 21-oct-2026). Si la montura no responde
    a MoveAxis, se hace con el GoTo de siempre.
    """
    velocidad = _velocidad_guiado_disco()
    if velocidad <= 0:
        mover_relativo_horizonte(du, dv)
        return
    lugar = EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg, height=ALTITUD_OBSERVATORIO * u.m)
    try:
        montura.ejecutar(lambda tel: correccion_ejes.corregir(tel, du, dv, lugar, velocidad_max=velocidad), timeout=90)
    except correccion_ejes.ErrorCorreccion as e:
        log.warning("Guiado por el disco: corrección por ejes fallida (%s); se corrige con GoTo", e)
        mover_relativo_horizonte(du, dv)


@app.route('/disco/guiado', methods=['POST'])
def disco_guiado():
    """{activar: bool}: mantener el disco del Sol o la Luna donde está, corrigiendo la montura."""
    datos = request.get_json(silent=True) or {}
    if not datos.get("activar"):
        disco.guiado.desactivar()
        return jsonify({"ok": True, "estado": disco.guiado.estado()})
    f = _foto_en_pantalla()
    objetivo = (f or {}).get("objetivo") or str(datos.get("objetivo") or "")
    if objetivo not in disco.RADIO_KM:
        return jsonify({"ok": False, "mensaje": _("El guiado es para el Sol o la Luna, con «Sol, Luna y paisaje» en Cámara.")}), 409
    import apuntado_teorico, orientacion_camara
    orientacion = orientacion_camara.ultima()
    if orientacion is None:
        return jsonify({"ok": False, "mensaje": _("Todavía no se conoce la orientación de la cámara: hace falta un plate solving de noche.")}), 409
    umbral = _umbral_guiado_disco()

    def mover(du, dv):
        ocupada = _montura_ocupada()
        if ocupada:
            raise ErrorHardware(ocupada)
        mover_relativo_guiado(du, dv)
    try:
        disco.guiado.activar(objetivo, _foto_en_pantalla, lambda foto: _medir_disco(foto, objetivo), mover, _pad_en_uso,
                             umbral_arcmin=umbral, aplazar=_aplazar_guiado_disco)
    except RuntimeError as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    log.info("Guiado por el disco de %s activado (corrige a partir de %.1f')", disco.NOMBRE[objetivo], umbral)
    voz.decir(_("Guiado por el disco del Sol") if objetivo == "sol" else _("Guiado por el disco de la Luna"))
    return jsonify({"ok": True, "estado": disco.guiado.estado()})


@app.route('/disco/estado')
def disco_estado():
    return jsonify(disco.guiado.estado())


# ───────────────────────── Guardar la foto de Cámara en la galería ─────────────────────────
CARPETA_CRUDOS_GALERIA = os.path.join("static", "fotos", "crudos")
_lock_guardar_foto = threading.Lock()


def guardar_foto_en_galeria():
    """
    Guarda en la galería la foto que se ve en Cámara: JPG revelado a resolución
    completa (con el recorte y el color del modo día) y firmado como los apilados, y
    su FITS en bruto en static/fotos/crudos/ (aparte, para que el editor no lo tome
    por un apilado). Devuelve un dict con ok, mensaje y archivo.
    """
    f = _foto_en_pantalla()
    if f is None:
        return {"ok": False, "mensaje": _("No hay ninguna foto que guardar; haz una foto primero.")}
    fecha = datetime.fromtimestamp(f.get("instante") or time.time())
    if f["modo"] in ("dia", "vivo"):
        objeto = foto_dia.OBJETIVOS.get(f.get("objetivo") or "", {}).get("nombre", "Foto de día")
        objeto = objeto[:1].upper() + objeto[1:]
    else:
        objeto = apilado.nombre_objeto_goto()
    base = f"{editor_fotos.nombre_archivo_objeto(objeto)}_{fecha:%Y%m%d_%H%M%S}"
    ruta_jpg = os.path.join("static", "fotos", base + ".jpg")
    ruta_crudo = os.path.join(CARPETA_CRUDOS_GALERIA, base + ".fits")
    if os.path.exists(ruta_jpg):
        return {"ok": True, "mensaje": _("Esta foto ya estaba en la galería ({archivo}).", archivo=base + ".jpg"), "archivo": base + ".jpg"}
    os.makedirs(CARPETA_CRUDOS_GALERIA, exist_ok=True)

    exposicion = f.get("exposicion")
    if f["modo"] == "vivo":
        # Fotograma del modo en vivo: ya revelado a la resolución de la vista, sin FITS
        imagen = giro_camara.aplicar(f["imagen"], f["encuadre"]).copy()
        ruta_crudo = None
    elif f["modo"] == "dia":
        frame, prep = f.get("frame"), f.get("prep") or {}
        if frame is None:                      # foto suelta (o tras reiniciar): está en static/captura.fits
            with fits.open(RUTA_IMAGEN) as hdul:
                frame = np.asarray(hdul[0].data)
                patron = str(hdul[0].header.get("BAYERPAT") or "")
                exposicion = exposicion or hdul[0].header.get("EXPTIME")
            sensor_type = prep.get("sensor_type", foto_dia.sensor_type_de_patron(patron))
            import shutil
            shutil.copy(RUTA_IMAGEN, ruta_crudo)
        else:
            sensor_type = prep["sensor_type"]
            foto_dia.guardar_fits(frame, exposicion or 0, prep, f["binning"], ruta_crudo,
                                  extra=foto_dia.cabecera_revelado(f.get("objetivo"), f["campo"],
                                                                   {"negro": f.get("negro") or 0, "balance": f.get("balance")},
                                                                   f.get("instante")))
        imagen, __ = foto_dia.revelar(foto_dia.recortar_centro(frame, f["campo"]), sensor_type, f.get("objetivo"),
                                     balance=f.get("balance"), negro=f.get("negro"), aprender=False, ev=f.get("ev") or 0.0)
        imagen = giro_camara.aplicar(imagen, f["encuadre"])
    else:
        # Foto de noche: se revela en segundo plano con el procesado y el preset del apilado
        # (procesado.py a resolución completa, como el JPG de la galería de Apilado). Tarda
        # de medio minuto a unos minutos según el PC; la web sigue el progreso por
        # /foto/guardar-galeria/estado. Si ese procesado falla, se guarda con el revelado
        # rápido (STF) para que la foto no se pierda.
        if GUARDADO_FOTO["en_curso"]:
            return {"ok": False, "mensaje": _("Ya se está guardando una foto; espera a que termine.")}
        with fits.open(RUTA_IMAGEN) as hdul:
            datos_fits = np.asarray(hdul[0].data)
            patron = str(hdul[0].header.get("BAYERPAT") or "").strip().upper()
            exposicion = exposicion or hdul[0].header.get("EXPTIME") or hdul[0].header.get("EXPOSURE")
        imagen = None
        import shutil
        shutil.copy(RUTA_IMAGEN, ruta_crudo)

    meta = apilado.metadatos_firma(None, ruta_crudo, 1, float(exposicion or 0))
    meta.update({"objeto": objeto, "fecha": fecha})
    if f["modo"] in ("dia", "vivo"):
        # Sol, Luna o paisaje: el tipo sale del objetivo del modo día, no del GoTo. El giro de Cámara
        # con que se hizo el JPG se anota para poder volver del crudo al JPG (manchas_solares.py)
        meta["tipo"] = catalogo_offline.categoria_objeto(objeto)
        meta["giro"] = f.get("encuadre") or giro_camara.leer()

    if imagen is not None:
        _firmar_y_guardar_en_galeria(imagen, ruta_jpg, meta, base)
        return {"ok": True, "mensaje": _("Guardada en la galería como {archivo}", archivo=base + ".jpg"), "archivo": base + ".jpg"}
    return _revelar_noche_en_galeria(datos_fits, patron, ruta_jpg, meta, base, f["encuadre"])


def _firmar_y_guardar_en_galeria(imagen, ruta_jpg, meta, base):
    if meta["activa"]:
        imagen = firma.firmar(imagen, meta)
    cv2.imwrite(ruta_jpg, imagen, [cv2.IMWRITE_JPEG_QUALITY, 92])
    meta["firmada"] = bool(meta["activa"])
    firma.guardar_meta(ruta_jpg, meta)
    log.info("Foto guardada en la galería: %s", base)
    voz.decir(_("Foto guardada en la galería"))
    humor.decir("foto_guardada")


def _revelar_noche_en_galeria(datos_fits, patron, ruta_jpg, meta, base, encuadre=None):
    """
    Revela una foto de noche (FITS en bruto) en segundo plano con el procesado y el
    preset del apilado (procesado.py a resolución completa), la firma y la guarda en
    la galería. Tarda de medio minuto a unos minutos según el PC; la web sigue el
    progreso por /foto/guardar-galeria/estado. Si ese procesado falla, se guarda con
    el revelado rápido (STF) para que la foto no se pierda.
    """
    if GUARDADO_FOTO["en_curso"]:
        return {"ok": False, "mensaje": _("Ya se está guardando una foto; espera a que termine.")}
    GUARDADO_FOTO.update({"en_curso": True, "ok": None, "archivo": base + ".jpg",
                          "mensaje": _("Revelando con el procesado del apilado...")})

    def _avisar(subfase, fraccion):
        GUARDADO_FOTO["mensaje"] = f"{_(FASES_REVELADO.get(subfase, subfase))}... {int(fraccion * 100)} %"

    def _fondo():
        aviso = False
        try:
            try:
                imagen = revelar_foto_noche_apilado(datos_fits, patron, escala=1.0, progreso=_avisar, encuadre=encuadre)
            except Exception:
                log.exception("Falló el procesado del apilado sobre la foto; se guarda con el revelado rápido")
                imagen = giro_camara.aplicar(revelar_foto_noche(datos_fits, patron), encuadre or giro_camara.SIN_GIRO)
                aviso = True
            _firmar_y_guardar_en_galeria(imagen, ruta_jpg, meta, base)
            GUARDADO_FOTO.update({"ok": True, "mensaje": (
                _("Guardada en la galería como {archivo} (falló el procesado del apilado; guardada con el revelado rápido)",
                  archivo=base + ".jpg") if aviso else _("Guardada en la galería como {archivo}", archivo=base + ".jpg"))})
        except Exception as e:
            log.exception("Error guardando la foto en la galería")
            GUARDADO_FOTO.update({"ok": False, "mensaje": _("Error al guardar: {e}", e=e)})
        finally:
            GUARDADO_FOTO["en_curso"] = False

    threading.Thread(target=_fondo, name="guardar-foto-galeria", daemon=True).start()
    return {"ok": True, "en_curso": True, "mensaje": GUARDADO_FOTO["mensaje"], "archivo": base + ".jpg"}


# Guardado en la galería de la foto de noche de Cámara (segundo plano) y revelado
# "como el apilado" de la foto en pantalla: la web sigue los dos por sus rutas /estado
GUARDADO_FOTO = {"en_curso": False, "ok": None, "mensaje": "", "archivo": ""}
REVELADO_FOTO = {"en_curso": False, "ok": None, "mensaje": "", "version": 0}
RUTA_IMAGEN_REVELADA = os.path.splitext(RUTA_IMAGEN)[0] + "_apilado.jpg"


@app.route('/foto/guardar-galeria', methods=['POST'])
def foto_guardar_galeria():
    if not _lock_guardar_foto.acquire(blocking=False):
        return jsonify({"ok": False, "mensaje": _("Ya se está guardando una foto; espera un momento.")}), 409
    try:
        resultado = guardar_foto_en_galeria()
    except Exception as e:
        log.exception("Error guardando la foto de Cámara en la galería")
        resultado = {"ok": False, "mensaje": _("Error al guardar: {e}", e=e)}
    finally:
        _lock_guardar_foto.release()
    return jsonify(resultado), (200 if resultado["ok"] else 409)


@app.route('/foto/guardar-galeria/estado')
def foto_guardar_galeria_estado():
    return jsonify(GUARDADO_FOTO)


@app.route('/foto/revelar-apilado', methods=['POST'])
def foto_revelar_apilado():
    """
    Vuelve a revelar la foto de noche que se ve en Cámara con el procesado y el preset de
    Apilado, a la escala de la vista previa del apilado, y la deja en captura_apilado.jpg
    (/imagen-revelada). El revelado rápido de captura.jpg no se toca: la web alterna entre
    los dos y la foto siguiente vuelve al rápido.
    """
    f = _foto_en_pantalla()
    if f is None or f.get("modo") != "noche" or not os.path.exists(RUTA_IMAGEN):
        return jsonify({"ok": False, "mensaje": _("Solo para fotos de noche; haz una foto primero.")}), 409
    if REVELADO_FOTO["en_curso"]:
        return jsonify({"ok": False, "mensaje": _("Ya se está revelando; espera a que termine.")}), 409
    REVELADO_FOTO.update({"en_curso": True, "ok": None, "mensaje": _("Leyendo la foto...")})
    encuadre = f["encuadre"]

    def _avisar(subfase, fraccion):
        REVELADO_FOTO["mensaje"] = f"{_(FASES_REVELADO.get(subfase, subfase))}... {int(fraccion * 100)} %"

    def _fondo():
        inicio = time.time()
        try:
            with fits.open(RUTA_IMAGEN) as hdul:
                datos_fits = np.asarray(hdul[0].data)
                patron = str(hdul[0].header.get("BAYERPAT") or "").strip().upper()
            imagen = revelar_foto_noche_apilado(datos_fits, patron, escala=_escala_revelado_vista(), progreso=_avisar,
                                                encuadre=encuadre)
            guardar_jpg_web(RUTA_IMAGEN_REVELADA, imagen)
            REVELADO_FOTO.update({"ok": True, "version": REVELADO_FOTO["version"] + 1,
                                  "mensaje": _("Revelada como el apilado en {s} s", s=round(time.time() - inicio))})
        except Exception as e:
            log.exception("Error revelando la foto de Cámara como el apilado")
            REVELADO_FOTO.update({"ok": False, "mensaje": _("Error al revelar: {e}", e=e)})
        finally:
            REVELADO_FOTO["en_curso"] = False

    threading.Thread(target=_fondo, name="revelar-foto-apilado", daemon=True).start()
    return jsonify({"ok": True, "en_curso": True, "mensaje": REVELADO_FOTO["mensaje"]})


@app.route('/foto/revelar-apilado/estado')
def foto_revelar_apilado_estado():
    return jsonify(REVELADO_FOTO)


@app.route('/imagen-revelada')
def imagen_revelada():
    if not os.path.exists(RUTA_IMAGEN_REVELADA):
        return send_file("static/esperando.png", mimetype="image/png")
    response = send_file(RUTA_IMAGEN_REVELADA, mimetype='image/jpeg')
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response

# Ruta para resolver plate solve con ASTAP
@app.route('/platesolve')
def platesolve():
    if not os.path.exists(RUTA_IMAGEN):
        mensaje_error = _("⚠️ Error: No se encontró la imagen <b>{ruta}</b>.", ruta=RUTA_IMAGEN)
        return render_template('platesolve.html', resultado=mensaje_error, mostrar_volver=True)


    try:
        RUTA_IMAGEN_MONO = os.path.splitext(RUTA_IMAGEN)[0] + "_mono.fits"
        generar_fits_monocromo_para_platesolve(RUTA_IMAGEN, RUTA_IMAGEN_MONO)

        if not ejecutar_astap(RUTA_IMAGEN_MONO):
            return render_template('platesolve.html', resultado=_("⏱️ ASTAP no respondió a tiempo."), mostrar_volver=True)

        coordenadas = extraer_coordenadas_ini(RUTA_INI)
        if coordenadas is None:
            print("⚠️ ASTAP falló. Intentando resolver con Astrometry.net...")
            #coordenadas = platesolve_astrometry(RUTA_IMAGEN_MONO)
            if coordenadas is None:
                return render_template('platesolve.html', resultado=_("❌ ASTAP y Astrometry.net no pudieron resolver la imagen."), mostrar_volver=True)

        ra_resuelto, dec_resuelto = coordenadas

        # Convertir RA a horas, minutos y segundos
        horas = int(ra_resuelto / 15)
        minutos = int((ra_resuelto / 15 - horas) * 60)
        segundos = ((ra_resuelto / 15 - horas) * 60 - minutos) * 60

        # Convertir DEC a grados, minutos y segundos
        grados = int(dec_resuelto)
        minutos_dec = int(abs(dec_resuelto - grados) * 60)
        segundos_dec = (abs(dec_resuelto - grados) * 60 - minutos_dec) * 60

        resultado_html = (_("✅ Plate Solve completado. Coordenadas resueltas:") + " <br>\n"
                          f"        RA: {horas}h {minutos}m {segundos:.2f}s <br>\n"
                          f"        DEC: {grados}° {minutos_dec}' {segundos_dec:.2f}\"")

        return render_template('platesolve.html', resultado=resultado_html, mostrar_volver=True)

    except Exception as e:
        return str(e)

def platesolve_astrometry(ruta_imagen):
    try:
        from client import Client, RequestError  # Asegúrate de que client.py está en el mismo directorio

        api_key = secretos.obtener("astrometry_api_key")
        if not api_key:
            raise Exception("API Key no configurada en config.ini")

        client = Client()
        client.login(api_key)

        print(f"📤 Subiendo imagen a Astrometry.net: {ruta_imagen}")
        respuesta = client.upload(ruta_imagen)

        subid = respuesta.get("subid")
        if not subid:
            print("❌ No se obtuvo subid en la respuesta")
            return None

        # Esperar a que se cree el job
        print(f"⌛ Esperando a que se cree job para subid={subid}")
        job_id = None
        for __ in range(60):  # 60 intentos máx (5 min)
            estado = client.sub_status(subid, justdict=True)
            jobs = estado.get("jobs", [])
            for j in jobs:
                if j is not None:
                    job_id = j
                    break
            if job_id:
                print(f"✅ Job creado: {job_id}")
                break
            time.sleep(5)

        if not job_id:
            print("❌ No se creó ningún job")
            return None

        # Esperar resolución del job
        for __ in range(60):
            resultado = client.job_status(job_id, justdict=True)
            if resultado.get("status") == "success":
                calibration = client.send_request(f"jobs/{job_id}/calibration")
                ra = calibration.get("ra")
                dec = calibration.get("dec")
                print(f"✅ Resolución exitosa: RA={ra}, DEC={dec}")
                return float(ra), float(dec)
            elif resultado.get("status") == "failure":
                print("❌ Resolución fallida")
                return None
            time.sleep(5)

        print("❌ Tiempo de espera agotado para resolución")
        return None

    except RequestError as e:
        print(f"❌ Error en Astrometry.net: {e}")
        return None
    except Exception as e:
        print(f"⚠️ Error general en platesolve_astrometry: {e}")
        return None


# Ruta para sincronizar y recentrar el telescopio
@app.route('/corregir-posicion')
def corregir_posicion():
    try:
        ra_inicial, dec_inicial = montura.ejecutar(
            lambda tel: (tel.RightAscension, tel.Declination), timeout=10)
    except ErrorHardware as e:
        return render_template('corregir_posicion.html', resultado=_("❌ Error: {e}", e=e), mostrar_volver=True)

    if not os.path.exists(RUTA_IMAGEN):
        return render_template('corregir_posicion.html', resultado=_("⚠️ No hay ninguna imagen capturada que resolver."), mostrar_volver=True)

    RUTA_IMAGEN_MONO = os.path.splitext(RUTA_IMAGEN)[0] + "_mono.fits"
    generar_fits_monocromo_para_platesolve(RUTA_IMAGEN, RUTA_IMAGEN_MONO)

    if not ejecutar_astap(RUTA_IMAGEN_MONO):
        return render_template('corregir_posicion.html', resultado=_("⏱️ ASTAP no respondió a tiempo."), mostrar_volver=True)

    coords_res = extraer_coordenadas_ini(RUTA_INI)   # (no llamar 'coordenadas': es el módulo)
    if coords_res is None:
        print("⚠️ ASTAP falló. Intentando con Astrometry.net...")
        coords_res = platesolve_astrometry(RUTA_IMAGEN_MONO)

        if coords_res is None:
            return render_template('corregir_posicion.html', resultado=_("❌ ASTAP y Astrometry.net no pudieron resolver la imagen."), mostrar_volver=True)


    ra_resuelto, dec_resuelto = coords_res
    ra_resuelto = float(ra_resuelto) / 15.0  # Convertimos RA de grados a horas

    altitud = calcular_altitud(ra_resuelto, dec_resuelto)

    if altitud < int(ALTURA_MINIMA):
        return render_template('corregir_posicion.html', resultado=_("⚠️ Advertencia: El objeto está por debajo de altura mínima. Proceso cancelado."), mostrar_volver=True)

    def _sincronizar(tel):
        # ra_resuelto/dec_resuelto vienen del plate solving (J2000);
        # ra_inicial/dec_inicial se leyeron de la montura (ya en su sistema)
        ra_s, dec_s = coordenadas.a_montura(ra_resuelto, dec_resuelto)
        tel.SyncToCoordinates(ra_s, dec_s)
        tel.SlewToCoordinates(ra_inicial, dec_inicial)

    try:
        montura.ejecutar(_sincronizar, timeout=120)
    except ErrorHardware as e:
        return render_template('corregir_posicion.html', resultado=_("❌ Error al sincronizar: {e}", e=e), mostrar_volver=True)

    resultado_html = _("✅ Telescopio sincronizado y recentrado a su posición original.")
    return render_template('corregir_posicion.html', resultado=resultado_html, mostrar_volver=True)


# 🚀 Centrado automático en bucle cerrado (ver centrado.py)
@app.route('/modo-automatico')
def modo_automatico():
    """Página que lanza el centrado y muestra el progreso (menú principal)."""
    return render_template('modo_automatico.html', mostrar_volver=True)


@app.route('/centrado/iniciar', methods=["POST"])
def centrado_iniciar():
    """
    Arranca el centrado en segundo plano. Objetivo: el último GOTO; si no hay,
    la posición que la montura dice tener ahora mismo.
    """
    if ULTIMO_GOTO:
        ra, dec, objeto, origen = ULTIMO_GOTO["ra"], ULTIMO_GOTO["dec"], ULTIMO_GOTO.get("objeto", ""), "goto"
    else:
        try:
            ra, dec = coordenadas.desde_montura(
                *montura.ejecutar(lambda tel: (tel.RightAscension, tel.Declination), timeout=10))
        except ErrorHardware as e:
            return jsonify({"ok": False, "error": _("No hay GOTO previo y no se pudo leer la montura: {e}", e=e)}), 409
        objeto, origen = _("posición actual de la montura"), "montura"
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes de centrar")}), 409
    try:
        centrado.trabajo_centrado.iniciar(
            camara, montura, ra, dec, objeto=objeto,
            calcular_altitud=calcular_altitud, altura_minima=float(ALTURA_MINIMA))
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "objeto": objeto, "origen": origen})


# ─────────────────────────────────────────────────────────────────────────────
#  Recorrido por constelación (portado de la versión de junio; ver recorridos.py)
# ─────────────────────────────────────────────────────────────────────────────

@app.route('/constelacion')
def vista_constelacion():
    return render_template("constelacion.html", mostrar_volver=True)


@app.route('/recorrido-constelacion', methods=['POST'])
def recorrido_constelacion():
    raw = request.form.get('nombre', '').strip()
    if not raw:
        return jsonify({'error': _('❌ Falta el nombre de la constelación.')}), 400
    try:
        descripcion, estrellas = recorridos.recorrido_constelacion(raw, reemplazar_numeros_en_texto)
    except RuntimeError as e:
        return jsonify({'error': f"⚠️ {e}"}), 404
    except Exception as e:
        log.exception("Error preparando el recorrido de %s", raw)
        return jsonify({'error': _("❌ Error al consultar SIMBAD: {e}", e=e)}), 500
    return jsonify({'descripcion': descripcion, 'estrellas': estrellas})


def _config_recorrido():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    r = cfg["Recorrido"] if "Recorrido" in cfg else {}
    return {"centrar": str(r.get("centrar", "false")).lower() == "true",
            "espera_centrado_s": int(r.get("espera_centrado_s", 120))}


def goto_sincrono(nombre, ra, dec, fuente, centrar=True, cancelar=None, info=None, al_centrar=None,
                  espera_centrado_s=None):
    """
    GoTo que ESPERA a que la montura llegue y, si se pide, centra por plate solving y
    espera a que el centrado termine. Lo usan el recorrido por constelación y el plan
    de la noche (el GoTo de la página GoTo es asíncrono: responde al momento).
    Devuelve {"ok": False, "motivo": ...} si no se movió, o
    {"ok": True, "centrado": resultado del centrado (o None si no se centró), "detalle": texto}.
    `cancelar` (threading.Event) aborta el movimiento y el centrado; `al_centrar()` se
    llama cuando empieza el centrado (para que el plan cambie de fase).
    """
    ra, dec = float(ra), float(dec)
    if calcular_altitud(ra=ra, dec=dec) < float(ALTURA_MINIMA):
        return {"ok": False, "motivo": _("por debajo de la altura mínima"), "bajo_altura_minima": True}
    turno = centrado.trabajo_centrado.nuevo_goto()      # anula el centrado pendiente de un GoTo anterior
    ULTIMO_GOTO.clear()
    ULTIMO_GOTO.update({"ra": ra, "dec": dec, "objeto": nombre, "fuente": fuente,
                        "hora": datetime.now().isoformat(timespec="seconds")})
    guardar_info_goto(nombre, info, ra, dec, fuente)
    voz.decir(_("Moviendo el telescopio a {nombre}", nombre=nombre))
    humor.decir("goto_inicio")

    try:
        mover_montura_y_esperar(ra, dec, cancelar)
    except ErrorHardware as e:
        voz.decir(_("La montura no ha aceptado el movimiento"))
        humor.decir("goto_rechazado")
        try:
            altitud = calcular_altitud(ra=ra, dec=dec)
        except Exception:
            altitud = None
        return {"ok": False, "motivo": _("error de montura: {e}", e=motivo_goto_fallido(e, altitud))}
    if not centrar:
        return {"ok": True, "centrado": None, "detalle": ""}
    if es_de_dia():
        return {"ok": True, "centrado": None, "detalle": _("de día no hay centrado (sin estrellas que resolver)")}
    time.sleep(asentamiento_montura())
    return dict({"ok": True}, **centrar_y_esperar(nombre, ra, dec, cancelar=cancelar, al_centrar=al_centrar,
                                                  espera_centrado_s=espera_centrado_s, turno=turno))


def mover_montura_y_esperar(ra, dec, cancelar=None):
    """
    GoTo a (ra, dec) J2000 que espera a que la montura llegue, sin centrar ni tocar ULTIMO_GOTO ni
    la ficha del objeto (el reenfoque va y vuelve de una estrella sin cambiar el objeto del
    apilado). Lanza ErrorHardware si no se mueve, no llega o se cancela.
    """
    ra, dec = float(ra), float(dec)

    def _mover(tel):
        _desaparcar_si_hace_falta(tel)      # el plan, el mosaico y el recorrido también, no solo /goto
        tel.Tracking = True
        ra_m, dec_m = coordenadas.a_montura(ra, dec)
        if getattr(tel, "CanSlewAsync", False):
            tel.SlewToCoordinatesAsync(ra_m, dec_m)
        else:
            tel.SlewToCoordinates(ra_m, dec_m)
        inicio = time.time()
        time.sleep(0.5)
        while tel.Slewing:
            if cancelar is not None and cancelar.is_set():
                try:
                    tel.AbortSlew()
                except Exception:
                    pass
                raise ErrorHardware(_("movimiento cancelado"))
            if time.time() - inicio > 180:
                raise ErrorHardware(_("La montura no terminó el movimiento en 180 s"))
            time.sleep(0.5)
        comprobar_que_llego(tel, ra_m, dec_m)

    montura.ejecutar(_mover, timeout=200)


def centrar_y_esperar(nombre, ra, dec, cancelar=None, al_centrar=None, espera_centrado_s=None, turno=None):
    """
    Centra en (ra, dec) con plate solving y espera a que acabe. Devuelve {"centrado": resultado
    ("centrado", "error", "cancelado"...), "detalle": texto}. `turno`: el del GoTo que lo pide
    (centrado.nuevo_goto); si entretanto ha habido otro GoTo, no se centra.
    """
    if turno is not None:
        # El centrado del GoTo anterior, ya cancelado, puede tardar un poco en soltar la cámara (ASTAP)
        centrado.trabajo_centrado.esperar_libre(turno, 60)
    # Si una exposición está acabando, esperar a que la cámara quede libre
    fin = time.time() + 30
    while camara.ocupado and time.time() < fin:
        if cancelar is not None and cancelar.is_set():
            return {"centrado": "cancelado", "detalle": _("cancelado")}
        time.sleep(0.5)
    try:
        centrado.trabajo_centrado.iniciar(camara, montura, ra, dec, objeto=nombre,
                                          calcular_altitud=calcular_altitud, altura_minima=float(ALTURA_MINIMA),
                                          turno=turno)
    except RuntimeError as e:
        return {"centrado": "error", "detalle": str(e)}
    if al_centrar:
        al_centrar()
    conf = centrado.leer_config()
    tope = espera_centrado_s or (conf["max_vueltas"] * (conf["exposicion"] + 60) + 120)
    inicio = time.time()
    while centrado.trabajo_centrado.estado()["en_curso"] and time.time() - inicio < tope:
        if cancelar is not None and cancelar.is_set():
            centrado.trabajo_centrado.cancelar()
        time.sleep(0.5)
    e = centrado.trabajo_centrado.estado()
    return {"centrado": e["resultado"] or ("error" if e["en_curso"] else ""), "detalle": e["detalle"]}


@app.route("/iniciar-recorrido", methods=["POST"])
def iniciar_recorrido():
    """Mueve el telescopio a un objeto del recorrido y espera a que llegue (opcionalmente centra)."""
    datos = request.get_json(silent=True) or {}
    estrella = datos.get("estrella", {})
    nombre, ra, dec = estrella.get("nombre"), estrella.get("ra"), estrella.get("dec")
    if not nombre or ra is None or dec is None:
        return jsonify({"error": _("❌ Datos de estrella incompletos.")})
    if bucle.activo and not bucle.pausado:
        return jsonify({"error": _("El apilado está capturando; páusalo antes del recorrido.")})
    motivo_plan = _plan_en_marcha()
    if motivo_plan:
        return jsonify({"error": motivo_plan})

    conf = _config_recorrido()
    r = goto_sincrono(nombre, ra, dec, _("Recorrido por constelación"),
                      centrar=conf["centrar"] and not camara.ocupado, espera_centrado_s=conf["espera_centrado_s"])
    if not r["ok"]:
        if r.get("bajo_altura_minima"):
            return jsonify({"skipped": True, "nombre": nombre})
        return jsonify({"error": _("❌ Error durante GOTO: {motivo}", motivo=r['motivo'])})
    if r.get("centrado") == "error":
        print(f"⚠️ Centrado omitido en el recorrido: {r.get('detalle')}")
    return jsonify({"ok": True, "nombre": nombre})


@app.route('/listar-txt-constelaciones')
def listar_txt_constelaciones():
    return jsonify(recorridos.listar_recorridos_txt())


@app.route('/leer-txt-constelacion')
def leer_txt_constelacion():
    resultado = recorridos.leer_recorrido_txt(request.args.get('file', ''))
    if resultado is None:
        return jsonify({"error": _("Fichero no encontrado")}), 404
    descripcion, lista = resultado
    return jsonify({"descripcion": descripcion, "lista": lista})


@app.route('/alineacion')
def vista_alineacion():
    return render_template('alineacion.html', mostrar_volver=True, conf=alineacion.leer_config(),
                           conf_pe=puesta_estacion.leer_config())


def _otro_trabajo_con_el_equipo(excepto=None):
    """Mensaje de error si el apilado u otro trabajo tiene la cámara o la montura; None si está libre."""
    if bucle.activo and not bucle.pausado:
        return _("El apilado está capturando; páusalo o detenlo antes de alinear")
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo),
                            (N_("centrado"), centrado.trabajo_centrado),
                            (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento),
                            (N_("alineación"), alineacion.trabajo_alineacion),
                            (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion)):
        if trabajo is not excepto and trabajo.en_curso:
            return _("Espera a que termine el trabajo de {otro}", otro=_(nombre))
    return None


@app.route('/alineacion/iniciar', methods=["POST"])
def alineacion_iniciar():
    """Alineación automática de varios puntos por plate solving (ver alineacion.py)."""
    ocupado = _otro_trabajo_con_el_equipo(excepto=alineacion.trabajo_alineacion)
    if ocupado:
        return jsonify({"ok": False, "error": ocupado}), 409
    datos = request.get_json(silent=True) or {}
    conf = alineacion.leer_config()
    if "puntos" in datos:
        conf["puntos"] = max(2, min(20, int(datos["puntos"])))
    if "limpiar_antes" in datos:
        conf["limpiar_antes"] = bool(datos["limpiar_antes"])
    if "puntos" in datos or "limpiar_antes" in datos:
        _guardar_en_config("Alineacion", {"puntos": conf["puntos"],
                                          "limpiar_antes": "true" if conf["limpiar_antes"] else "false"})
    try:
        alineacion.trabajo_alineacion.iniciar(camara, montura, conf=conf,
                                              limpiar_sync=limpiar_sincronizaciones, voz=voz)
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "puntos": conf["puntos"]})


@app.route('/alineacion/estado')
def alineacion_estado():
    return jsonify(alineacion.trabajo_alineacion.estado())


@app.route('/alineacion/cancelar', methods=["POST"])
def alineacion_cancelar():
    alineacion.trabajo_alineacion.cancelar()
    return jsonify({"mensaje": _("⏹️ Cancelando alineación...")})


# ───────────────────────── Puesta en estación (montura ecuatorial) ─────────────────────────
# Asistente de tres fotos + ajuste en bucle (puesta_estacion.py); modal en la pantalla de Alineación.
MODOS_ECUATORIALES = ("ecuatorial", "ecuatorial_alemana")


@app.route('/puesta-estacion/iniciar', methods=["POST"])
def puesta_estacion_iniciar():
    ocupado = _otro_trabajo_con_el_equipo(excepto=puesta_estacion.trabajo_puesta_estacion)
    if ocupado:
        return jsonify({"ok": False, "error": ocupado}), 409
    if not montura.esta_conectado() or _montura_info["modo"] not in MODOS_ECUATORIALES:
        return jsonify({"ok": False, "codigo": "no_ecuatorial",
                        "error": _("La montura no se declara ecuatorial: la puesta en estación solo vale para monturas ecuatoriales")}), 400
    conf = puesta_estacion.leer_config()
    if conf["latitud"] == 0 and conf["longitud"] == 0:
        return jsonify({"ok": False, "codigo": "sin_ubicacion",
                        "error": _("Falta la ubicación del observatorio: ponla en Configuración")}), 400
    datos = request.get_json(silent=True) or {}
    guardar = {}
    try:
        if "distancia_grados" in datos:
            conf["distancia_grados"] = guardar["distancia_grados"] = max(5.0, min(45.0, float(datos["distancia_grados"])))
        if "velocidad_eje" in datos:
            conf["velocidad_eje"] = guardar["velocidad_eje"] = max(0.1, min(4.0, float(datos["velocidad_eje"])))
        if "tolerancia_arcmin" in datos:
            conf["tolerancia_arcmin"] = guardar["tolerancia_arcmin"] = max(0.2, min(30.0, float(datos["tolerancia_arcmin"])))
        if "hacia_el_este" in datos:
            conf["hacia_el_este"] = bool(datos["hacia_el_este"])
            guardar["hacia_el_este"] = "true" if conf["hacia_el_este"] else "false"
        if "voz" in datos:
            conf["voz"] = bool(datos["voz"])
            guardar["voz"] = "true" if conf["voz"] else "false"
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Ajustes no válidos")}), 400
    if guardar:
        _guardar_en_config("PuestaEnEstacion", guardar)
    try:
        puesta_estacion.trabajo_puesta_estacion.iniciar(camara, montura, conf=conf, voz=voz,
                                                        modo_montura=_montura_info["modo"])
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True})


@app.route('/puesta-estacion/estado')
def puesta_estacion_estado():
    return jsonify(puesta_estacion.trabajo_puesta_estacion.estado())


@app.route('/puesta-estacion/cancelar', methods=["POST"])
def puesta_estacion_cancelar():
    puesta_estacion.trabajo_puesta_estacion.cancelar()
    return jsonify({"ok": True})


@app.route('/puesta-estacion/terminar', methods=["POST"])
def puesta_estacion_terminar():
    """Da por buena la puesta en estación: sale del bucle de ajuste y deja la montura siguiendo."""
    if puesta_estacion.trabajo_puesta_estacion.estado()["fase"] != "ajustando":
        return jsonify({"ok": False, "error": _("Aún no se está ajustando")}), 409
    puesta_estacion.trabajo_puesta_estacion.terminar()
    return jsonify({"ok": True})


@app.route('/puesta-estacion/repetir', methods=["POST"])
def puesta_estacion_repetir():
    """Vuelve a medir con tres fotos (tras un ajuste grande o largo)."""
    if puesta_estacion.trabajo_puesta_estacion.estado()["fase"] != "ajustando":
        return jsonify({"ok": False, "error": _("Aún no se está ajustando")}), 409
    puesta_estacion.trabajo_puesta_estacion.repetir()
    return jsonify({"ok": True})


@app.route('/puesta-estacion/imagen')
def puesta_estacion_imagen():
    """JPG de la última foto del asistente (puesta_estacion.py lo genera en cada foto)."""
    # De la memoria: el archivo se reescribe en cada foto (cada pocos segundos) y leído a medias sale negro
    jpg = puesta_estacion.trabajo_puesta_estacion.imagen_jpg
    if jpg:
        return Response(jpg, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
    ruta = ruta_absoluta(puesta_estacion.RUTA_PREVIEW)
    if not os.path.exists(ruta):
        return send_file("static/esperando.png", mimetype="image/png")
    respuesta = send_file(ruta, mimetype="image/jpeg")
    respuesta.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return respuesta


@app.route('/centrado/estado')
def centrado_estado():
    return jsonify(centrado.trabajo_centrado.estado())


@app.route('/centrado/cancelar', methods=["POST"])
def centrado_cancelar():
    centrado.trabajo_centrado.cancelar()
    return jsonify({"mensaje": _("⏹️ Cancelando centrado...")})


@app.route('/centrado/imagen')
def centrado_imagen():
    """JPG de la última foto del centrado (centrado.py la genera en cada vuelta)."""
    ruta = ruta_absoluta(centrado.RUTA_PREVIEW_CENTRADO)
    if not os.path.exists(ruta):
        return send_file("static/esperando.png", mimetype="image/png")
    respuesta = send_file(ruta, mimetype="image/jpeg")
    respuesta.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return respuesta

# Función para leer coordenadas de ASTAP desde el archivo WCS
def extraer_coordenadas_wcs(ruta_wcs):
    
    if not os.path.exists(ruta_wcs):
        return None

    ra, dec = None, None

    with open(ruta_wcs, "r") as f:
        for linea in f:
            if "RA      =" in linea:
                ra_match = re.search(r'RA\s*=\s*([-\d.]+)', linea)
                if ra_match:
                    ra = float(ra_match.group(1)) / 15  # Convertimos de grados a horas
            elif "DEC     =" in linea:
                dec_match = re.search(r'DEC\s*=\s*([-\d.]+)', linea)
                if dec_match:
                    dec = float(dec_match.group(1))
    # Eliminamos el archivo después de leerlo
    os.remove(ruta_wcs)
    return (ra, dec) if ra is not None and dec is not None else None

def extraer_coordenadas_ini(ruta_ini):
    if not os.path.exists(ruta_ini):
        return None

    ra_resuelto = None
    dec_resuelto = None
    solucionado = False

    with open(ruta_ini, 'r') as file:
        for linea in file:
            if "PLTSOLVD=T" in linea:
                solucionado = True
            elif "CRVAL1=" in linea:
                match = re.search(r"[-+]?\d*\.\d+E[-+]?\d+|\d+\.\d+", linea)
                if match:
                    ra_resuelto = float(match.group())
            elif "CRVAL2=" in linea:
                match = re.search(r"[-+]?\d*\.\d+E[-+]?\d+|\d+\.\d+", linea)
                if match:
                    dec_resuelto = float(match.group())

    if not solucionado or ra_resuelto is None or dec_resuelto is None:
        return None  # No se resolvió o falta información

    rotacion_camara.anotar_ini(ruta_ini, "foto de prueba")   # el giro de la cámara, para el planetario
    return ra_resuelto, dec_resuelto

import re
def normalizar_nombre_objeto(objeto):
    numeros = {
        "uno": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5",
        "seis": "6", "siete": "7", "ocho": "8", "nueve": "9", "diez": "10",
        "once": "11", "doce": "12", "trece": "13", "catorce": "14", "quince": "15",
        "dieciséis": "16", "diecisiete": "17", "dieciocho": "18", "diecinueve": "19", "veinte": "20",
        "veintiuno": "21", "veintidós": "22", "veintitrés": "23", "veinticuatro": "24", "veinticinco": "25",
        "veintiséis": "26", "veintisiete": "27", "veintiocho": "28", "veintinueve": "29", "treinta": "30",
        "treinta y uno": "31", "treinta y dos": "32", "treinta y tres": "33", "treinta y cuatro": "34", "treinta y cinco": "35",
        "treinta y seis": "36", "treinta y siete": "37", "treinta y ocho": "38", "treinta y nueve": "39",
        "cuarenta": "40", "cuarenta y uno": "41", "cuarenta y dos": "42", "cuarenta y tres": "43", "cuarenta y cuatro": "44",
        "cuarenta y cinco": "45", "cuarenta y seis": "46", "cuarenta y siete": "47", "cuarenta y ocho": "48", "cuarenta y nueve": "49",
        "cincuenta": "50", "cincuenta y uno": "51", "cincuenta y dos": "52", "cincuenta y tres": "53", "cincuenta y cuatro": "54",
        "cincuenta y cinco": "55", "cincuenta y seis": "56", "cincuenta y siete": "57", "cincuenta y ocho": "58", "cincuenta y nueve": "59",
        "sesenta": "60", "setenta": "70", "ochenta": "80", "ochenta y uno": "81", "ochenta y dos": "82", "ochenta y tres": "83", "ochenta y cuatro": "84",
        "ochenta y cinco": "85", "ochenta y seis": "86", "ochenta y siete": "87", "ochenta y ocho": "88", "ochenta y nueve": "89",
        "noventa": "90", "noventa y uno": "91", "noventa y dos": "92", "noventa y tres": "93", "noventa y cuatro": "94",
        "noventa y cinco": "95", "noventa y seis": "96", "noventa y siete": "97", "noventa y ocho": "98", "noventa y nueve": "99",
        "cien": "100", "ciento": "100", "doscientos": "200", "trescientos": "300",
        "cuatrocientos": "400", "quinientos": "500", "seiscientos": "600", "setecientos": "700", "ochocientos": "800", "novecientos": "900"
    }
    objeto = objeto.lower()
    
    # Reemplazar nombres de números por sus equivalentes numéricos
    for palabra, numero in sorted(numeros.items(), key=lambda x: -len(x[0])):
        objeto = re.sub(rf'\b{palabra}\b', numero, objeto, flags=re.IGNORECASE)
    
    # Manejo correcto de "mil" en diferentes contextos
    objeto = re.sub(r'\bmil\b', "1000", objeto, flags=re.IGNORECASE)
    
    # Manejo adecuado de combinaciones como "tres mil veinte"
    objeto = re.sub(r'\b(\d+)\s*mil\s*(\d+)\b', lambda m: str(int(m.group(1)) * 1000 + int(m.group(2).zfill(3))), objeto)
    objeto = re.sub(r'\b(\d+)\s*mil\b', lambda m: str(int(m.group(1)) * 1000), objeto)
    
    # Corrección para evitar números incorrectos como "3100020"
    objeto = re.sub(r'\b(\d{1,2})000(\d{1,2})\b', r'\1\2', objeto)
    
    # Eliminar la " y " en números como "noventa y seis" después de la conversión
    objeto = re.sub(r'\b(\d+)\sy\s(\d+)\b', r'\1\2', objeto)
    
    objeto = re.sub(r'[^a-zA-Z0-9]', '', objeto)  # Elimina guiones u otros caracteres no alfanuméricos
    objeto = objeto.upper()
    
    return objeto

# Página para GOTO con formulario HTML y reconocimiento de voz
@app.route("/goto", methods=["GET", "POST"])
def goto_objeto():
    if request.method == "POST":
        objeto = request.form.get("objeto", "").strip()
        if not objeto:
            return jsonify({"error": _("Debe proporcionar un nombre de objeto.")})
        motivo_plan = _plan_en_marcha()
        if motivo_plan:
            return jsonify({"error": motivo_plan})

        objeto_original = objeto          # tal como lo escribió el usuario, para el rótulo
        objeto = reemplazar_numeros_en_texto(objeto)
        nombre_objeto = objeto.lower()

        try:
            coords = None
            fuente_coords = ""
            altitud = None
            info = {}
            # Coordenadas directas (página Esta noche): no hace falta resolver el nombre
            ra_directa, dec_directa = request.form.get("ra"), request.form.get("dec")
            if ra_directa and dec_directa:
                try:
                    ra, dec = float(ra_directa), float(dec_directa)
                    coords = (ra, dec)
                    fuente_coords = _("Catálogo de ScopePower")
                except ValueError:
                    return jsonify({"error": _("Coordenadas no válidas.")})
            # Orden de las fuentes: planetas y Luna (efemérides), catálogo local
            # (OpenNGC + estrellas HYG, sin Internet), cometas y asteroides del MPC,
            # Stellarium si está abierto, y por último Internet (JPL Horizons, SIMBAD).
            if coords is None and nombre_objeto not in CUERPOS_SISTEMA_SOLAR:
                ficha = catalogo_offline.buscar(objeto)
                if ficha:
                    ra, dec = ficha["ra"], ficha["dec"]
                    coords = (ra, dec)
                    info = ficha
                    fuente_ficha = ficha["fuente"]           # catalogo_offline la guarda con N_()
                    fuente_coords = _(fuente_ficha)

            if coords is None and cuerpos_menores.buscar(objeto) is None and estado_stellarium():
                info = obtener_coords_desde_stellarium(objeto)
                if info and "ra" in info and "dec" in info:
                    ra = info["ra"]
                    dec = info["dec"]
                    alt = info.get("alt", None)
                    altitud = alt
                    fuente_coords = "Stellarium"
                    coords = (ra, dec)
                else:
                    info = None  # ← Así forzamos fallback a métodos alternativos

            # Si el catálogo local y Stellarium no lo tienen
            if coords is None:
                if nombre_objeto in {
                    "sol", "luna", "mercurio", "venus", "marte",
                    "jupiter", "saturno", "urano", "neptuno", "pluton"
                }:
                    nombre_ingles = {
                        "sol": "sun", "luna": "moon", "mercurio": "mercury", "venus": "venus",
                        "marte": "mars", "jupiter": "jupiter", "saturno": "saturn",
                        "urano": "uranus", "neptuno": "neptune", "pluton": "pluto"
                    }[nombre_objeto]
                    ubicacion = EarthLocation(
                        lat=LATITUD_OBSERVATORIO * u.deg,
                        lon=LONGITUD_OBSERVATORIO * u.deg,
                        height=ALTITUD_OBSERVATORIO * u.m
                    )
                    ahora = Time.now()
                    from astropy.coordinates import ICRS
                    coords = get_body(nombre_ingles, ahora, ubicacion)

                    ra = coords.ra.hour
                    dec = coords.dec.degree
                    #coords = coords_aparentes.transform_to(ICRS())  # convertir a J2000

                    fuente_coords = _("Efemérides planetarias (Astropy)")
                
                elif cuerpos_menores.buscar(objeto) is not None:
                    # Cometa o asteroide de las listas del MPC guardadas: se calcula aquí, sin Internet
                    ra, dec, info_cm = cuerpos_menores.coordenadas(objeto, LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO)
                    coords = SkyCoord(ra=ra * u.hourangle, dec=dec * u.deg)
                    fuente_coords = (_("Elementos orbitales del MPC (cometa, sin Internet)") if info_cm['tipo'] == "cometa"
                                     else _("Elementos orbitales del MPC (asteroide, sin Internet)"))
                    info = {"name": info_cm["nombre"], "type": info_cm["tipo"], "mag": info_cm["mag"],
                            "distance": info_cm["distancia_ua"], "alt": info_cm["alt"]}

                elif '/' in objeto or objeto.lower().startswith(('c/', 'p/')):
                    ra, dec = obtener_coords_cometa(objeto)
                    if ra is None or dec is None:
                        voz.decir(_("No encuentro el cometa {objeto}", objeto=objeto))
                        humor.decir("objeto_no_encontrado")
                        return jsonify({"error": _("No se pudo obtener coordenadas para el cometa '{objeto}' desde JPL Horizons.", objeto=objeto)})
                    coords = SkyCoord(ra=ra * u.hourangle, dec=dec * u.deg)
                    fuente_coords = _("JPL Horizons (cometa)")

                else:
                    try:
                        coords = SkyCoord.from_name(objeto)
                        fuente_coords = _("Resolución por Internet (Astropy)")
                    except Exception:
                        coords = None

                    if coords is None:
                        voz.decir(_("No encuentro {objeto} en ningún catálogo", objeto=objeto))
                        humor.decir("objeto_no_encontrado")
                        return jsonify({"error": _("No se pudo obtener coordenadas para el objeto '{objeto}'. Verifica el nombre o intenta con otro método.", objeto=objeto)})

                    ra = coords.ra.hour
                    dec = coords.dec.degree

            ra_str, dec_str = formatear_ra_dec(ra, dec)
            if altitud is None:
                altitud = calcular_altitud(ra=ra, dec=dec)


            if altitud < int(ALTURA_MINIMA):
                voz.decir(_("{objeto} está por debajo de la altura mínima. GoTo cancelado", objeto=objeto))
                humor.decir("goto_bajo_horizonte")
                return jsonify({"warning": _("El objeto está por debajo de altura mínima. GOTO cancelado.")})

            # Nombre para el rótulo del apilado, los mensajes y la voz: el pedido con sus
            # mayúsculas y símbolos (M31, Vega, Campo 9h56m +69°22'), salvo que llevara
            # números en letras; el rótulo prefiere el de la ficha si la hay
            nombre_rotulo = objeto_original if quitar_tildes(objeto_original.lower()) == objeto else objeto

            # Al Sol (o muy cerca de él) solo se va si el usuario confirma que el filtro solar
            # está puesto: la interfaz muestra el aviso y repite la petición con filtro_solar=si
            aviso = aviso_solar(nombre_objeto, float(ra), float(dec))
            if aviso and request.form.get("filtro_solar") != "si":
                if aviso["es_sol"]:
                    texto = _("Vas a apuntar el telescopio al Sol.")
                else:
                    texto = _("{objeto} está a solo {g}° del Sol.", objeto=nombre_rotulo, g=fmt_num(aviso['separacion_deg']))
                voz.decir(_("Atención. {texto} ¿Has puesto el filtro solar?", texto=texto))
                print(f"☀️ GoTo a {nombre_rotulo} pendiente de confirmar el filtro solar ({aviso})")
                return jsonify({"confirmar_filtro_solar": dict(aviso, objeto=nombre_rotulo, texto=texto)})
            if aviso:
                confirmar_filtro_solar()      # ha llegado con filtro_solar=si: lo ha confirmado en el aviso
            # Desde aquí manda este GoTo: el centrado del anterior, en marcha o en espera, se anula
            turno = centrado.trabajo_centrado.nuevo_goto()
            ULTIMO_GOTO.clear()
            ULTIMO_GOTO.update({"ra": float(ra), "dec": float(dec), "objeto": nombre_rotulo,
                                "fuente": fuente_coords, "hora": datetime.now().isoformat(timespec="seconds")})
            guardar_info_goto((info or {}).get("name") or nombre_rotulo, info, ra, dec, fuente_coords)

            def _activar_tracking(tel):
                # Aparcada (Park de una ecuatorial, o desde SynScan Pro) sin haber reconectado:
                # aparcada no acepta el GoTo ni el seguimiento
                _desaparcar_si_hace_falta(tel)
                if not tel.Tracking:
                    tel.Tracking = True
                    time.sleep(1)

            try:
                montura.ejecutar(_activar_tracking, timeout=15)
            except ErrorHardware as e:
                return jsonify({"error": _("No se pudo activar el seguimiento: {e}", e=e)})

            def _mover_telescopio(tel, ra=ra, dec=dec):
                tel.Tracking = True
                # Las coordenadas resueltas son J2000; la montura puede pedir JNow
                ra_m, dec_m = coordenadas.a_montura(ra, dec)
                if getattr(tel, "CanSlewAsync", False):
                    tel.SlewToCoordinatesAsync(ra_m, dec_m)
                else:
                    tel.SlewToCoordinates(ra_m, dec_m)
                # Esperar hasta que comience a moverse (máx. 5 s)
                for __ in range(10):
                    if tel.Slewing:
                        break
                    time.sleep(0.5)
                else:
                    # No se mueve: o ya estaba allí, o la montura no ha hecho caso
                    comprobar_que_llego(tel, ra_m, dec_m)

            # Lanzar el movimiento en el hilo de la montura y esperar solo a que lo
            # acepte (SynScan puede rechazarlo, p. ej. cerca del cenit), no a que llegue
            futuro = montura.ejecutar_async(_mover_telescopio)
            try:
                futuro.result(timeout=20)
            except concurrent.futures.TimeoutError:
                # La montura está ocupada con otra cosa: seguirá cuando acabe
                futuro.add_done_callback(
                    lambda f: print(f"❌ Error al mover el telescopio: {f.exception()}") if f.exception() else None)
            except Exception as e:
                voz.decir(_("La montura no ha aceptado el movimiento"))
                humor.decir("goto_rechazado")
                print(f"❌ GoTo a {nombre_rotulo} rechazado (altura {altitud:.0f}°): {e}")
                return jsonify({"error": _("❌ La montura no ha ido a <b>{objeto}</b>: {motivo}",
                                           objeto=nombre_rotulo, motivo=motivo_goto_fallido(e, altitud))})
            voz.decir(_("Moviendo el telescopio a {nombre}", nombre=nombre_rotulo))
            humor.decir("goto_inicio")

            # Al terminar el movimiento (sondeo aparte, sin ocupar el hilo de la
            # montura): avisar por voz y, como un Seestar, centrar automáticamente
            # con plate solving si [Centrado] centrar_tras_goto = true.
            de_dia = es_de_dia()
            # sin_centrado=si: quien pide el GoTo centrará de otra forma (la guía, con el disco del Sol o de la Luna)
            sin_centrado = request.form.get("sin_centrado") == "si"

            def _al_llegar(nombre=nombre_rotulo, ra_obj=float(ra), dec_obj=float(dec), de_dia=de_dia, sin_centrado=sin_centrado,
                           turno=turno):
                inicio = time.time()
                # La pantalla GoTo enseña esta fase previa hasta que arranque el centrado
                centrado.trabajo_centrado.anunciar_previo(_("Esperando a que el telescopio llegue a {nombre}", nombre=nombre), turno=turno)
                if not centrado.trabajo_centrado.esperar_turno(turno, 3):
                    return      # hay otro GoTo o se ha cancelado: esta espera ya no pinta nada
                if futuro.done() and futuro.exception() is not None:
                    centrado.trabajo_centrado.anunciar_omitido(_("La montura no aceptó el movimiento; no hay centrado"), turno=turno)
                    return      # la orden falló: ni "apuntando" ni centrado
                while time.time() - inicio < 180:
                    try:
                        if not montura.ejecutar(lambda tel: bool(tel.Slewing), timeout=5):
                            break
                    except ErrorHardware as e:
                        centrado.trabajo_centrado.anunciar_omitido(_("La montura no responde ({e}); no hay centrado", e=e), turno=turno)
                        return
                    if not centrado.trabajo_centrado.esperar_turno(turno, 1):
                        return
                else:
                    centrado.trabajo_centrado.anunciar_omitido(_("La montura no terminó el movimiento en 3 minutos; no hay centrado"), turno=turno)
                    return
                if not centrado.trabajo_centrado.turno_vigente(turno):
                    return
                if de_dia:
                    # Al Sol (con filtro), o a lo que sea con el cielo claro: no hay estrellas
                    # que resolver, así que no se gasta una foto ni se anuncia un fallo
                    centrado.trabajo_centrado.anunciar_omitido(_("De día no hay centrado automático: sin estrellas no hay plate solving"), turno=turno)
                    voz.decir(_("Telescopio apuntando a {nombre}. De día no hay centrado automático.", nombre=nombre))
                    humor.decir("goto_llegada")
                    print(f"ℹ️ Centrado tras el GOTO a {nombre} omitido: es de día, sin estrellas para resolver")
                    return
                voz.decir(_("Telescopio apuntando a {nombre}", nombre=nombre))
                humor.decir("goto_llegada")
                if sin_centrado:
                    centrado.trabajo_centrado.anunciar_omitido(_("Sin centrado por estrellas: se centra con el disco"), turno=turno)
                    return
                if not centrado.leer_config().get("centrar_tras_goto", True):
                    centrado.trabajo_centrado.anunciar_omitido(_("El centrado tras el GoTo está desactivado en la configuración"), turno=turno)
                    return
                # El centrado del GoTo anterior, ya cancelado, puede tardar un poco en soltar la cámara
                if not centrado.trabajo_centrado.esperar_libre(turno, 60):
                    return
                # El modo en vivo (de noche solo sirve para enfocar) suelta la cámara: tras un GoTo
                # lo que toca es centrar, y con el vivo en marcha el centrado fallaba
                if not _soltar_camara_del_vivo(_("centrar tras el GoTo")):
                    centrado.trabajo_centrado.anunciar_omitido(_("Centrado omitido: el modo en vivo está grabando un vídeo"), turno=turno)
                    return
                if (bucle.activo and not bucle.pausado) or camara.ocupado or centrado.trabajo_centrado.en_curso:
                    centrado.trabajo_centrado.anunciar_omitido(_("Centrado omitido: la cámara está ocupada o el apilado en marcha"), turno=turno)
                    print("ℹ️ Centrado tras GOTO omitido: cámara ocupada o apilado en marcha")
                    return
                asentamiento = asentamiento_montura()
                centrado.trabajo_centrado.anunciar_previo(
                    _("Telescopio en {nombre}: esperando {s} s a que se asiente la montura antes de centrar",
                      nombre=nombre, s=round(asentamiento)),
                    asentamiento, turno=turno)
                if not centrado.trabajo_centrado.esperar_turno(turno, asentamiento):   # asentamiento de la montura
                    return
                try:
                    centrado.trabajo_centrado.iniciar(
                        camara, montura, ra_obj, dec_obj, objeto=nombre,
                        calcular_altitud=calcular_altitud, altura_minima=float(ALTURA_MINIMA), turno=turno)
                    print(f"🎯 Centrado automático tras el GOTO a {nombre}")
                except centrado.TurnoCaducado:
                    return
                except RuntimeError as e:
                    centrado.trabajo_centrado.anunciar_omitido(_("No se pudo iniciar el centrado: {e}", e=e), turno=turno)
                    print(f"⚠️ No se pudo iniciar el centrado tras el GOTO: {e}")
            threading.Thread(target=_al_llegar, name="llegada-goto", daemon=True).start()

            # Responder inmediatamente
            nota_dia = ("<br><small>" + _("☀️ De día no hay centrado automático: sin estrellas no hay plate solving") + "</small>"
                        if de_dia else "")
            return jsonify({
                "message": _("✅ Moviendo el telescopio a <b>{objeto}</b>", objeto=nombre_rotulo)
                           + f"<br>📍 RA: <code>{ra_str}</code> | DEC: <code>{dec_str}</code><br><small>"
                           + _("🔎 Fuente: <b>{fuente}</b>", fuente=fuente_coords) + f"</small>{nota_dia}",
                "extra_info": info
            })


        except Exception as e:
            return jsonify({"error": _("Error durante GOTO: {e}", e=e)})

    return render_template("goto.html", mostrar_volver=True, palabra_clave=_palabra_clave_goto(),
                           describir_objeto=voz.locutor.config.get("describir_objeto", True))


def _palabra_clave_goto():
    """Orden de voz del GoTo en el idioma de la app: [General] palabra_clave_goto («ir a») o
    palabra_clave_goto_en («go to»)."""
    if idioma.idioma_actual() == "es":
        return PALABRA_CLAVE_GOTO
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    return cfg.get("General", "palabra_clave_goto_" + idioma.idioma_actual(), fallback="go to").lower().strip()

@app.route("/estado_telescopio")
def estado_telescopio():
    if not montura.esta_conectado():
        return jsonify({"slewing": False, "conectado": False})

    def _slewing(tel):
        # SimulaSlewing (config [General]): para drivers cuya propiedad Slewing no
        # es fiable, se detecta el movimiento por el cambio de RA/DEC en 1,5 s
        if config["General"].getboolean("SimulaSlewing", fallback=False):
            ra1, dec1 = tel.RightAscension, tel.Declination
            time.sleep(1.5)
            ra2, dec2 = tel.RightAscension, tel.Declination
            return abs(ra2 - ra1) > 0.0011 or abs(dec2 - dec1) > 0.011
        return bool(tel.Slewing)

    try:
        slewing = montura.ejecutar(_slewing, timeout=8)
        return jsonify({"slewing": slewing, "conectado": True, "sistema": coordenadas.sistema()})
    except ErrorHardware as e:
        return jsonify({"slewing": False, "conectado": False, "error": str(e)})

@app.route("/info-wikipedia", methods=["POST"])
def info_wikipedia():
    """
    Descripción del objeto para leer en el móvil (descripciones.py): catálogo propio con
    texto escrito para voz; si no está, caché de Wikipedia en info_objetos/; si no, Wikipedia.
    """
    raw_objeto = request.form.get("objeto", "").strip()
    if not raw_objeto:
        return jsonify({"error": _("Debe proporcionar un nombre de objeto.")})
    import descripciones
    d = descripciones.describir(raw_objeto, reemplazar_numeros_en_texto)
    return jsonify({"wikipedia_info": d["texto"], "texto_hablar": d["texto_hablar"], "fuente": d["fuente"], "objeto": d["objeto"]})


# Generar el diccionario de números en palabras hasta 9999
def generar_numeros_en_palabras():
    unidades = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve"]
    decenas = ["", "diez", "veinte", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"]
    especiales = ["once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve"]

    numeros_texto = {}

    for i in range(10000):
        texto = ""
        mil = i // 1000
        cen = (i % 1000) // 100
        dec = (i % 100) // 10
        uni = i % 10

        if mil > 0:
            texto += "mil" if mil == 1 else unidades[mil] + " mil"

        if cen > 0:
            if texto:
                texto += " "
            if cen == 1 and dec == 0 and uni == 0:
                texto += "cien"
            elif cen == 1:
                texto += "ciento"
            elif cen == 5:
                texto += "quinientos"
            elif cen == 7:
                texto += "setecientos"
            elif cen == 9:
                texto += "novecientos"
            else:
                texto += unidades[cen] + "cientos"

        if dec == 1 and uni > 0:
            if texto:
                texto += " "
            texto += especiales[uni - 1]
        else:
            if dec > 0:
                if texto:
                    texto += " "
                if dec == 2 and uni > 0:
                    texto += "veinti" + unidades[uni]
                else:
                    texto += decenas[dec]
                    if uni > 0:
                        texto += " y " + unidades[uni]
            elif uni > 0 or i == 0:
                if texto:
                    texto += " "
                texto += unidades[uni]

        numeros_texto[texto.strip()] = str(i)

    return numeros_texto

# Diccionario de números en palabras
NUMEROS_EN_PALABRAS = generar_numeros_en_palabras()

# Números dichos en inglés («messier thirty one», «NGC seven thousand», «one hundred and ten»).
# Chrome en inglés suele devolver ya cifras; esto cubre cuando las devuelve en palabras.
_UNIDADES_EN = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
                "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
                "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
                "seventy": 70, "eighty": 80, "ninety": 90}
_PALABRA_NUM_EN = "(?:" + "|".join(sorted(list(_UNIDADES_EN) + ["hundred", "thousand"], key=len, reverse=True)) + ")"
_RE_NUMERO_EN = re.compile(r"\b" + _PALABRA_NUM_EN + r"(?:(?:[\s-]+(?:and[\s-]+)?)" + _PALABRA_NUM_EN + r")*\b")


def _numeros_en_ingles(texto):
    def convertir(m):
        total = actual = 0
        for palabra in re.split(r"[\s-]+", m.group()):
            if palabra in _UNIDADES_EN:
                actual += _UNIDADES_EN[palabra]
            elif palabra == "hundred":
                actual = max(actual, 1) * 100
            elif palabra == "thousand":
                total += max(actual, 1) * 1000
                actual = 0
        return str(total + actual)
    return _RE_NUMERO_EN.sub(convertir, texto)

# Función para quitar tildes
def quitar_tildes(texto):
    return unidecode(texto)

# Función para reemplazar números en palabras por su versión numérica
def reemplazar_numeros_en_texto(texto):
    if idioma.idioma_actual() == "en":
        return _numeros_en_ingles(quitar_tildes(texto.lower()))
    texto_sin_tildes = quitar_tildes(texto.lower())

    for palabra, numero in sorted(NUMEROS_EN_PALABRAS.items(), key=lambda x: -len(x[0])):
        palabra_sin_tildes = quitar_tildes(palabra)
        texto_sin_tildes = re.sub(r'\b' + re.escape(palabra_sin_tildes) + r'\b', numero, texto_sin_tildes, flags=re.IGNORECASE)

    return texto_sin_tildes

@app.route("/estado_stellarium")
def verificar_estado_stellarium():
    """Fuentes de coordenadas del GoTo: catálogo local (siempre) y Stellarium (si está abierto)."""
    disponible = estado_stellarium()
    return jsonify({"disponible": disponible, "catalogo": catalogo_offline.resumen()})

@app.route('/login', methods=['GET', 'POST'])
def login():
    # PC recién instalado: todavía no hay contraseña, el asistente da de alta el primer usuario
    if not config_inicial.hay_usuarios():
        return redirect(url_for('bienvenida'))
    if request.method == 'POST':
        # El formulario puede llegar incompleto (petición manual, script, campo
        # vacío): nunca llamar a .encode() sobre None ni dejar escapar una traza.
        usuario = (request.form.get('usuario') or '').strip()
        clave = request.form.get('clave') or ''

        if not usuario or not clave:
            return render_template('login.html', error=_("Introduce usuario y contraseña")), 400

        # configparser guarda las claves de [Usuarios] en minúsculas
        hash_guardado = USUARIOS_HASH.get(usuario) or USUARIOS_HASH.get(usuario.lower()) or ''   # '' si no existe o está vacío
        valido = False
        if hash_guardado:
            try:
                valido = bcrypt.checkpw(clave.encode(), hash_guardado.encode())
            except ValueError:
                log.warning("Hash bcrypt inválido para el usuario %r en [Usuarios] de config.ini", usuario)

        if valido:
            session['usuario'] = usuario
            # La ficha del último GoTo (rótulo y nombre de archivo de la galería) solo se borra si
            # no hay nada en marcha: entrar desde otro móvil con el apilado o el plan corriendo
            # dejaba el rótulo en "Objeto"
            if not bucle.activo and not plan_sesion.trabajo_plan.en_curso:
                eliminar_info_goto()
            iniciar_conexion()  # ← aquí arrancamos Stellarium y telescopio tras login
            return redirect(url_for('home'))

        return render_template('login.html', error=_("Credenciales incorrectas")), 401

    return render_template('login.html')


@app.route('/bienvenida', methods=['GET', 'POST'])
def bienvenida():
    """
    Primer arranque: config.ini recién creado sin ninguna contraseña en [Usuarios]. Da de
    alta el primer usuario, abre la sesión y la página de inicio enseña el asistente de
    configuración. En cuanto hay un usuario con contraseña esta ruta solo redirige al login.
    """
    if config_inicial.hay_usuarios():
        return redirect(url_for('login'))
    # Conmutador Español / English de la propia página (antes de que haya usuario ni sesión)
    codigo = (request.args.get('idioma') or '').strip().lower()
    if codigo in idioma.IDIOMAS:
        _cambiar_idioma(codigo)
        return redirect(url_for('bienvenida'))
    if request.method == 'POST':
        usuario = (request.form.get('usuario') or '').strip().lower()
        clave = request.form.get('clave') or ''
        error = None
        if not re.fullmatch(r"[a-z0-9_.-]{1,30}", usuario):
            error = _("El usuario solo puede llevar letras sin acentos, números, punto, guion y guion bajo")
        elif len(clave) < 4:
            error = _("La contraseña tiene que tener al menos 4 caracteres")
        elif clave != (request.form.get('clave2') or ''):
            error = _("Las dos contraseñas no coinciden")
        if error:
            return render_template('bienvenida.html', error=error, usuario=usuario), 400
        hash_nuevo = bcrypt.hashpw(clave.encode(), bcrypt.gensalt()).decode()
        _guardar_en_config("Usuarios", {usuario: hash_nuevo})
        USUARIOS_HASH[usuario] = hash_nuevo
        session['usuario'] = usuario
        log.info("Primer usuario dado de alta desde %s: %s", request.remote_addr, usuario)
        iniciar_conexion()
        return redirect(url_for('home'))
    return render_template('bienvenida.html')

from apilado import reiniciar_apilado_global

@app.route('/resultado-apilado')
def mostrar_apilado():
    ruta = "static/resultado_apilado_preview.jpg"
    if not os.path.exists(ruta):
        print("⚠️ No se encontró resultado_apilado_preview.jpg")
        return send_file("static/esperando.png", mimetype="image/png")

    try:
        response = send_file(ruta, mimetype="image/jpeg")
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response
    except Exception as e:
        print(f"❌ Error al enviar imagen apilada: {e}")
        return send_file("static/esperando.png", mimetype="image/png")


@app.route('/resultado-cometa')
def mostrar_cometa():
    """Vista previa del apilado por el núcleo del cometa (cometa.py)."""
    if not os.path.exists(cometa.RUTA_PREVIEW):
        return send_file("static/esperando.png", mimetype="image/png")
    try:
        response = send_file(cometa.RUTA_PREVIEW, mimetype="image/jpeg")
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response
    except Exception as e:
        print(f"❌ Error al enviar el apilado del cometa: {e}")
        return send_file("static/esperando.png", mimetype="image/png")


@app.route('/descargar-fits-cometa')
def descargar_fits_cometa():
    if os.path.exists(cometa.RUTA_FITS):
        return send_file(cometa.RUTA_FITS, as_attachment=True)
    return _("❌ No hay apilado por el núcleo del cometa."), 404


@app.route('/ultima-captura')
def mostrar_ultima_captura():
    """Miniatura de la última toma individual (se regenera en cada captura)."""
    if not os.path.exists(RUTA_ULTIMA_CAPTURA):
        return send_file("static/esperando.png", mimetype="image/png")
    response = send_file(RUTA_ULTIMA_CAPTURA, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


from apilado import obtener_estado_apilado

@app.route('/estado-apilado')
def estado_apilado():
    estado = obtener_estado_apilado()
    estado["captura"] = estado_captura.como_dict()
    estado["camara_ocupada"] = camara.ocupado
    estado["bucle"] = bucle.estado()
    try:
        escala_deriva = _escala_y_lugar()[0]
    except Exception:
        escala_deriva = None
    estado["deriva"] = dict(deriva.estado.estado(escala_deriva), **_config_deriva())
    estado["pausa_darks"] = pausa_darks.estado()
    estado["reenfoque"] = _estado_reenfoque()
    estado["dark_temperatura"] = darks.aviso_temperatura.estado()     # para ofrecer «Pausar y hacer darks»
    estado["ultima_toma"] = dict(ULTIMA_CAPTURA)
    estado["plan"] = plan_sesion.trabajo_plan.estado()
    estado["mosaico"] = mosaico.trabajo_mosaico.estado()
    estado["fin_noche"] = vigilante_fin_noche.estado()
    import procesado
    estado["preset_automatico"] = dict(procesado.PRESET_AUTOMATICO)
    return jsonify(estado)


# Cortes de conexión que ve el móvil (página Apilado): al recuperar la conexión manda cuánto
# duró y si la página estuvo en segundo plano, para saber después qué pasó. Solo se apunta una
# línea en el log: no toca cámara, montura ni apilado, no espera a nada, tiene tope de tamaño y
# de frecuencia, y cualquier cosa rara se descarta en silencio.
_log_conexion = logging.getLogger("scopepower.conexion")
_cortes_recibidos = []                      # horas de los últimos avisos (tope de frecuencia)
_cortes_lock = threading.Lock()


def _texto_corto(valor, maximo=60):
    """Texto del móvil apto para el log: sin saltos ni caracteres de control, y corto."""
    return "".join(c if c.isprintable() else " " for c in str(valor if valor is not None else ""))[:maximo]


@app.route('/registro-conexion', methods=['POST'])
def registro_conexion():
    try:
        if (request.content_length or 0) > 2048:
            return "", 204
        ahora = time.time()
        with _cortes_lock:
            _cortes_recibidos[:] = [t for t in _cortes_recibidos if ahora - t < 60]
            if len(_cortes_recibidos) >= 6:          # como mucho 6 por minuto
                return "", 204
            _cortes_recibidos.append(ahora)
        d = request.get_json(force=True, silent=True)
        if not isinstance(d, dict):
            return "", 204
        try:
            duracion = max(0.0, min(86400.0, float(d.get("duracion_s") or 0)))
            fallos = max(0, min(100000, int(d.get("fallos") or 0)))
        except (TypeError, ValueError):
            return "", 204
        aviso, oculta = bool(d.get("aviso")), bool(d.get("oculta"))
        _log_conexion.log(
            logging.WARNING if aviso else logging.INFO,
            "Corte de conexión visto desde el móvil %s (página %s): sin respuesta del mini PC desde las %s "
            "hasta las %s (%.0f s, %d consultas fallidas: %s)%s%s",
            _texto_corto(request.remote_addr, 45), _texto_corto(d.get("pagina"), 20),
            _texto_corto(d.get("desde"), 12), _texto_corto(d.get("hasta"), 12), duracion, fallos,
            _texto_corto(d.get("error")),
            " · se vio el aviso en pantalla" if aviso else "",
            " · la página estuvo en segundo plano (pantalla apagada u otra app)" if oculta else "")
    except Exception:
        pass
    return "", 204


@app.route('/estado-captura')
def estado_captura_actual():
    """Progreso de la exposición en curso (para la cuenta atrás de la web)."""
    estado = estado_captura.como_dict()
    estado["camara_ocupada"] = camara.ocupado
    return jsonify(estado)


# ───────────────────────── Foto de día (exposición automática) ─────────────────────────
def _campo_foto_dia(datos):
    """Fracción del campo visible pedida por la web (100 % = todo el sensor)."""
    try:
        return max(0.2, min(1.0, float(datos.get("campo", 100)) / 100.0))
    except (TypeError, ValueError):
        return 1.0


def _compensacion_foto_dia():
    """EV de compensación de la exposición automática de día (slider de la web), releído en cada foto."""
    try:
        ev = float(_leer_preferencias().get("foto_dia_compensacion", 0.0))
    except (TypeError, ValueError):
        ev = 0.0
    return max(-foto_dia.COMPENSACION_MAX_EV, min(foto_dia.COMPENSACION_MAX_EV, ev))


def _config_foto_dia():
    """Última exposición que funcionó para cada objetivo ([FotoDia] en config.ini)."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    f = cfg["FotoDia"] if "FotoDia" in cfg else {}
    salida = {}
    for objetivo in foto_dia.OBJETIVOS:
        try:
            salida[objetivo] = float(f.get(f"exposicion_{objetivo}", 0)) or None
        except ValueError:
            salida[objetivo] = None
    return salida


@app.route('/foto-dia/iniciar', methods=["POST"])
def foto_dia_iniciar():
    """Foto de prueba en modo día: busca sola la exposición (Sol con filtro, Luna o paisaje)."""
    datos = request.get_json(silent=True) or {}
    objetivo = str(datos.get("objetivo", "paisaje"))
    if objetivo not in foto_dia.OBJETIVOS:
        return jsonify({"ok": False, "error": _("Objetivo desconocido")}), 400
    falta = _falta_filtro_solar(datos, objetivo)
    if falta:
        return falta
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("flats"), flats.trabajo_flats), (N_("centrado"), centrado.trabajo_centrado),
                            (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    ultimas = _config_foto_dia()

    def _al_terminar(estado):
        # Solo se recuerda una exposición que llegó cerca del nivel buscado (ni saturada ni a oscuras)
        objetivo_nivel = foto_dia.OBJETIVOS[objetivo]["nivel"]
        if not estado["error"] and estado["exposicion"] and not estado["saturada"]                 and estado["nivel"] is not None and estado["nivel"] >= 0.5 * objetivo_nivel:
            _guardar_en_config("FotoDia", {f"exposicion_{objetivo}": f"{estado['exposicion']:.6f}"})
    try:
        foto_dia.trabajo_foto_dia.iniciar(camara, objetivo, _dispositivos()["binning"],
                                          exposicion_inicial=ultimas.get(objetivo), montura=montura,
                                          ruta_fits=RUTA_IMAGEN, ruta_web=RUTA_IMAGEN_WEB,
                                          al_terminar=_al_terminar, voz=voz, campo=_campo_foto_dia(datos),
                                          compensacion=_compensacion_foto_dia)
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    nombre_objetivo = foto_dia.OBJETIVOS[objetivo]["nombre"]
    voz.decir(_("Foto de día de {nombre}", nombre=_(nombre_objetivo)), categoria="capturas")
    return jsonify({"ok": True, "objetivo": objetivo, "exposicion_inicial": ultimas.get(objetivo)})


@app.route('/foto-dia/estado')
def foto_dia_estado():
    e = foto_dia.trabajo_foto_dia.estado()
    e["ultimas"] = {k: {"s": v, "texto": foto_dia.formatear_exposicion(v)} for k, v in _config_foto_dia().items() if v}
    return jsonify(e)


# ───────────────────────── Calibración del color con algo blanco ─────────────────────────
def _balance_actual():
    """Balance de luz de día en uso, con de dónde sale (para la pantalla Calibración)."""
    b = foto_dia.leer_balance_luz_dia()
    if b is None:
        return dict(foto_dia.BALANCE_DEFECTO, origen="típico", fecha="", calibrado=False)
    return dict(b, calibrado=b.get("origen") == foto_dia.ORIGEN_BLANCO)


@app.route('/color/calibrar', methods=["POST"])
def color_calibrar():
    """Foto de algo blanco al Sol: su gris da el balance de luz de día (foto_dia.TrabajoBalanceBlanco)."""
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("flats"), flats.trabajo_flats), (N_("centrado"), centrado.trabajo_centrado),
                            (N_("foto continua"), foto_continua.trabajo_continuo), (N_("foto de día"), foto_dia.trabajo_foto_dia),
                            (N_("timelapse"), foto_dia.trabajo_timelapse), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    try:
        foto_dia.trabajo_balance_blanco.iniciar(camara, _dispositivos()["binning"])
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    voz.decir(_("Calibrando el color con el blanco"), categoria="capturas")
    return jsonify({"ok": True})


@app.route('/color/estado')
def color_estado():
    return jsonify({"trabajo": foto_dia.trabajo_balance_blanco.estado(), "balance": _balance_actual()})


@app.route('/color/olvidar', methods=["POST"])
def color_olvidar():
    """Borra el balance guardado: se vuelve al típico hasta la próxima calibración (o la próxima Luna)."""
    ok = foto_dia.olvidar_balance_luz_dia()
    return jsonify({"ok": ok, "balance": _balance_actual()}), (200 if ok else 500)


# ───────────────────────── Modo en vivo de día (SDK nativo de la cámara) ─────────────────────────
@app.route('/vivo/iniciar', methods=["POST"])
def vivo_iniciar():
    """
    Imagen casi continua para centrar y enfocar de día (vivo_dia.py). JSON: {objetivo, campo (%), noche}.
    De noche (noche = true) solo para enfocar una estrella con el modo enfoque: va como un paisaje (sin
    seguimiento solar ni lunar) y vivo_dia pone la ganancia de noche y hasta 2 s por fotograma.
    """
    datos = request.get_json(silent=True) or {}
    objetivo = str(datos.get("objetivo", "paisaje"))
    noche = bool(datos.get("noche"))
    if objetivo not in foto_dia.OBJETIVOS or (noche and objetivo != "paisaje"):
        return jsonify({"ok": False, "error": _("Objetivo desconocido")}), 400
    falta = _falta_filtro_solar(datos, objetivo)
    if falta:
        return falta
    if noche and not enfoque.activo():
        return jsonify({"ok": False, "error": _("De noche el modo en vivo es para enfocar: enciende «Enfoque: solo verde»")}), 409
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("flats"), flats.trabajo_flats), (N_("centrado"), centrado.trabajo_centrado),
                            (N_("foto continua"), foto_continua.trabajo_continuo), (N_("foto de día"), foto_dia.trabajo_foto_dia),
                            (N_("timelapse"), foto_dia.trabajo_timelapse), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento),
                            (N_("calibración del color"), foto_dia.trabajo_balance_blanco)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    if not camara_sdk.es_sdk(_dispositivos()["driver_camara"]):
        return jsonify({"ok": False, "error": _("El modo en vivo necesita la cámara por SDK: elige en Configuración "
                                                "un driver «{driver}»", driver=_(camara_sdk.NOMBRE_DRIVER))}), 409
    # Seguimiento solar/lunar como en la foto de día; la web lo devuelve a sidéreo al salir del modo día
    seguimiento_montura = None
    conf = foto_dia.OBJETIVOS[objetivo]
    if conf["seguimiento"] and montura.esta_conectado() and foto_dia.poner_seguimiento(montura, conf["seguimiento"]):
        seguimiento_montura = conf["seguimiento"]
    try:
        vivo_dia.trabajo_vivo.iniciar(camara, objetivo, _campo_foto_dia(datos), compensacion=_compensacion_foto_dia, voz=voz)
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    nombre_objetivo = N_("enfoque con estrella") if noche else conf["nombre"]
    voz.decir(_("En vivo: {nombre}", nombre=_(nombre_objetivo)), categoria="capturas")
    return jsonify({"ok": True, "seguimiento": seguimiento_montura})


def _soltar_camara_del_vivo(para, espera_s=20):
    """
    Si el modo en vivo tiene la cámara, lo para y espera a que la devuelva a la app (cierra
    el SDK y reconecta el driver). Si está grabando un vídeo no lo toca. Devuelve True si la
    cámara queda libre. El 19-nov el centrado tras el GoTo de la guía falló dos veces con «la
    cámara está en uso por el modo en vivo»: el vivo del enfoque seguía en marcha.
    """
    trabajo = vivo_dia.trabajo_vivo
    if not trabajo.en_curso:
        return True
    if trabajo.estado().get("grabacion"):
        log.info("El modo en vivo está grabando: no se para para %s", para)
        return False
    log.info("Parando el modo en vivo para %s", para)
    trabajo.parar()
    trabajo.esperar(espera_s)
    return not trabajo.en_curso


@app.route('/vivo/parar', methods=["POST"])
def vivo_parar():
    """Para el modo en vivo. Con {esperar: true} responde cuando la cámara ha vuelto a la app."""
    datos = request.get_json(silent=True) or {}
    if datos.get("esperar"):
        vivo_dia.trabajo_vivo.parar()
        vivo_dia.trabajo_vivo.esperar(20)
        return jsonify({"ok": not vivo_dia.trabajo_vivo.en_curso})
    vivo_dia.trabajo_vivo.parar()
    return jsonify({"ok": True})


@app.route('/vivo/estado')
def vivo_estado():
    return jsonify(vivo_dia.trabajo_vivo.estado())


@app.route('/enfoque', methods=["GET", "POST"])
def enfoque_modo():
    """Modo «solo verde» para enfocar con la Bahtinov (enfoque.py): GET → {activo}; POST {activo} lo cambia."""
    if request.method == "POST":
        datos = request.get_json(silent=True) or {}
        enfoque.poner(bool(datos.get("activo")))
        print(f"🔍 Modo enfoque (solo verde) {'activado' if enfoque.activo() else 'desactivado'}")
    return jsonify({"activo": enfoque.activo()})


# ───────────────────────── Enfocador motorizado y autoenfoque ─────────────────────────
# enfocador.py (el motor por ASCOM) y autoenfoque.py (curva en V y Bahtinov con lo que mide el vivo)

def _enfocador_no_configurado():
    return jsonify({"ok": False, "error": _("No hay enfocador: elígelo en Configuración")}), 409


@app.route('/enfocador/estado')
def enfocador_estado():
    """Posición, temperatura y el autoenfoque en curso, para el panel de Cámara."""
    conf = enfocador.leer_config()
    salida = {"configurado": bool(conf["driver"]), "driver": conf["driver"], "paso": conf["paso_curva"],
              "holgura": conf["holgura"], "calibrado": conf["calibrado"],
              "autoenfoque": autoenfoque.trabajo.estado(), "guardados": autoenfoque.leer_guardados(),
              "vivo": vivo_dia.trabajo_vivo.en_curso, "enfoque": enfoque.activo()}
    if conf["driver"]:
        try:
            salida["motor"] = motor_enfoque.estado()
        except ErrorHardware as e:
            salida["error"] = str(e)
    salida["conectado"] = enfocador_com.esta_conectado()
    return jsonify(salida)


@app.route('/enfocador/mover', methods=["POST"])
def enfocador_mover():
    """{pasos}: relativo a donde está; {posicion}: absoluto. Responde sin esperar a que acabe."""
    if not enfocador.configurado():
        return _enfocador_no_configurado()
    if autoenfoque.trabajo.en_curso:
        return jsonify({"ok": False, "error": _("El autoenfoque está moviendo el enfocador; páralo antes")}), 409
    datos = request.get_json(silent=True) or {}
    try:
        if "posicion" in datos:
            destino = int(float(datos["posicion"]))
            orden = lambda f: enfocador.empezar_movimiento(f, destino)
        else:
            pasos = int(float(datos.get("pasos", 0)))
            orden = lambda f: enfocador.empezar_movimiento(f, int(f.Position) + pasos)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Número de pasos no válido")}), 400
    try:
        destino = enfocador_com.ejecutar(orden, timeout=15)
    except ErrorHardware as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "destino": destino})


@app.route('/enfocador/parar', methods=["POST"])
def enfocador_parar():
    autoenfoque.trabajo.parar()
    if enfocador_com.esta_conectado():
        motor_enfoque.parar()
    return jsonify({"ok": True})


@app.route('/enfocador/ir-guardado', methods=["POST"])
def enfocador_ir_guardado():
    """{tipo: noche|sol|luna}: al foco que dejó el último autoenfoque de ese tipo, llegando desde abajo."""
    if not enfocador.configurado():
        return _enfocador_no_configurado()
    if autoenfoque.trabajo.en_curso:
        return jsonify({"ok": False, "error": _("El autoenfoque está moviendo el enfocador; páralo antes")}), 409
    tipo = str((request.get_json(silent=True) or {}).get("tipo", ""))
    guardado = autoenfoque.leer_guardados().get(tipo)
    if not guardado:
        return jsonify({"ok": False, "error": _("Todavía no hay un foco guardado de ese tipo")}), 404
    conf = enfocador.leer_config()
    destino = int(guardado["posicion"])
    sobrepaso = conf["holgura"] + conf["paso_curva"]

    def ir():
        try:
            motor_enfoque.mover(max(0, destino - sobrepaso))
            motor_enfoque.mover(destino)
        except Exception as e:
            log.warning("Enfocador: no se pudo ir al foco guardado %s: %s", destino, e)
    threading.Thread(target=ir, name="enfocador-ir", daemon=True).start()
    return jsonify({"ok": True, "destino": destino})


@app.route('/enfocador/autoenfoque', methods=["POST"])
def enfocador_autoenfoque():
    """{metodo: auto|curva|bahtinov|calibrar}. Necesita el vivo en marcha con «Enfoque: solo verde»: mide con él.
    «calibrar» mide el paso de la curva y la holgura y los guarda en [Enfocador]."""
    if not enfocador.configurado():
        return _enfocador_no_configurado()
    if not (vivo_dia.trabajo_vivo.en_curso and enfoque.activo()):
        return jsonify({"ok": False, "error": _("Enciende «Enfoque: solo verde» y pulsa «En vivo»: el autoenfoque mide con la imagen en vivo")}), 409
    metodo = str((request.get_json(silent=True) or {}).get("metodo", "auto"))
    try:
        autoenfoque.trabajo.iniciar(motor_enfoque, enfocador.leer_config(), metodo=metodo,
                                    objetivo=vivo_dia.trabajo_vivo.objetivo, voz=voz,
                                    vivo_activo=lambda: vivo_dia.trabajo_vivo.en_curso,
                                    guardar_config=lambda valores: _guardar_en_config("Enfocador", valores))
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True})


@app.route('/vivo/imagen')
def vivo_imagen():
    """
    Último fotograma del modo en vivo (JPG pequeño); 204 si aún no hay ninguno. Con
    ?despues=<versión> espera (hasta 3 s) a que haya uno más nuevo que el que ya tiene la web.
    """
    try:
        despues = int(request.args["despues"]) if "despues" in request.args else None
    except ValueError:
        despues = None
    version, jpg = vivo_dia.trabajo_vivo.imagen(despues=despues)
    if jpg is None:
        return ("", 204)
    respuesta = app.response_class(jpg, mimetype="image/jpeg")
    respuesta.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    respuesta.headers["X-Vivo-Version"] = str(version)
    return respuesta


@app.route('/camara/luna-anotada')
def camara_luna_anotada():
    """
    Mares, cráteres y montes de la Luna sobre la foto que enseña Cámara (luna_anotada.py), en
    píxeles de su JPG: el mismo formato que las anotaciones de la galería. Con ?vivo=1, el
    último fotograma del modo en vivo (la web lo pide cada pocos segundos: la Luna apenas se
    mueve entre fotogramas); si no, la foto de static/captura.jpg. La misma foto pedida otra
    vez no se vuelve a calcular.
    """
    obs = firma.datos_observatorio()
    try:
        if request.args.get("vivo") == "1":
            version, jpg = vivo_dia.trabajo_vivo.imagen()
            if jpg is None:
                return jsonify({"ok": False, "mensaje": _("Todavía no hay imagen del modo en vivo.")}), 409
            clave, instante = ("vivo", version), time.time()
        else:
            if not os.path.exists(RUTA_IMAGEN_WEB):
                return jsonify({"ok": False, "mensaje": _("No hay ninguna foto; haz una foto primero.")}), 409
            est = os.stat(RUTA_IMAGEN_WEB)
            with open(RUTA_IMAGEN_WEB, "rb") as f:
                jpg = f.read()
            foto = _foto_en_pantalla() or {}
            clave, instante = ("foto", est.st_size, est.st_mtime_ns), foto.get("instante") or est.st_mtime
        return jsonify(luna_anotada.objetos_camara(jpg, clave, instante, (obs["latitud"], obs["longitud"])))
    except luna_anotada.ErrorLuna as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error anotando la Luna en Cámara")
        return jsonify({"ok": False, "mensaje": _("No se pudo anotar: {e}", e=e)}), 500


# ───────────────────────── Vídeo desde el modo en vivo y apilado de los mejores fotogramas ─────────────────────────
def _config_video():
    """[Video] de config.ini: cadencia al grabar, % de fotogramas que se apilan, afinado, duración y carpeta."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")

    def _num(clave, defecto, tipo=float):
        try:
            return tipo(cfg.get("Video", clave, fallback=defecto))
        except ValueError:
            return defecto
    return {"fps": _num("fps", vivo_dia.FPS_GRABACION_DEFECTO), "mejores_pct": _num("mejores_pct", apilado_video.MEJORES_PCT_DEFECTO),
            "nitidez": _num("nitidez", apilado_video.NITIDEZ_DEFECTO), "duracion_s": _num("duracion_s", 120, int),
            "carpeta": cfg.get("Video", "carpeta", fallback=grabador_video.CARPETA_VIDEOS).strip() or grabador_video.CARPETA_VIDEOS,
            "rotacion_campo": apilado_video.modo_rotacion(cfg.get("Video", "rotacion_campo", fallback=""))}


def _modo_montura():
    """
    «altacimutal», «ecuatorial» o «ecuatorial_alemana» según la montura (ASCOM AlignmentMode); None si
    no está conectada o el driver no lo dice. Con una ecuatorial el campo no gira y el vídeo no se corrige.
    """
    if not montura.esta_conectado():
        return None
    try:
        return MODOS_MONTURA.get(int(montura.ejecutar(lambda tel: tel.AlignmentMode, timeout=3, conectar=False)))
    except Exception as e:
        log.info("Modo de la montura desconocido (AlignmentMode): %s", e)
        return None


def _contexto_rotacion_video():
    """
    Ubicación, orientación de la cámara y modo de la montura actuales, y la opción [Video] rotacion_campo:
    con ellos se decide y se calcula la rotación de campo del vídeo.
    """
    import orientacion_camara
    return {"observatorio": list(_observatorio()), "orientacion": orientacion_camara.ultima(),
            "modo_montura": _modo_montura(), "rotacion_campo": _config_video()["rotacion_campo"]}


def _meta_rotacion_video():
    """Lo que se guarda en el .json del vídeo para corregir después su rotación de campo."""
    c = _contexto_rotacion_video()
    meta = {"observatorio": c["observatorio"], "modo_montura": c["modo_montura"]}
    if c["orientacion"] and c["orientacion"].get("H"):
        meta.update({"H_camara": c["orientacion"]["H"], "binning_foto": c["orientacion"].get("binning_foto", 1)})
    return meta


@app.route('/vivo/grabar', methods=["POST"])
def vivo_grabar():
    """{activar: bool, duracion_s}: graba un SER (RAW16, binning 1, el recorte del vivo) mientras dura el modo en vivo."""
    datos = request.get_json(silent=True) or {}
    conf = _config_video()
    if not datos.get("activar"):
        vivo_dia.trabajo_vivo.parar_grabacion()
        return jsonify({"ok": True})
    try:
        duracion = max(0, int(datos.get("duracion_s", conf["duracion_s"])))
    except (TypeError, ValueError):
        duracion = conf["duracion_s"]
    try:
        vivo_dia.trabajo_vivo.grabar(duracion, fps=conf["fps"], carpeta=conf["carpeta"], extra_meta=_meta_rotacion_video())
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    voz.decir(_("Grabando vídeo"), categoria="capturas")
    return jsonify({"ok": True, "config": conf})


def _ruta_video(nombre):
    nombre = os.path.basename(str(nombre or ""))
    if not nombre:
        return None
    if not nombre.lower().endswith(".ser"):
        nombre += ".ser"
    ruta = os.path.join(_config_video()["carpeta"], nombre)
    return ruta if os.path.isfile(ruta) else None


def _nombre_apilado_video(nombre, meta):
    """Nombre base del JPG de la galería que sale de apilar el vídeo `nombre`."""
    objetivo = (meta or {}).get("objetivo") or ""
    objeto = foto_dia.OBJETIVOS.get(objetivo, {}).get("nombre", nombre.split("_")[0] or "Video")
    objeto = objeto[:1].upper() + objeto[1:]
    fecha = apilado_video.fecha_de_nombre(nombre, meta)
    return objeto, f"{editor_fotos.nombre_archivo_objeto(objeto)}_{fecha:%Y%m%d_%H%M%S}_video"


def _orden_videos(carpeta):
    """Los .ser de la carpeta, del más reciente al más antiguo por la fecha del nombre (Objeto_AAAAMMDD_HHMMSS).
    Por el nombre entero, los del Sol iban siempre antes que los de la Luna (26-nov: el de la Luna no salía
    entre los tres del panel de Cámara)."""
    def clave(f):
        m = re.search(r"(\d{8}_\d{6})\.ser$", f, re.IGNORECASE)
        if m:
            return m.group(1)
        try:
            return time.strftime("%Y%m%d_%H%M%S", time.localtime(os.path.getmtime(os.path.join(carpeta, f))))
        except OSError:
            return ""
    return sorted((f for f in os.listdir(carpeta) if f.lower().endswith(".ser")), key=clave, reverse=True)


@app.route('/videos')
def videos_lista():
    """Los SER grabados (más recientes primero), el espacio libre y el estado del apilado."""
    conf = _config_video()
    lista = []
    if os.path.isdir(conf["carpeta"]):
        for f in _orden_videos(conf["carpeta"]):
            ruta = os.path.join(conf["carpeta"], f)
            try:
                info = apilado_video.info_video(ruta)
            except apilado_video.ErrorVideo as e:
                info = {"nombre": f[:-4], "error": str(e), "mb": round(os.path.getsize(ruta) / 1e6, 1), "fecha": os.path.getmtime(ruta)}
            __, base = _nombre_apilado_video(info["nombre"], apilado_video.leer_meta(ruta))
            info["apilado"] = base + ".jpg" if os.path.isfile(os.path.join("static", "fotos", base + ".jpg")) else None
            info["reafinable"] = apilado_video.hay_apilado(ruta)
            lista.append(info)
    libre = grabador_video.espacio_libre(conf["carpeta"])
    return jsonify({"videos": lista, "carpeta": conf["carpeta"], "libre_gb": None if libre is None else round(libre / 1024 ** 3, 1),
                    "config": conf, "apilado": apilado_video.trabajo_apilado_video.estado()})


def _guardar_apilado_video_en_galeria(nombre, rgb8, cubo16, info, fotograma=None, instante=None):
    """
    El apilado de un vídeo (RGB uint8 revelado y cubo lineal uint16, en la orientación del SDK)
    a la galería como una foto de día más: JPG firmado con el giro de Cámara y FITS en color
    (3 planos) en crudos/. Devuelve {"archivo"}.
    Con `fotograma` (índice) es un fotograma suelto guardado desde el visor: se nombra con su hora
    (`instante`, UTC) y el FITS no apunta al vídeo, para que el editor de día revele el fotograma y
    no el apilado del vídeo.
    """
    import orientacion_camara
    meta_v = info.get("meta") or {}
    objeto, base = _nombre_apilado_video(nombre, meta_v)
    if fotograma is not None:
        fecha = datetime.fromtimestamp(instante) if instante else apilado_video.fecha_de_nombre(nombre, meta_v)
        raiz = editor_fotos.nombre_archivo_objeto(objeto)
        base = f"{raiz}_{fecha:%Y%m%d_%H%M%S}"
        while os.path.exists(os.path.join("static", "fotos", base + ".jpg")):   # varios fotogramas del mismo segundo
            fecha += timedelta(seconds=1)
            base = f"{raiz}_{fecha:%Y%m%d_%H%M%S}"
    orientacion = meta_v.get("orientacion") or orientacion_camara.leer_sdk()["transformacion"]
    bgr = cv2.cvtColor(vivo_dia.a_orientacion_ascom(rgb8, orientacion), cv2.COLOR_RGB2BGR)
    imagen = giro_camara.aplicar(bgr, giro_camara.leer())
    cubo = np.stack([vivo_dia.a_orientacion_ascom(cubo16[..., i], orientacion) for i in range(3)])
    ruta_jpg = os.path.join("static", "fotos", base + ".jpg")
    ruta_crudo = os.path.join(CARPETA_CRUDOS_GALERIA, base + ".fits")
    os.makedirs(CARPETA_CRUDOS_GALERIA, exist_ok=True)
    exposicion = float(meta_v.get("exposicion_s") or 0.0)
    hdu = fits.PrimaryHDU(cubo)
    hdu.header["EXPTIME"] = (exposicion, "Exposicion de cada fotograma (s)")
    hdu.header["XBINNING"] = hdu.header["YBINNING"] = int(meta_v.get("binning") or 1)
    hdu.header["XPIXSZ"] = hdu.header["YPIXSZ"] = (float(meta_v.get("px_um") or 3.76), "Tamano de pixel (um)")
    hdu.header["MODO"] = ("video", "Apilado de los mejores fotogramas de un video")
    hdu.header["OBJETIVO"] = (str(meta_v.get("objetivo") or ""), "Sol, luna o paisaje")
    hdu.header["NFRAMES"] = (int(info["frames"]), "Fotogramas del video")
    hdu.header["NUSADOS"] = (int(info["usados"]), "Fotogramas apilados")
    if fotograma is None:
        hdu.header["VIDEO"] = (str(nombre)[:60], "Fichero SER de origen")
    else:
        hdu.header["VIDEOORG"] = (str(nombre)[:60], "Video del que sale el fotograma")
        hdu.header["FOTOGRAM"] = (int(fotograma), "Fotograma del video (desde 0)")
    if meta_v.get("ganancia") is not None:
        hdu.header["GAIN"] = (int(meta_v["ganancia"]), "Ganancia de la camara")
    hdu.writeto(ruta_crudo, overwrite=True)
    meta = apilado.metadatos_firma(None, None, int(info["usados"]), exposicion)
    fecha = apilado_video.fecha_de_nombre(nombre, meta_v)
    video = {"nombre": nombre, "frames": info["frames"], "usados": info["usados"], "pct": info["pct"]}
    if fotograma is not None:
        fecha = datetime.fromtimestamp(instante) if instante else fecha
        video = {"nombre": nombre, "frames": info["frames"], "fotograma": int(fotograma)}
    meta.update({"objeto": objeto, "fecha": fecha, "tipo": catalogo_offline.categoria_objeto(objeto),
                 "video": video,
                 "ajustes_dia": {k: v for k, v in (info.get("ajustes") or {}).items() if k != "firma"},
                 "giro": giro_camara.leer()})
    _firmar_y_guardar_en_galeria(imagen, ruta_jpg, meta, base)
    return {"archivo": base + ".jpg"}


@app.route('/videos/apilar', methods=["POST"])
def videos_apilar():
    """{nombre, pct, nitidez}: apila los mejores fotogramas del SER en segundo plano y lo deja en la galería."""
    datos = request.get_json(silent=True) or {}
    ruta = _ruta_video(datos.get("nombre"))
    if ruta is None:
        return jsonify({"ok": False, "error": _("Vídeo desconocido")}), 404
    conf = _config_video()
    try:
        pct = max(1.0, min(100.0, float(datos.get("pct", conf["mejores_pct"]))))
    except (TypeError, ValueError):
        pct = conf["mejores_pct"]
    nombre = os.path.splitext(os.path.basename(ruta))[0]
    try:
        apilado_video.trabajo_apilado_video.iniciar(
            ruta, lambda rgb8, cubo16, info: _guardar_apilado_video_en_galeria(nombre, rgb8, cubo16, info),
            pct=pct, ajustes={"nitidez": conf["nitidez"], "exposicion": _compensacion_foto_dia()},
            contexto=dict(_contexto_rotacion_video(), rotacion_campo=apilado_video.modo_rotacion(
                datos.get("rotacion_campo") or conf["rotacion_campo"])))
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    log.info("Apilado del vídeo %s: mejores %.0f %% (los ajustes del revelado se cambian en la galería)", nombre, pct)
    return jsonify({"ok": True, "estado": apilado_video.trabajo_apilado_video.estado()})


@app.route('/videos/apilar/estado')
def videos_apilar_estado():
    return jsonify(apilado_video.trabajo_apilado_video.estado())


@app.route('/videos/apilar/cancelar', methods=["POST"])
def videos_apilar_cancelar():
    apilado_video.trabajo_apilado_video.cancelar()
    return jsonify({"ok": True})


@app.route('/videos/borrar', methods=["POST"])
def videos_borrar():
    """{nombre}: borra el SER y su .json (no el apilado de la galería)."""
    datos = request.get_json(silent=True) or {}
    ruta = _ruta_video(datos.get("nombre"))
    if ruta is None:
        return jsonify({"ok": False, "error": _("Vídeo desconocido")}), 404
    nombre = os.path.splitext(os.path.basename(ruta))[0]
    e = apilado_video.trabajo_apilado_video.estado()
    if e["en_curso"] and e["nombre"] == nombre:
        return jsonify({"ok": False, "error": _("Ese vídeo se está apilando ahora")}), 409
    g = vivo_dia.trabajo_vivo.estado().get("grabacion")
    if g and g.get("nombre") == nombre:
        return jsonify({"ok": False, "error": _("Ese vídeo se está grabando ahora")}), 409
    visor_video.trabajo_analisis.quitar(ruta)            # si se está analizando, suelta el SER antes de borrarlo
    base_video = os.path.splitext(ruta)[0]
    for r in [ruta, base_video + ".json", base_video + ".apilado.npy", base_video + ".apilado.json"] + visor_video.archivos_auxiliares(ruta):
        try:
            os.remove(r)
        except FileNotFoundError:
            pass
        except OSError as err:
            return jsonify({"ok": False, "error": _("No se pudo borrar: {e}", e=err)}), 500
    log.info("Vídeo borrado: %s", nombre)
    return jsonify({"ok": True})


# ─── Visor de vídeos (visor_video.py): los SER en la galería, fotograma a fotograma ───

def _videos_galeria():
    """Los vídeos grabados como tarjetas de la galería: nombre, objeto, tipo, duración, tamaño y su apilado."""
    carpeta = _config_video()["carpeta"]
    lista = []
    if not os.path.isdir(carpeta):
        return lista
    g = vivo_dia.trabajo_vivo.estado().get("grabacion")
    for f in sorted(os.listdir(carpeta)):
        if not f.lower().endswith(".ser"):
            continue
        ruta = os.path.join(carpeta, f)
        nombre = f[:-4]
        meta = apilado_video.leer_meta(ruta)
        try:
            info = apilado_video.info_video(ruta)
        except apilado_video.ErrorVideo as e:
            info = {"error": str(e), "frames": 0, "duracion_s": None}
        objeto, base = _nombre_apilado_video(nombre, meta)
        lista.append({"nombre": nombre, "objeto": objeto, "tipo": catalogo_offline.categoria_objeto(objeto) or SIN_TIPO,
                      "frames": info.get("frames") or 0, "duracion_s": info.get("duracion_s"), "error": info.get("error"),
                      "gb": round(os.path.getsize(ruta) / 1e9, 3),
                      "grabando": bool(g and g.get("nombre") == nombre),
                      "apilado": base + ".jpg" if os.path.isfile(os.path.join("static", "fotos", base + ".jpg")) else None})
    return lista


def _video_de_foto(carpeta, nombre):
    """{"nombre", "fotograma"} del vídeo del que sale una foto de la galería, si el SER sigue en el mini PC; None si no."""
    try:
        with open(os.path.join(carpeta, os.path.splitext(nombre)[0] + ".json"), encoding="utf-8") as f:
            video = (json.load(f) or {}).get("video") or {}
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(video, dict) or not video.get("nombre") or _ruta_video(video["nombre"]) is None:
        return None
    return {"nombre": video["nombre"], "fotograma": video.get("fotograma")}


@app.route('/galeria/video/<nombre>')
def galeria_video(nombre):
    """El visor de un vídeo: fotograma a fotograma, con la nitidez y lo que cruza por delante."""
    if 'usuario' not in session:
        return redirect(url_for('login'))
    ruta = _ruta_video(nombre)
    if ruta is None:
        return redirect(url_for('galeria'))
    nombre = os.path.splitext(os.path.basename(ruta))[0]
    try:
        info = apilado_video.info_video(ruta)
    except apilado_video.ErrorVideo as e:
        info = {"nombre": nombre, "error": str(e), "frames": 0}
    meta = apilado_video.leer_meta(ruta)
    objeto, base = _nombre_apilado_video(nombre, meta)
    info.update({"objeto": objeto, "gb": round(os.path.getsize(ruta) / 1e9, 3),
                 "apilado": base + ".jpg" if os.path.isfile(os.path.join("static", "fotos", base + ".jpg")) else None})
    try:
        inicial = max(0, min(int(info.get("frames") or 1) - 1, int(request.args.get("f", 0))))
    except ValueError:
        inicial = 0
    return render_template("visor_video.html", video=info, inicial=inicial, lado=visor_video.LADO_FOTOGRAMA)


def _ruta_video_legible(nombre):
    """(ruta del SER, None) si se puede leer ya (no se está grabando); si no, (None, respuesta de error)."""
    ruta = _ruta_video(nombre)
    if ruta is None:
        return None, (jsonify({"ok": False, "error": _("Vídeo desconocido")}), 404)
    g = vivo_dia.trabajo_vivo.estado().get("grabacion")
    if g and g.get("nombre") == os.path.splitext(os.path.basename(ruta))[0]:
        return None, (jsonify({"ok": False, "error": _("Ese vídeo se está grabando ahora")}), 409)
    return ruta, None


@app.route('/videos/fotograma/<nombre>/<int:i>')
def videos_fotograma(nombre, i):
    """Un fotograma en JPG (?lado= lado mayor en px). No cambia: el navegador lo guarda y al volver atrás no se pide otra vez."""
    ruta, error = _ruta_video_legible(nombre)
    if error:
        return error
    try:
        lado = int(request.args.get("lado", visor_video.LADO_FOTOGRAMA))
    except ValueError:
        lado = visor_video.LADO_FOTOGRAMA
    try:
        datos = visor_video.a_jpg(visor_video.fotograma_bgr(ruta, i, lado, giro_camara.leer()))
    except (visor_video.ErrorVisor, apilado_video.ErrorVideo) as e:
        return jsonify({"ok": False, "error": str(e)}), 404
    r = Response(datos, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "private, max-age=86400"
    return r


@app.route('/videos/miniatura/<nombre>')
def videos_miniatura(nombre):
    """La miniatura de la tarjeta de la galería (se hace la primera vez y se guarda junto al SER)."""
    ruta, error = _ruta_video_legible(nombre)
    if error:
        return send_file("static/esperando.png", mimetype="image/png")
    try:
        mini = visor_video.miniatura(ruta, giro_camara.leer())
    except (visor_video.ErrorVisor, apilado_video.ErrorVideo, OSError) as e:
        log.warning("Miniatura de %s: %s", nombre, e)
        return send_file("static/esperando.png", mimetype="image/png")
    r = send_file(os.path.abspath(mini), mimetype="image/jpeg")
    r.headers["Cache-Control"] = "private, max-age=3600"
    return r


@app.route('/videos/analisis/<nombre>', methods=["GET", "POST"])
def videos_analisis(nombre):
    """
    GET: estado del análisis (nitidez y sucesos) y, si está hecho, el resultado con la posición de
    cada suceso en la imagen que se ve. POST: lo pide (se hace en segundo plano, uno detrás de otro).
    """
    ruta, error = _ruta_video_legible(nombre)
    if error:
        return error
    if request.method == "POST":
        visor_video.trabajo_analisis.pedir(ruta)
    e = visor_video.trabajo_analisis.estado(ruta)
    if e["estado"] == "hecho":
        r = visor_video.leer_analisis(ruta) or {}
        try:
            import orientacion_camara
            lector = apilado_video.LectorSER(ruta)
            ancho, alto = lector.ancho, lector.alto
            lector.cerrar()
            orientacion = apilado_video.leer_meta(ruta).get("orientacion") or orientacion_camara.leer_sdk()["transformacion"]
            encuadre = giro_camara.leer()
            for s in r.get("sucesos", []):
                s["px"], s["py"] = visor_video.a_pantalla(s["x"], s["y"], orientacion, ancho, alto, encuadre)
        except Exception:
            log.exception("Visor: no se pudieron situar los sucesos de %s", nombre)
        e["resultado"] = r
    return jsonify(dict(e, ok=True))


@app.route('/videos/guardar-fotograma', methods=["POST"])
def videos_guardar_fotograma():
    """{nombre, fotograma}: ese fotograma a la galería como una foto de día (JPG firmado + FITS en color)."""
    datos = request.get_json(silent=True) or {}
    ruta, error = _ruta_video_legible(datos.get("nombre"))
    if error:
        return error
    nombre = os.path.splitext(os.path.basename(ruta))[0]
    try:
        i = int(datos.get("fotograma"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Fotograma no válido")}), 400
    try:
        rgb, meta, instante = visor_video.fotograma_lineal(ruta, i)
        # Un fotograma suelto tiene el ruido de uno solo: sin afinado (el editor de día lo pone si se quiere)
        rgb8, cubo16, afinado = apilado_video.revelar(rgb, meta["negro"], meta["balance"],
                                                      ajustes={"nitidez": 0.0, "exposicion": _compensacion_foto_dia()})
        info = {"meta": meta, "frames": 1, "usados": 1, "pct": None, "ajustes": afinado["ajustes"]}
        r = _guardar_apilado_video_en_galeria(nombre, rgb8, cubo16, info, fotograma=i, instante=instante)
    except (visor_video.ErrorVisor, apilado_video.ErrorVideo) as e:
        return jsonify({"ok": False, "error": str(e)}), 404
    log.info("Fotograma %d del vídeo %s guardado en la galería como %s", i, nombre, r["archivo"])
    return jsonify({"ok": True, "archivo": r["archivo"],
                    "mensaje": _("Guardado en la galería como {archivo}", archivo=r["archivo"])})


@app.route('/timelapse/iniciar', methods=["POST"])
def timelapse_iniciar():
    """Serie de fotos de día: {"objetivo", "fotos", "intervalo"}."""
    datos = request.get_json(silent=True) or {}
    objetivo = str(datos.get("objetivo", "paisaje"))
    if objetivo not in foto_dia.OBJETIVOS:
        return jsonify({"ok": False, "error": _("Objetivo desconocido")}), 400
    falta = _falta_filtro_solar(datos, objetivo)
    if falta:
        return falta
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("flats"), flats.trabajo_flats),
                            (N_("centrado"), centrado.trabajo_centrado), (N_("foto de día"), foto_dia.trabajo_foto_dia),
                            (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    ultimas = _config_foto_dia()

    def _al_terminar(estado):
        objetivo_nivel = foto_dia.OBJETIVOS[objetivo]["nivel"]
        if estado["exposicion"] and estado["nivel"] is not None and estado["nivel"] >= 0.5 * objetivo_nivel:
            _guardar_en_config("FotoDia", {f"exposicion_{objetivo}": f"{estado['exposicion']:.6f}"})
    try:
        foto_dia.trabajo_timelapse.iniciar(camara, objetivo, _dispositivos()["binning"],
                                           total=datos.get("fotos", 100), intervalo=datos.get("intervalo", 10),
                                           exposicion_inicial=ultimas.get(objetivo), montura=montura,
                                           al_terminar=_al_terminar, voz=voz,
                                           raiz=ruta_absoluta(foto_dia.CARPETA_TIMELAPSE), campo=_campo_foto_dia(datos),
                                           compensacion=_compensacion_foto_dia)
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "carpeta": os.path.basename(foto_dia.trabajo_timelapse.carpeta)})


@app.route('/timelapse/estado')
def timelapse_estado():
    e = foto_dia.trabajo_timelapse.estado()
    e["carpeta"] = os.path.basename(e["carpeta"]) if e["carpeta"] else ""
    if e.get("video") and e["video"].get("carpeta"):
        e["video"]["carpeta"] = os.path.basename(e["video"]["carpeta"])
        e["video"]["ruta"] = os.path.basename(e["video"]["ruta"]) if e["video"].get("ruta") else ""
    e["anteriores"] = foto_dia.listar_timelapses(ruta_absoluta(foto_dia.CARPETA_TIMELAPSE))
    return jsonify(e)


@app.route('/timelapse/cancelar', methods=["POST"])
def timelapse_cancelar():
    foto_dia.trabajo_timelapse.cancelar()
    return jsonify({"mensaje": _("⏹️ Parando el timelapse...")})


@app.route('/timelapse/video', methods=["POST"])
def timelapse_video():
    """Monta el MP4 de una carpeta de timelapse: {"carpeta", "fps"}."""
    datos = request.get_json(silent=True) or {}
    nombre = os.path.basename(str(datos.get("carpeta", "")))
    carpeta = os.path.join(ruta_absoluta(foto_dia.CARPETA_TIMELAPSE), nombre)
    if not nombre or not os.path.isdir(carpeta):
        return jsonify({"ok": False, "error": _("Carpeta de timelapse desconocida")}), 404
    fps = max(1, min(60, int(datos.get("fps", 25))))
    # Ajustes de revelado y opciones: los de la petición o, si no vienen, los del último montaje
    import montaje_timelapse
    previo = montaje_timelapse.leer_resumen(carpeta)
    # «revelar»: con los ajustes del editor de día; sin la clave, como el último montaje (o las fotos tal cual)
    if "revelar" in datos:
        ajustes = montaje_timelapse.ajustes_validos(datos.get("ajustes") or {}) if datos.get("revelar") else None
    else:
        ajustes = montaje_timelapse.ajustes_validos(previo.get("ajustes"))
    alinear = bool(datos.get("alinear", previo.get("alinear", True)))
    quitar_tapadas = bool(datos.get("quitar_tapadas", previo.get("quitar_tapadas", True)))
    try:
        foto_dia.trabajo_timelapse.montar_video(carpeta, fps=fps, ajustes=ajustes, alinear=alinear, quitar_tapadas=quitar_tapadas)
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True})


def _carpeta_timelapse(nombre):
    """Ruta de la carpeta de un timelapse por su nombre, o None si no existe (sin salir de la raíz)."""
    nombre = os.path.basename(str(nombre or ""))
    carpeta = os.path.join(ruta_absoluta(foto_dia.CARPETA_TIMELAPSE), nombre)
    return carpeta if nombre and os.path.isdir(carpeta) else None


def _timelapses_galeria():
    """Los timelapses con al menos dos fotos, como tarjetas de la galería."""
    import montaje_timelapse
    lista = []
    for t in foto_dia.listar_timelapses(ruta_absoluta(foto_dia.CARPETA_TIMELAPSE), maximo=10000):
        if t["fotos"] < 2:
            continue
        objetivo = montaje_timelapse.objetivo_de_carpeta(t["carpeta"])
        nombre_objetivo = foto_dia.OBJETIVOS[objetivo]["nombre"] if objetivo in foto_dia.OBJETIVOS else objetivo
        objeto = _(nombre_objetivo)
        objeto = objeto[:1].upper() + objeto[1:]
        partes = t["carpeta"].split("_")
        carpeta = os.path.join(ruta_absoluta(foto_dia.CARPETA_TIMELAPSE), t["carpeta"])
        if os.path.isfile(os.path.join(carpeta, montaje_timelapse.MINIATURA_VIDEO)):
            t = dict(t, miniatura=montaje_timelapse.MINIATURA_VIDEO)      # la del vídeo, no la última foto
        lista.append(dict(t, objeto=objeto, tipo=catalogo_offline.categoria_objeto(objeto) or SIN_TIPO,
                          fecha=partes[0] if len(partes) > 1 else "", hora=partes[1] if len(partes) > 2 else ""))
    return lista


@app.route('/galeria/timelapse/<nombre>')
def galeria_timelapse(nombre):
    """Página de un timelapse: el vídeo y los ajustes del revelado para rehacerlo."""
    if 'usuario' not in session:
        return redirect(url_for('login'))
    import montaje_timelapse
    carpeta = _carpeta_timelapse(nombre)
    if carpeta is None:
        return redirect(url_for('galeria'))
    nombre = os.path.basename(carpeta)
    fotos = foto_dia.fotos_timelapse(carpeta)
    resumen = montaje_timelapse.leer_resumen(carpeta)
    video = montaje_timelapse.video_de(carpeta)
    t = next((x for x in _timelapses_galeria() if x["carpeta"] == nombre), {"objeto": nombre})
    return render_template("timelapse.html", nombre=nombre, objeto=t.get("objeto", nombre), fotos=len(fotos),
                           video=video, reproducible=montaje_timelapse.reproducible(carpeta, video), resumen=resumen,
                           ajustes=editor_dia.revelado_dia.normalizar(resumen.get("ajustes")), revelar=resumen.get("ajustes") is not None,
                           limites=editor_dia.revelado_dia.LIMITES, muestra=montaje_timelapse.foto_de_muestra(carpeta, fotos),
                           es_disco=montaje_timelapse.objetivo_de_carpeta(nombre) in ("sol", "luna"),
                           es_sol=montaje_timelapse.objetivo_de_carpeta(nombre) == "sol")


@app.route('/timelapse/vista/<nombre>', methods=["POST"])
def timelapse_vista(nombre):
    """JPG del primer fotograma útil, centrado y, con {"revelar": true}, revelado con {"ajustes": {...}} (≤ 900 px)."""
    if 'usuario' not in session:
        return jsonify({"ok": False}), 401
    import montaje_timelapse
    carpeta = _carpeta_timelapse(nombre)
    if carpeta is None:
        return jsonify({"ok": False, "error": _("Carpeta de timelapse desconocida")}), 404
    datos = request.get_json(silent=True) or {}
    muestra = montaje_timelapse.foto_de_muestra(carpeta, foto_dia.fotos_timelapse(carpeta))
    img = cv2.imread(os.path.join(carpeta, muestra)) if muestra else None
    if img is None:
        return jsonify({"ok": False, "error": _("No hay fotos en este timelapse")}), 404
    # Con el disco centrado, como saldrá en el vídeo
    resumen = montaje_timelapse.leer_resumen(carpeta)
    if montaje_timelapse.objetivo_de_carpeta(nombre) in ("sol", "luna") and datos.get("alinear", resumen.get("alinear", True)):
        radio = resumen.get("radio_px") or montaje_timelapse.radio_de_la_serie([img])
        pos = montaje_timelapse.localizar(img, radio) if radio else None
        if pos is not None:
            img = montaje_timelapse.centrar(img, pos[0], pos[1])
    esc = min(1.0, 900.0 / max(img.shape[:2]))
    if esc < 1.0:
        img = cv2.resize(img, None, fx=esc, fy=esc, interpolation=cv2.INTER_AREA)
    if datos.get("revelar"):
        ajustes = montaje_timelapse.ajustes_validos(datos.get("ajustes") or {})
        limbo = montaje_timelapse.medir_limbo(img)
        meta = montaje_timelapse.firma_de_carpeta(carpeta) if ajustes.get("firma") else None
        img = montaje_timelapse.revelar_foto(img, ajustes, limbo, meta)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return Response(buf.tobytes(), mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


# ───────────────────────── Modo continuo de la Foto de prueba ─────────────────────────
def _capturador_dia_continuo(objetivo, campo, binning):
    """
    Captura de día para el modo continuo: ganancia al mínimo y exposición automática
    (como la foto de día suelta), pero la cámara se prepara una sola vez y cada foto
    parte de la exposición de la anterior con como mucho tres correcciones, para no
    perder ritmo. Devuelve (capturar, al_terminar) para TrabajoContinuo.
    """
    conf = foto_dia.OBJETIVOS[objetivo]
    memoria = {"prep": None, "exposicion": _config_foto_dia().get(objetivo) or conf["inicial"], "n": 0}

    def capturar(copia):
        def _sesion(cam):
            if memoria["prep"] is None:
                memoria["prep"] = foto_dia.preparar_camara(cam, conf)
            prep = memoria["prep"]
            max_intentos = foto_dia.MAX_INTENTOS if memoria["n"] == 0 else 3
            conf_n = foto_dia.con_compensacion(conf, _compensacion_foto_dia())   # el slider vale desde la siguiente foto
            frame, exposicion, nivel, saturada, __ = foto_dia.capturar_ajustando(
                cam, conf_n, binning, prep, memoria["exposicion"], max_intentos,
                descripcion=_("Continuo {n}", n=memoria['n'] + 1), campo=campo)
            return frame, exposicion, nivel, saturada, prep, conf_n["ev"]
        try:
            frame, exposicion, nivel, saturada, prep, ev = camara.ejecutar(_sesion, timeout=180)
        except CapturaCancelada:
            return {"ok": False, "mensaje": _("⏹️ Captura cancelada"), "cancelada": True}
        except ErrorHardware as e:
            return {"ok": False, "mensaje": _("Error de cámara: {e}", e=e)}
        memoria["exposicion"], memoria["n"] = exposicion, memoria["n"] + 1
        try:
            instante = time.time()
            sin_girar, info = foto_dia.revelar(foto_dia.recortar_centro(frame, campo), prep["sensor_type"], objetivo, ev=ev)
            imagen, encuadre = giro_camara.girar(sin_girar)      # el giro de Cámara; el FITS queda sin girar
            guardar_jpg_web(RUTA_IMAGEN_WEB, imagen)
            foto_dia.registrar_vista(frame, objetivo, campo, binning, prep, exposicion, info, encuadre=encuadre, sin_girar=sin_girar)
            archivo = None
            if copia and copia.get("formato") == "fits":
                archivo = os.path.join(copia["carpeta"], copia["nombre"] + ".fits")
                foto_dia.guardar_fits(frame, exposicion, prep, binning, archivo,     # campo completo, como la foto suelta
                                      extra=foto_dia.cabecera_revelado(objetivo, campo, info, instante))
            elif copia and copia.get("formato") == "jpg":
                os.makedirs(copia["carpeta"], exist_ok=True)
                archivo = os.path.join(copia["carpeta"], copia["nombre"] + ".jpg")
                cv2.imwrite(archivo, imagen, [cv2.IMWRITE_JPEG_QUALITY, 92])
        except Exception as e:
            log.exception("Error al guardar la foto de día del modo continuo")
            return {"ok": False, "mensaje": _("Error al guardar: {e}", e=e)}
        return {"ok": True, "mensaje": (_("Foto de día: {exp}, nivel {n} % (saturada)", exp=foto_dia.formatear_exposicion(exposicion),
                                          n=round(100 * nivel)) if saturada else
                                        _("Foto de día: {exp}, nivel {n} %", exp=foto_dia.formatear_exposicion(exposicion),
                                          n=round(100 * nivel))),
                "exposicion": exposicion, "nivel": round(nivel, 3), "ganancia": prep["ganancia"], "dark": False,
                "archivo": archivo, "ev": ev}

    def al_terminar(estado):
        if memoria["prep"] is not None:
            try:
                camara.ejecutar(lambda cam: foto_dia.restaurar_camara(cam, memoria["prep"]), timeout=30)
            except Exception:
                pass
        # La última exposición buena se recuerda para la próxima foto de día (como hace el timelapse)
        u = estado.get("ultima") or {}
        if memoria["n"] and u.get("exposicion") and u.get("nivel") is not None and u["nivel"] >= 0.5 * conf["nivel"]:
            _guardar_en_config("FotoDia", {f"exposicion_{objetivo}": f"{u['exposicion']:.6f}"})

    return capturar, al_terminar


@app.route('/continuo/iniciar', methods=["POST"])
def continuo_iniciar():
    """
    Foto de prueba tras foto de prueba hasta que se pare (ver foto_continua.py).
    JSON: {"guardar": "no" | "jpg" | "fits", "ganancia": entero opcional, "exposicion": segundos opcional,
           "modo": "noche" | "dia", y de día "objetivo" (sol | luna | paisaje) y "campo" (%)}
    """
    datos = request.get_json(silent=True) or {}
    guardar = str(datos.get("guardar", "no")).lower().strip()
    if guardar not in foto_continua.FORMATOS:
        return jsonify({"ok": False, "error": _("Formato desconocido (no, jpg o fits)")}), 400
    modo = "dia" if str(datos.get("modo", "noche")) == "dia" else "noche"
    objetivo = str(datos.get("objetivo", "paisaje"))
    if modo == "dia" and objetivo not in foto_dia.OBJETIVOS:
        return jsonify({"ok": False, "error": _("Objetivo desconocido")}), 400
    falta = _falta_filtro_solar(datos, objetivo) if modo == "dia" else None
    if falta:
        return falta
    try:
        ganancia = int(datos["ganancia"]) if str(datos.get("ganancia", "")).strip() != "" else None
    except (TypeError, ValueError):
        ganancia = None
    exposicion = _exposicion_pedida(datos.get("exposicion"))
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("flats"), flats.trabajo_flats),
                            (N_("centrado"), centrado.trabajo_centrado), (N_("foto de día"), foto_dia.trabajo_foto_dia),
                            (N_("timelapse"), foto_dia.trabajo_timelapse), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    seguimiento_montura = None
    if modo == "dia":
        conf = foto_dia.OBJETIVOS[objetivo]
        # Seguimiento solar/lunar como en la foto de día suelta; la web lo devuelve a sidéreo al salir del modo día
        if conf["seguimiento"] and montura.esta_conectado() and foto_dia.poner_seguimiento(montura, conf["seguimiento"]):
            seguimiento_montura = conf["seguimiento"]
        capturar, al_terminar = _capturador_dia_continuo(objetivo, _campo_foto_dia(datos), _dispositivos()["binning"])
        ganancia = None
    else:
        capturar = lambda copia: capturar_y_guardar(descripcion=_("Continuo"), ganancia=ganancia, exposicion=exposicion, copia=copia)
        al_terminar = None
    try:
        foto_continua.trabajo_continuo.iniciar(
            capturar=capturar, camara=camara, guardar=guardar, ganancia=ganancia,
            raiz=ruta_absoluta(foto_continua.CARPETA_CONTINUO), voz=voz, al_terminar=al_terminar, modo=modo)
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "seguimiento": seguimiento_montura, "estado": foto_continua.trabajo_continuo.estado()})


@app.route('/continuo/estado')
def continuo_estado():
    return jsonify(foto_continua.trabajo_continuo.estado())


@app.route('/continuo/parar', methods=["POST"])
def continuo_parar():
    foto_continua.trabajo_continuo.parar()
    return jsonify({"mensaje": _("⏹️ Parando el modo continuo...")})


# ─── Seguimiento de objetos en movimiento (experimental) ─────────────────
# Aviones, satélites, la ISS: la cámara hace de "visión" por el SDK nativo y la
# montura corrige la velocidad de los ejes (ver seguimiento.py). Mientras dura,
# la cámara ASCOM de la app queda desconectada y el pad no puede mover.
_sim_seguimiento = {"servidor": None}


def _conf_seguimiento():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini", encoding="utf-8")
    return seguimiento.leer_conf(cfg, focal_mm=_dispositivos()["focal"])


@app.route('/seguimiento')
def vista_seguimiento():
    import orientacion_camara
    conf = _conf_seguimiento()
    cal = seguimiento.elegir_calibracion(conf)
    return render_template('seguimiento.html', mostrar_volver=True, conf=conf,
                           calibracion=cal.como_dict(), orientacion=orientacion_camara.ultima(buscar=False),
                           sdk=orientacion_camara.leer_sdk(), signos=seguimiento.signos_manuales(),
                           estado=seguimiento.trabajo_seguimiento.estado(),
                           version=seguimiento.trabajo_seguimiento.version,
                           pad_url_mover="/seguimiento/mover", pad_url_parar="/seguimiento/soltar")


@app.route('/seguimiento/iniciar', methods=["POST"])
def seguimiento_iniciar():
    """JSON opcional: backend, exposicion_ms, ganancia, kp, ki, frecuencia_hz, signo_az, signo_alt."""
    datos = request.get_json(silent=True) or {}
    conf = _conf_seguimiento()
    if str(datos.get("backend", "")).lower() in ("ascom", "udp"):
        conf["backend"] = str(datos["backend"]).lower()
    for k in ("exposicion_ms", "ganancia", "kp", "ki", "frecuencia_hz"):
        try:
            if datos.get(k) not in (None, ""):
                conf[k] = int(datos[k]) if k == "ganancia" else float(datos[k])
        except (TypeError, ValueError):
            pass
    if "grabar" in datos:
        conf["grabar"] = bool(datos["grabar"])
    if "exposicion_auto" in datos:
        conf["exposicion_auto"] = bool(datos["exposicion_auto"])
    if "color" in datos:
        conf["color"] = bool(datos["color"])
        if conf["color"]:
            conf["binning"] = 1
    if str(datos.get("formato_video", "")).lower() in ("ser", "mp4", "ambos", "ser,mp4"):
        conf["formato_video"] = str(datos["formato_video"]).lower()
    if str(datos.get("grabar_desde", "")).lower() in ("inicio", "bloqueo"):
        conf["grabar_desde"] = str(datos["grabar_desde"]).lower()
    try:
        if int(datos.get("roi_px", 0)) in (1024, 1504, 3008):
            conf["roi_px"] = int(datos["roi_px"])
    except (TypeError, ValueError):
        pass
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("flats"), flats.trabajo_flats),
                            (N_("centrado"), centrado.trabajo_centrado), (N_("foto de día"), foto_dia.trabajo_foto_dia),
                            (N_("timelapse"), foto_dia.trabajo_timelapse), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("foto continua"), foto_continua.trabajo_continuo), (N_("modo en vivo"), vivo_dia.trabajo_vivo)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    _pad_parar()
    cal = None                 # la elige el trabajo: la última astrometría o la empírica, la más reciente
    fab_cam = fab_mont = None
    cam_ascom, mont_ascom = camara, montura
    if conf["simulador"]:
        import simulador_seguimiento
        if _sim_seguimiento["servidor"] is not None:
            _sim_seguimiento["servidor"].parar()
        conf["udp_host"] = "127.0.0.1"
        fab_cam, fab_mont, __, __, cam_sim, servidor = simulador_seguimiento.fabricas(
            conf, udp=(conf["backend"] == "udp"), v_obj=conf["sim_v_obj"], rumbo_deg=conf["sim_rumbo"],
            angulo_deg=conf["sim_angulo"], retardo_montura_s=conf["sim_retardo_s"])
        _sim_seguimiento["servidor"] = servidor
        # La cámara simulada tiene su propio giro: calibración a juego
        cal = seguimiento.Calibracion.analitica(escala=cam_sim.escala, angulo=conf["sim_angulo"], origen="simulador")
        cam_ascom = mont_ascom = None
    try:
        seguimiento.trabajo_seguimiento.iniciar(cam_ascom, mont_ascom, conf, fabrica_camara=fab_cam, fabrica_montura=fab_mont,
                                                calibracion=cal, voz=voz,
                                                lat_lon=(LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO))
    except (RuntimeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "estado": seguimiento.trabajo_seguimiento.estado()})


@app.route('/seguimiento/parar', methods=["POST"])
def seguimiento_parar():
    seguimiento.trabajo_seguimiento.parar()
    return jsonify({"ok": True, "mensaje": _("⏹️ Parando el seguimiento...")})


@app.route('/seguimiento/estado')
def seguimiento_estado():
    return jsonify(seguimiento.trabajo_seguimiento.estado())


@app.route('/seguimiento/objetivo', methods=["POST"])
def seguimiento_objetivo():
    """JSON {fx, fy}: punto pulsado en la vista previa como fracción del ancho y alto."""
    d = request.get_json(silent=True) or {}
    try:
        fx, fy = float(d["fx"]), float(d["fy"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Punto no válido")}), 400
    if not seguimiento.trabajo_seguimiento.en_curso:
        return jsonify({"ok": False, "error": _("El seguimiento no está en marcha")}), 409
    seguimiento.trabajo_seguimiento.objetivo(max(0.0, min(1.0, fx)), max(0.0, min(1.0, fy)))
    return jsonify({"ok": True})


@app.route('/seguimiento/signos', methods=["POST"])
def seguimiento_signos():
    """JSON {az: ±1, alt: ±1}: inversión manual de cada eje (si al bloquear el objeto se aleja)."""
    d = request.get_json(silent=True) or {}
    try:
        az, alt = int(d.get("az", 1)), int(d.get("alt", 1))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": _("Signos no válidos")}), 400
    seguimiento.guardar_signos_manuales(az, alt)
    cal = seguimiento.trabajo_seguimiento.calibracion
    if seguimiento.trabajo_seguimiento.en_curso and cal is not None:
        cal.signo_az, cal.signo_alt = (-1 if az == -1 else 1), (-1 if alt == -1 else 1)
    return jsonify({"ok": True, "signos": seguimiento.signos_manuales()})


@app.route('/seguimiento/mover', methods=["POST"])
def seguimiento_mover():
    """Pad de la página del seguimiento: JSON {vx, vy} en °/s (acimut, altura). Latido cada 0,5 s."""
    d = request.get_json(silent=True) or {}
    try:
        vx, vy = float(d.get("vx", 0)), float(d.get("vy", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "mensaje": _("Velocidades no válidas")}), 400
    if not seguimiento.trabajo_seguimiento.en_curso:
        return jsonify({"ok": False, "mensaje": _("Pulsa Iniciar para mover con la vista en directo")}), 409
    seguimiento.trabajo_seguimiento.mover_manual(vx, vy)
    return jsonify({"ok": True})


@app.route('/seguimiento/soltar', methods=["POST"])
def seguimiento_soltar():
    seguimiento.trabajo_seguimiento.mover_manual(0.0, 0.0)
    return jsonify({"ok": True})


@app.route('/seguimiento/vista')
def seguimiento_vista():
    if os.path.exists(seguimiento.RUTA_VISTA):
        respuesta = send_file(ruta_absoluta(seguimiento.RUTA_VISTA), mimetype='image/jpeg')
    else:
        ok, buf = cv2.imencode(".jpg", np.zeros((200, 200, 3), dtype=np.uint8))
        respuesta = app.response_class(buf.tobytes(), mimetype='image/jpeg')
    respuesta.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return respuesta


@app.route('/seguimiento/calibrar/astrometria', methods=["POST"])
def seguimiento_calibrar_astrometria():
    """
    Relee la orientación de la cámara de la resolución más reciente que quede en
    disco (foto de prueba, alineación, centrado). Cada plate solving ya la guarda
    solo; esto sirve para recuperarla o para comprobar qué hay.
    """
    import orientacion_camara
    guardada = orientacion_camara.leer()
    candidatos = [r for r in orientacion_camara.INIS_CONOCIDOS if os.path.exists(r)]
    nueva = None
    for ruta in sorted(candidatos, key=os.path.getmtime, reverse=True):
        nueva = orientacion_camara.registrar(ruta, origen=f"resolución guardada ({os.path.basename(ruta)})")
        if nueva is not None:
            break
    o = nueva or guardada
    if o is None:
        return jsonify({"ok": False, "error": _("No hay ninguna foto resuelta: basta cualquier plate solving (un GoTo con "
                                                "centrado, la alineación o el apilado) de esta noche o de otra")}), 409
    return jsonify({"ok": True, "orientacion": o,
                    "mensaje": _("Orientación de la cámara: eje x de la imagen a {angulo}° del acimut, "
                                 "{escala}\"/px (resolución del {fecha} UTC, {origen}). Se usa al iniciar el seguimiento.",
                                 angulo=fmt_num(o['angulo_x_deg'], 1), escala=fmt_num(o['escala_arcsec'], 2),
                                 fecha=o['instante_utc'][:16].replace('T', ' '), origen=o.get('origen', ''))})


@app.route('/seguimiento/orientacion-sdk', methods=["POST"])
def seguimiento_orientacion_sdk():
    """Compara una foto ASCOM y una del SDK de la misma escena (orientación de la imagen del SDK)."""
    if seguimiento.trabajo_seguimiento.en_curso:
        return jsonify({"ok": False, "error": _("Para el seguimiento antes")}), 409
    if _conf_seguimiento()["simulador"]:
        return jsonify({"ok": False, "error": _("Con el simulador no hay cámara real que comparar")}), 409
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("flats"), flats.trabajo_flats),
                            (N_("centrado"), centrado.trabajo_centrado), (N_("foto de día"), foto_dia.trabajo_foto_dia),
                            (N_("timelapse"), foto_dia.trabajo_timelapse), (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion),
                            (N_("foto continua"), foto_continua.trabajo_continuo), (N_("modo en vivo"), vivo_dia.trabajo_vivo)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    try:
        d = seguimiento.comprobar_orientacion_sdk(camara, ganancia=_dispositivos()["ganancia"])
    except Exception as e:
        log.exception("Orientación SDK")
        return jsonify({"ok": False, "error": str(e)}), 500
    if d["fiable"]:
        msg = _("Orientación de la imagen del SDK: {t} (correlación {c})", t=d['transformacion'],
                c=fmt_num(d['correlaciones'][0][1], 2))
    else:
        msg = _("No se ha podido decidir (escena con poca estructura): apunta a algo con detalle, "
                "de día o una habitación iluminada, y repite")
    if d.get("bayer_en_binning") is not None:
        msg += " · " + (_("el binning 2 conserva el color") if d["bayer_en_binning"] else _("el binning 2 no conserva el color"))
    return jsonify({"ok": True, "resultado": d, "mensaje": msg})


@app.route('/seguimiento/calibrar/empirica', methods=["POST"])
def seguimiento_calibrar_empirica():
    if not seguimiento.trabajo_seguimiento.en_curso:
        return jsonify({"ok": False, "error": _("Inicia el seguimiento primero (con un objeto fijo a la vista)")}), 409
    seguimiento.trabajo_seguimiento.calibrar_empirica()
    return jsonify({"ok": True})


@app.route('/foto-dia/seguimiento', methods=["POST"])
def foto_dia_seguimiento():
    """Velocidad de seguimiento de la montura: sidereo | solar | lunar (al salir del modo día se vuelve a sidéreo)."""
    datos = request.get_json(silent=True) or {}
    velocidad = str(datos.get("velocidad", "sidereo"))
    if velocidad not in foto_dia.VELOCIDADES:
        return jsonify({"ok": False, "error": _("Velocidad desconocida")}), 400
    if not montura.esta_conectado():
        return jsonify({"ok": False, "error": _("La montura no está conectada")}), 409
    ok = foto_dia.poner_seguimiento(montura, velocidad)
    return jsonify({"ok": ok, "velocidad": velocidad,
                    "mensaje": ({"sidereo": _("Seguimiento sidéreo"), "solar": _("Seguimiento solar"),
                                 "lunar": _("Seguimiento lunar")}.get(velocidad, velocidad) if ok
                                else _("El driver de la montura no admite cambiar la velocidad de seguimiento"))})


@app.route('/cancelar-captura', methods=["POST"])
def cancelar_captura():
    """Aborta la exposición en curso; la petición de captura devuelve 'cancelada'."""
    if not estado_captura.como_dict()["en_curso"]:
        return jsonify({"mensaje": _("No hay ninguna captura en curso")})
    estado_captura.cancelar.set()
    return jsonify({"mensaje": _("⏹️ Cancelando captura...")})

@app.route('/reiniciar-apilado', methods=["POST"])
def reiniciar_apilado():
    if _plan_en_marcha():
        # Con el plan en marcha no se reinicia nada (la web ya lo avisa antes de enviar)
        return redirect(url_for('vista_apilado'))
    bucle.detener(_("Reiniciado"))
    reiniciar_apilado_global()
    return redirect(url_for('vista_apilado'))


@app.route('/apilado/nombre-objeto', methods=["POST"])
def apilado_nombre_objeto():
    """
    Cambia a mano el nombre del objeto que sale en el rótulo de la firma y en el
    nombre del archivo de la galería (por si el del GoTo no gusta). Solo toca la
    línea «Nombre:» de info_objeto_goto.txt; el resto de la ficha se conserva.
    """
    datos = request.get_json(silent=True) or {}
    nombre = " ".join(str(datos.get("nombre", "")).split())[:60]
    if not nombre:
        return jsonify({"ok": False, "mensaje": _("El nombre no puede estar vacío.")}), 400
    cambiar_nombre_objeto_goto(nombre)
    if ULTIMO_GOTO:
        ULTIMO_GOTO["objeto"] = nombre
    return jsonify({"ok": True, "nombre": nombre})


@app.route('/apilado')
def vista_apilado():
    return render_template("apilado.html", mostrar_volver=True)

@app.route('/generar-dark', methods=["GET"])
def generar_dark():
    return render_template("dark.html", mostrar_volver=True)


def _config_darks():
    """Exposición, binning y número de darks según config.ini (valores en vivo)."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    disp = cfg["Dispositivos"]
    return {
        "exposicion": float(disp.get("exposicion_captura", 10)),
        "binning": int(disp.get("binning_camara", 1)),
        "numero_darks": int(disp.get("numero_darks", 10)),
        "ganancia": ganancia_configurada(),
    }


def _temperatura_camara():
    """
    La última temperatura del sensor. Si tiene más de un minuto y la cámara está libre, se lee otra vez;
    durante el apilado ya se lee en cada foto, y así estas consultas no se cruzan con las capturas.
    """
    ultima = darks.ultima_temperatura()
    if (ultima and ultima["edad"] < 60) or not camara.esta_conectado() or camara.ocupado or camara.reservado_por:
        return ultima
    try:
        camara.ejecutar(darks.leer_temperatura, timeout=3, conectar=False)
    except ErrorHardware as e:
        log.warning("No se pudo leer la temperatura de la cámara: %s", e)
    return darks.ultima_temperatura()


@app.route('/darks/estado')
def darks_estado():
    """Trabajo de darks en curso, el dark que se usaría ahora (el más cercano en temperatura) y la biblioteca."""
    conf = _config_darks()
    lectura = _temperatura_camara()
    ultimo = darks.info_dark(conf["exposicion"], conf["ganancia"], conf["binning"], lectura["valor"] if lectura else None)
    ultimo["temperatura_hora"] = lectura["hora"] if lectura else None
    return jsonify({
        "trabajo": darks.trabajo_darks.estado(),
        "ultimo": ultimo,
        "biblioteca": darks.listar_darks(),
        "flat": flats.info_flat(conf["binning"]),
        "captura": estado_captura.como_dict(),
        "camara_ocupada": camara.ocupado,
        "config": conf,
    })


@app.route('/darks/generar', methods=["POST"])
def darks_generar():
    """Arranca la generación de darks en segundo plano. El telescopio debe estar tapado."""
    conf = _config_darks()
    datos = request.get_json(silent=True) or {}
    n = int(datos.get("n", conf["numero_darks"]))
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes de generar darks")}), 409
    if pausa_darks.activo:
        return jsonify({"ok": False, "error": _("El apilado está en pausa para hacer darks; síguelo desde Apilado")}), 409
    if foto_continua.trabajo_continuo.en_curso:
        return jsonify({"ok": False, "error": _("El modo continuo de Cámara está en marcha; páralo antes")}), 409
    if vivo_dia.trabajo_vivo.en_curso:
        return jsonify({"ok": False, "error": _("El modo en vivo de Cámara tiene la cámara; páralo antes")}), 409
    if n != conf["numero_darks"]:
        _guardar_en_config("Dispositivos", {"numero_darks": n})   # se recuerda para la próxima vez
    try:
        darks.trabajo_darks.iniciar(camara, conf["exposicion"], conf["binning"], n, ganancia=conf["ganancia"])
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "n": n, "exposicion": conf["exposicion"]})


@app.route('/calibracion')
def vista_calibracion():
    return render_template('calibracion.html', mostrar_volver=True)


@app.route('/flats')
def vista_flats():
    return render_template('flats.html', mostrar_volver=True, conf=flats.leer_config())


@app.route('/flats/estado')
def flats_estado():
    conf = flats.leer_config()
    return jsonify({"trabajo": flats.trabajo_flats.estado(), "ultimo": flats.info_flat(conf["binning"]),
                    "config": conf, "camara_ocupada": camara.ocupado})


@app.route('/flats/iniciar', methods=["POST"])
def flats_iniciar():
    """Arranca la generación del flat maestro (telescopio con la camiseta y la pantalla)."""
    if bucle.activo and not bucle.pausado:
        return jsonify({"ok": False, "error": _("El apilado está capturando; páusalo o detenlo antes")}), 409
    for nombre, trabajo in ((N_("darks"), darks.trabajo_darks), (N_("modo en vivo"), vivo_dia.trabajo_vivo), (N_("centrado"), centrado.trabajo_centrado),
                            (N_("alineación"), alineacion.trabajo_alineacion), (N_("puesta en estación"), puesta_estacion.trabajo_puesta_estacion), (N_("foto continua"), foto_continua.trabajo_continuo),
                            (N_("seguimiento de objetos"), seguimiento.trabajo_seguimiento)):
        if trabajo.en_curso:
            return jsonify({"ok": False, "error": _("Espera a que termine el trabajo de {otro}", otro=_(nombre))}), 409
    datos = request.get_json(silent=True) or {}
    conf = flats.leer_config()
    if "numero_flats" in datos:
        conf["numero_flats"] = max(1, min(50, int(datos["numero_flats"])))
    con_flat_darks = bool(datos.get("flat_darks", True))
    try:
        flats.trabajo_flats.iniciar(camara, conf=conf, con_flat_darks=con_flat_darks, voz=voz)
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True})


@app.route('/flats/continuar', methods=["POST"])
def flats_continuar():
    flats.trabajo_flats.continuar()
    return jsonify({"ok": True})


@app.route('/flats/cancelar', methods=["POST"])
def flats_cancelar():
    flats.trabajo_flats.cancelar()
    return jsonify({"mensaje": _("⏹️ Cancelando flats...")})


@app.route('/procesar-dark', methods=["POST"])
def procesar_dark():
    """Compatibilidad con el formulario antiguo: lanza el trabajo y vuelve a dark.html."""
    conf = _config_darks()
    try:
        darks.trabajo_darks.iniciar(camara, conf["exposicion"], conf["binning"], conf["numero_darks"], ganancia=conf["ganancia"])
    except RuntimeError as e:
        return render_template("dark.html", mensaje=f"❌ {e}", mostrar_volver=True)
    return render_template("dark.html", mostrar_volver=True)


@app.route("/config-zoom")
def obtener_config_zoom():
    import procesado
    cfg = _config_al_dia()
    d = cfg["Dispositivos"]
    zoom = int(d.get("zoom_preview", 0))
    manual = procesado.encuadre_vista(cfg)       # sin cabecera: el giro y el espejo puestos a mano
    return jsonify({"zoom": zoom, "giro": manual["giro"], "espejo": manual["espejo"],
                    "norte": str(d.get("norte_arriba", "false")).strip().lower() == "true"})

@app.route("/guardar-config-zoom", methods=["POST"])
def guardar_config_zoom():
    try:
        data = request.get_json()
        zoom = min(90, max(0, int(float(data["zoom"]))))
        with config_ini.editar() as cfg:
            cfg["Dispositivos"]["zoom_preview"] = str(zoom)
            # Giro del encuadre (grados en horario), espejo y norte arriba automático: opcionales
            if "giro" in data:
                giro = float(data["giro"])
                cfg["Dispositivos"]["giro_preview"] = f"{(giro if np.isfinite(giro) else 0.0) % 360.0:g}"
            if "espejo" in data:
                cfg["Dispositivos"]["espejo_preview"] = "true" if data["espejo"] else "false"
            if "norte" in data:
                cfg["Dispositivos"]["norte_arriba"] = "true" if data["norte"] else "false"
        _config_al_dia()               # el config global de la app, al día
        return _("✅ Zoom guardado correctamente")
    except Exception as e:
        return _("❌ Error al guardar zoom: {e}", e=e), 500




@app.route('/descargar-fits-apilado')
def descargar_fits_apilado():
    ruta = "static/resultado_apilado.fits"
    if os.path.exists(ruta):
        return send_file(ruta, as_attachment=True)
    else:
        return _("❌ El archivo FITS aún no ha sido generado."), 404

# Guardado a resolución completa en segundo plano (tarda 20-30 s en 9 Mpx)
GUARDADO = {"en_curso": False, "mensaje": "", "archivo": "", "ok": None}


def _estrellas_aparte_al_guardar():
    """[Procesado] estrellas_aparte = true y StarNet2 instalado (estrellas_aparte.py)."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    if cfg.get("Procesado", "estrellas_aparte", fallback="false").strip().lower() != "true":
        return False
    import estrellas_aparte
    if not estrellas_aparte.disponible():
        log.warning("estrellas_aparte = true pero StarNet2 no está instalado: la foto se guarda sin separar")
        return False
    return True


@app.route("/estrellas-aparte/estado")
def estrellas_aparte_estado():
    """
    Tarjeta «Estrellas aparte» de Configuración: si StarNet2 está y arranca
    (estrellas_aparte.comprobar_instalacion, unos segundos: lo lanza de verdad), la
    casilla de separar al guardar ([Procesado] estrellas_aparte) y [General] ruta_starnet.
    """
    import estrellas_aparte
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    info = estrellas_aparte.comprobar_instalacion()
    info["al_guardar"] = cfg.get("Procesado", "estrellas_aparte", fallback="false").strip().lower() == "true"
    info["ruta_config"] = cfg.get("General", "ruta_starnet", fallback="").strip()
    return jsonify(info)


@app.route("/estrellas-aparte/config", methods=["POST"])
def estrellas_aparte_config():
    """
    {"ruta": "..."} guarda [General] ruta_starnet (vacía = buscarlo solo; vale la
    carpeta de StarNet2 o la de bin) y {"al_guardar": true|false}, [Procesado]
    estrellas_aparte; activarlo exige que StarNet2 arranque. Devuelve el estado nuevo.
    """
    import estrellas_aparte
    datos = request.get_json(silent=True) or {}
    if "ruta" in datos:
        ruta = str(datos.get("ruta") or "").strip().strip('"')
        if ruta and os.path.isdir(ruta):
            for candidata in (os.path.join(ruta, "starnet2.exe"), os.path.join(ruta, "bin", "starnet2.exe")):
                if os.path.isfile(candidata):
                    ruta = candidata
                    break
        if ruta and not os.path.isfile(ruta):
            return jsonify({"ok": False, "error": _("En este PC no existe {ruta}", ruta=ruta)}), 400
        _guardar_en_config("General", {"ruta_starnet": ruta})
        log.info("Ruta de StarNet2 en config.ini: %s", ruta or "(buscarlo solo)")
    if "al_guardar" in datos:
        activar = bool(datos.get("al_guardar"))
        if activar:
            info = estrellas_aparte.comprobar_instalacion()
            if not info["funciona"]:
                return jsonify({"ok": False, "error": info["aviso"]}), 400
        _guardar_en_config("Procesado", {"estrellas_aparte": "true" if activar else "false"})
        log.info("Estrellas aparte al guardar el apilado: %s", "sí" if activar else "no")
    return estrellas_aparte_estado()


@app.route("/estrellas-aparte/abrir", methods=["POST"])
def estrellas_aparte_abrir():
    """
    Abre en el navegador del PC donde corre ScopePower (no en el móvil) la página de
    descarga de StarNet2 o la del Visual C++: hay que instalarlos en este PC.
    """
    import estrellas_aparte
    import webbrowser
    que = (request.get_json(silent=True) or {}).get("que")
    url = {"descarga": estrellas_aparte.URL_DESCARGA, "visual_cpp": estrellas_aparte.URL_VC_REDIST}.get(que)
    if not url:
        return jsonify({"ok": False, "error": _("No se sabe qué abrir")}), 400
    try:
        abierto = webbrowser.open(url)
    except Exception as e:
        log.warning("No se pudo abrir %s en el navegador del PC: %s", url, e)
        abierto = False
    if not abierto:
        return jsonify({"ok": False, "error": _("No se pudo abrir el navegador en el PC")}), 500
    return jsonify({"ok": True})


def _guardar_con_estrellas_aparte(destino, destino_fits, n, zona, encuadre, balance, meta, progreso, mtime_jpg):
    """
    Segunda pasada del guardado en la galería con las estrellas aparte, en la cola de
    cola_estrellas.py (el guardado ya terminó con el JPG de siempre): separa el FITS
    con StarNet2 a prioridad baja (la pareja queda en static/fotos/capas/, el editor
    la reutiliza), procesa objeto y estrellas por separado (procesado.procesar_capas)
    con el mismo encuadre y sustituye el JPG. El JSON hermano apunta que la foto
    lleva las estrellas aparte, para que el editor parta de ahí. Si mientras tanto la
    foto se ha editado, renombrado o borrado (su JPG ya no es el de mtime_jpg), no
    se toca: las capas quedan para el editor. Devuelve el mensaje para la web.
    """
    import procesado
    import estrellas_aparte
    archivo = os.path.basename(destino)

    def avance(f, texto):
        progreso(texto or _("Separando las estrellas de {archivo} con {producto} ({p} %)...", archivo=archivo,
                            producto=estrellas_aparte.NOMBRE_PRODUCTO, p=int(f * 100)))
    objeto, estrellas = estrellas_aparte.separar_fits(destino_fits, progreso=avance, prioridad_baja=True)
    progreso(_("Procesando el objeto y las estrellas de {archivo} por separado...", archivo=archivo))
    # La misma zona útil para las dos capas (apilados sin ZONA* en la cabecera: cada
    # capa daba otra y no casaban al juntarlas)
    zona = zona or procesado.zona_automatica(objeto)
    ajustes = procesado.leer_config()
    if ajustes.get("halo_saturadas", True):
        # El halo que las estrellas saturadas dejan en la capa sin estrellas, antes de encuadrar
        # (una estrella que queda fuera del encuadre deja su halo dentro)
        objeto, __ = procesado.quitar_halos_saturadas(objeto, estrellas)
    objeto, __ = procesado.girar_campo(objeto, encuadre["fraccion"], encuadre["giro"], zona, espejo=encuadre["espejo"])
    estrellas, __ = procesado.girar_campo(estrellas, encuadre["fraccion"], encuadre["giro"], zona, espejo=encuadre["espejo"])
    rgb8 = procesado.procesar_capas(objeto, estrellas, n, ajustes, escala=1.0, balance=balance)
    imagen_bgr = cv2.cvtColor(rgb8, cv2.COLOR_RGB2BGR)
    if meta["activa"]:
        imagen_bgr = firma.firmar(imagen_bgr, meta)
    if not os.path.isfile(destino) or os.path.getmtime(destino) != mtime_jpg:
        log.info("Estrellas aparte de %s: la foto ha cambiado en la galería mientras tanto; se deja como está "
                 "(las capas quedan para el editor)", archivo)
        return _("{archivo} ha cambiado mientras se separaban las estrellas: se deja como estaba (las estrellas "
                 "separadas quedan para el editor)", archivo=archivo)
    cv2.imwrite(destino, imagen_bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])
    meta["ajustes"] = dict(meta.get("ajustes") or {}, estrellas_aparte=True, tamano_estrellas=procesado.TAMANO_ESTRELLAS)
    firma.guardar_meta(destino, meta)
    log.info("Foto %s guardada con las estrellas aparte (StarNet2)", archivo)
    return _("✅ {archivo} con las estrellas aparte", archivo=archivo)


def guardar_apilado_en_galeria():
    """
    Guarda el apilado en la galería: el FITS se copia al momento (campo completo)
    y el JPG se procesa a resolución completa en segundo plano con el estilo y el
    recorte de zoom actuales. Devuelve el dict que la ruta /guardar-imagen-jpg
    manda a la web (con "codigo" HTTP); el plan de la noche lo llama directamente
    y espera el final con esperar_guardado() (GUARDADO).
    """
    if GUARDADO["en_curso"]:
        return {"ok": False, "error": _("⏳ Ya hay un guardado en curso"), "codigo": 409}
    origenFits = "static/resultado_apilado.fits"
    if not os.path.exists(origenFits):
        return {"ok": False, "error": _("❌ Archivo FITS no encontrado."), "codigo": 404}

    # Nombre a partir del objeto del último GOTO
    nombre_objeto = "Objeto"
    ruta_info = "static/info_objeto_goto.txt"
    if os.path.exists(ruta_info):
        with open(ruta_info, "r", encoding="utf-8") as f:
            for linea in f:
                if linea.lower().startswith("nombre:"):
                    nombre_objeto = linea.split(":", 1)[1].strip()
                    break
    # Solo ASCII: las rutas de la galería (compartir, editar) no admiten tildes ni eñes
    nombre_objeto = re.sub(r'[^A-Za-z0-9\-]', '_', unidecode(nombre_objeto)).strip('_') or "Objeto"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre_archivo = f"{nombre_objeto}_{timestamp}.jpg"
    nombre_archivo_fits = f"{nombre_objeto}_{timestamp}.fits"
    carpeta_destino = os.path.join("static", "fotos")
    os.makedirs(carpeta_destino, exist_ok=True)
    destino = os.path.join(carpeta_destino, nombre_archivo)
    destinoFits = os.path.join(carpeta_destino, nombre_archivo_fits)

    import shutil
    shutil.copy(origenFits, destinoFits)
    GUARDADO.update({"en_curso": True, "ok": None, "archivo": nombre_archivo,
                     "mensaje": _("⏳ Procesando a resolución completa...")})

    def _procesar_y_guardar():
        import procesado
        try:
            with fits.open(destinoFits) as hdul:
                cubo = hdul[0].data.astype(np.float32)
                n = int(hdul[0].header.get("NSTACK", 1))
                exp_total = float(hdul[0].header.get("EXPTOT", 0) or 0)
                zona = procesado.leer_zona(hdul[0].header)
                encuadre = procesado.encuadre_vista(header=hdul[0].header)
            # Mismo encuadre que la vista previa (zona cubierta por todas las fotos,
            # zoom, giro y espejo); el FITS se guarda entero y sin girar
            balance = procesado.balance_estrellas(cubo, zona)      # color: con las estrellas del campo completo
            cubo, __ = procesado.girar_campo(cubo, encuadre["fraccion"], encuadre["giro"], zona, espejo=encuadre["espejo"])
            rgb8 = procesado.procesar(cubo, n, procesado.leer_config(), escala=1.0, balance=balance)
            imagen_bgr = cv2.cvtColor(rgb8, cv2.COLOR_RGB2BGR)
            # Firma (logo, autor, objeto, tiempo, coordenadas). El FITS queda limpio y
            # el JSON hermano guarda los datos para el botón de compartir.
            meta = apilado.metadatos_firma(None, destinoFits, n, round(exp_total / n, 3) if n and exp_total else 0)
            if meta["activa"]:
                imagen_bgr = firma.firmar(imagen_bgr, meta)
            cv2.imwrite(destino, imagen_bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])
            meta["firmada"] = bool(meta["activa"])
            # El encuadre con que se guarda, para que el editor de fotos parta del mismo
            meta["encuadre"] = {"zoom": int(round((1.0 - encuadre["fraccion"]) * 100)), "giro": encuadre["giro"],
                                "espejo": encuadre["espejo"]}
            # Nota del apilado (nota_apilado.py): en la galería, para quedarse con las mejores de cada objeto
            try:
                meta["nota"] = nota_apilado.calcular(destinoFits)
            except Exception:
                log.exception("No se pudo puntuar el apilado guardado")
            firma.guardar_meta(destino, meta)
            # Cometa: el apilado por el núcleo se guarda como una segunda foto
            # (<objeto>_<fecha>_nucleo), con el mismo encuadre y color
            a = apilado.apilador_global
            if a is not None and a.cometa and a.cometa.get("activo") and os.path.exists(cometa.RUTA_FITS):
                try:
                    base_nucleo = f"{nombre_objeto}_{timestamp}_nucleo"
                    destino_nucleo = os.path.join(carpeta_destino, base_nucleo + ".jpg")
                    shutil.copy(cometa.RUTA_FITS, os.path.join(carpeta_destino, base_nucleo + ".fits"))
                    with fits.open(cometa.RUTA_FITS) as hdul:
                        cubo_c = hdul[0].data.astype(np.float32)
                        n_c = int(hdul[0].header.get("NSTACK", 1))
                        exp_c = float(hdul[0].header.get("EXPTOT", 0) or 0)
                        zona_c = procesado.leer_zona(hdul[0].header)
                    cubo_c, __ = procesado.girar_campo(cubo_c, encuadre["fraccion"], encuadre["giro"], zona_c, espejo=encuadre["espejo"])
                    rgb8_c = procesado.procesar(cubo_c, n_c, procesado.leer_config(), escala=1.0, balance=balance)
                    imagen_c = cv2.cvtColor(rgb8_c, cv2.COLOR_RGB2BGR)
                    meta_c = apilado.metadatos_firma(None, destinoFits, n_c, round(exp_c / n_c, 3) if n_c and exp_c else 0)
                    meta_c["objeto"] = _("{objeto} · núcleo", objeto=meta_c['objeto'])
                    if meta_c["activa"]:
                        imagen_c = firma.firmar(imagen_c, meta_c)
                    cv2.imwrite(destino_nucleo, imagen_c, [cv2.IMWRITE_JPEG_QUALITY, 92])
                    meta_c["firmada"] = bool(meta_c["activa"])
                    meta_c["encuadre"] = dict(meta["encuadre"])
                    meta_c["cometa_nucleo"] = True
                    firma.guardar_meta(destino_nucleo, meta_c)
                    print(f"☄️ Apilado por el núcleo guardado como {base_nucleo}.jpg")
                except Exception as e:
                    log.exception("Error guardando el apilado por el núcleo del cometa")
            mensaje = _("✅ Imagen guardada como {archivo} (y su FITS)", archivo=nombre_archivo)
            # Estrellas aparte ([Procesado] estrellas_aparte = true y StarNet2 instalado):
            # el JPG normal ya está a salvo y el guardado termina aquí; la separación con
            # StarNet2 (minutos) y el reprocesado van a la cola en segundo plano, así el
            # plan de la noche, el mosaico y el siguiente guardado no esperan. Si algo
            # falla, queda el JPG de siempre.
            if _estrellas_aparte_al_guardar():
                import cola_estrellas
                mtime_jpg = os.path.getmtime(destino)
                datos = (destino, destinoFits, n, zona, encuadre, balance, dict(meta))
                delante = cola_estrellas.encolar(nombre_archivo, lambda progreso, d=datos, t=mtime_jpg:
                                                 _guardar_con_estrellas_aparte(*d, progreso, t))
                mensaje += " · " + (_("las estrellas se separan en segundo plano") if not delante else
                                    _("las estrellas se separan en segundo plano ({n} por delante)", n=delante))
            GUARDADO.update({"ok": True, "mensaje": mensaje})
            voz.decir(_("Imagen guardada en la galería"))
            humor.decir("foto_guardada")
        except Exception as e:
            log.exception("Error procesando la imagen para la galería")
            # Que no se pierda: al menos la vista previa
            try:
                shutil.copy("static/resultado_apilado_preview.jpg", destino)
            except Exception:
                pass
            GUARDADO.update({"ok": False, "mensaje": _("❌ Error al procesar; guardada la vista previa: {e}", e=e)})
        finally:
            GUARDADO["en_curso"] = False

    threading.Thread(target=_procesar_y_guardar, name="guardar-galeria", daemon=True).start()
    return {"ok": True, "mensaje": GUARDADO["mensaje"], "archivo": nombre_archivo, "en_curso": True, "codigo": 200}


@app.route('/guardar-imagen-jpg', methods=['POST'])
def guardar_imagen_jpg():
    r = guardar_apilado_en_galeria()
    codigo = r.pop("codigo", 200)
    return jsonify(r), codigo


def esperar_guardado(timeout=180):
    """Espera a que termine el guardado en la galería en segundo plano; devuelve GUARDADO."""
    fin = time.time() + timeout
    while GUARDADO["en_curso"] and time.time() < fin:
        time.sleep(1)
    return dict(GUARDADO)


@app.route('/guardar-imagen-estado')
def guardar_imagen_estado():
    import cola_estrellas
    return jsonify(dict(GUARDADO, estrellas=cola_estrellas.estado()))


@app.route('/config-procesado')
def config_procesado():
    import procesado
    return jsonify({"ajustes": procesado.leer_config(), "estilos": procesado.ESTILOS})


@app.route('/guardar-config-procesado', methods=['POST'])
def guardar_config_procesado():
    import procesado
    datos = request.get_json(silent=True) or {}
    try:
        procesado.guardar_config(datos)
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ajustes": procesado.leer_config()})


# Reprocesado de la vista previa en segundo plano: el procesado completo tarda
# varios segundos en el mini PC y la petición no debe quedarse colgada. La web
# sigue el progreso por /estado-apilado (procesando, fase, eta_segundos) y
# recarga la imagen cuando sube la versión; aquí solo queda el resultado.
REPROCESADO = {"en_curso": False, "mensaje": "", "ok": None}


@app.route('/presets-procesado')
def presets_procesado():
    import procesado
    return jsonify({"presets": procesado.leer_presets()})


@app.route('/presets-procesado', methods=['POST'])
def presets_procesado_guardar():
    """Crea o sustituye un preset: {"nombre": ..., "ajustes": {...}}."""
    import procesado
    datos = request.get_json(silent=True) or {}
    try:
        presets = procesado.guardar_preset(datos.get("nombre", ""), datos.get("ajustes") or {})
    except (ValueError, OSError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"presets": presets})


@app.route('/presets-procesado/borrar', methods=['POST'])
def presets_procesado_borrar():
    import procesado
    datos = request.get_json(silent=True) or {}
    return jsonify({"presets": procesado.borrar_preset(datos.get("nombre", ""))})


def _reprocesar_preview_en_segundo_plano():
    """
    Regenera la vista previa con los ajustes actuales (zoom, estilo) sin capturar nada.
    Devuelve (ok, mensaje); si el apilador está ocupado no hace nada (la siguiente foto ya
    saldrá con los ajustes nuevos). Lo usan la ruta /apilado/reprocesar y el plan de la noche.
    """
    a = apilado.apilador_global
    if REPROCESADO["en_curso"] or (a is not None and a.procesando):
        return False, _("El apilador está ocupado; espera a que termine")
    if a is None or not os.path.exists("static/resultado_apilado.fits"):
        return False, _("No hay ningún apilado que reprocesar")
    REPROCESADO.update({"en_curso": True, "mensaje": _("Regenerando la vista previa..."), "ok": None})

    def _reprocesar():
        try:
            ok, msg = apilado.reprocesar_preview()
            REPROCESADO.update({"ok": ok, "mensaje": msg})
        except Exception as e:
            log.exception("Error reprocesando la vista previa")
            REPROCESADO.update({"ok": False, "mensaje": _("Error: {e}", e=e)})
        finally:
            REPROCESADO["en_curso"] = False

    threading.Thread(target=_reprocesar, name="reprocesar-preview", daemon=True).start()
    return True, REPROCESADO["mensaje"]


@app.route('/apilado/reprocesar', methods=['POST'])
def apilado_reprocesar():
    """Lanza la regeneración de la vista previa con los ajustes actuales, sin capturar nada."""
    ok, mensaje = _reprocesar_preview_en_segundo_plano()
    if not ok:
        return jsonify({"ok": False, "mensaje": mensaje, "en_curso": REPROCESADO["en_curso"]}), 409
    return jsonify({"ok": True, "mensaje": mensaje, "en_curso": True})


@app.route('/apilado/reprocesar-estado')
def apilado_reprocesar_estado():
    return jsonify(REPROCESADO)

@app.route('/galeria')

def galeria():
    if 'usuario' not in session:
        return redirect(url_for('login'))

    carpeta = "static/fotos"
    if not os.path.exists(carpeta):
        os.makedirs(carpeta)

    imagenes = sorted([f for f in os.listdir(carpeta) if f.lower().endswith(".jpg")])
    # Solo las fotos con su FITS apilado al lado se pueden reprocesar en el editor
    con_fits = {f for f in imagenes if os.path.isfile(os.path.join(carpeta, os.path.splitext(f)[0] + ".fits"))}
    # Las de día (apilado de un vídeo o foto suelta con su crudo) se vuelven a revelar en el editor de día
    con_dia = {f for f in imagenes if f not in con_fits and editor_dia.es_foto_dia(f)}
    # Las de la Luna se anotan sin FITS: con sus accidentes (luna_anotada.py)
    con_luna = {f for f in imagenes if luna_anotada.es_luna(f, luna_anotada.meta_de(os.path.join(carpeta, f)))}
    # Con las de la Luna que tienen su crudo se hace el montaje «Luna 3D» (luna_3d.py); con un montaje, no
    con_luna3d = {f for f in con_luna if f in con_dia and not luna_3d.es_montaje(f)}
    # Las del Sol llevan sus manchas y el Número de Wolf (manchas_solares.py); la serie de los guardados va en una tarjeta
    con_sol = {f for f in imagenes if manchas_solares.es_sol(f, luna_anotada.meta_de(os.path.join(carpeta, f)))}
    serie_wolf = manchas_solares.serie_diaria() if con_sol else []
    # Las del Sol con crudo se miden (limbo por colores, diámetro): fotometria_solar.py
    sol_crudo = sorted(f for f in con_sol if f in con_dia)
    serie_sol, curva_sol, orbita_sol, n_sol_pendientes = [], [], None, 0
    if sol_crudo:
        try:
            serie_sol = fotometria_solar.serie(set(sol_crudo))
            curva_sol = fotometria_solar.curva_anual(serie_sol)
            orbita_sol = fotometria_solar.ajustar_orbita(serie_sol)
            n_sol_pendientes = len(fotometria_solar.pendientes(sol_crudo))
        except Exception:
            log.exception("Error preparando la serie del diámetro del Sol")
    # Tipo de objeto (galaxia, nebulosa, cúmulo...) para filtrar: del JSON hermano si la
    # foto se guardó con él; las antiguas se deducen del nombre y el catálogo local
    tipos = {f: _tipo_foto_galeria(carpeta, f) for f in imagenes}
    # Nota de los apilados de noche (nota_apilado.py), para quedarse con las mejores de cada
    # objeto; las guardadas antes de existir se puntúan con un botón, en segundo plano
    puntuables = [f for f in imagenes if f in con_fits and f not in con_luna and f not in con_sol]
    notas = {f: n for f in puntuables if (n := nota_apilado.leer(os.path.join(carpeta, f)))}
    n_sin_nota = len(puntuables) - len(notas)
    # Los vídeos grabados van como una tarjeta más (abren el visor); los apilados y fotogramas que salen
    # de un vídeo que sigue en el mini PC llevan a él
    videos = _videos_galeria()
    timelapses = _timelapses_galeria()
    de_video = {f: v for f in imagenes if (v := _video_de_foto(carpeta, f))}
    conteo = {}
    for t in list(tipos.values()) + [v["tipo"] for v in videos] + [t["tipo"] for t in timelapses]:
        conteo[t] = conteo.get(t, 0) + 1
    orden = list(catalogo_offline.CATEGORIAS) + [SIN_TIPO]
    filtros = sorted(conteo.items(), key=lambda kv: orden.index(kv[0]) if kv[0] in orden else len(orden))
    # Galería pública (publicar.py): qué fotos están marcadas y cómo va la cola de subida
    publicadas = set(publicar.publicadas())
    estado_publicar = publicar.estado()
    lista_rastros = rastros.listar()
    n_meteoros = sum(1 for d in lista_rastros if d.get("tipo") == "meteoro")
    return render_template("galeria.html", imagenes=imagenes, con_fits=con_fits, con_dia=con_dia, con_luna=con_luna, con_sol=con_sol,
                           con_luna3d=con_luna3d,
                           serie_wolf=serie_wolf, factor_k=manchas_solares.factor_k(), sol_crudo=sol_crudo, serie_sol=serie_sol,
                           curva_sol=curva_sol, orbita_sol=orbita_sol, n_sol_pendientes=n_sol_pendientes, tipos=tipos, filtros=filtros,
                           n_rastros=len(lista_rastros), n_meteoros=n_meteoros, videos=videos, timelapses=timelapses, n_videos=len(videos) + len(timelapses), de_video=de_video,
                           notas=notas, n_sin_nota=n_sin_nota, partes_nombre=_partes_galeria,
                           publicadas=publicadas, publicar=estado_publicar)


@app.route("/galeria/importar", methods=["POST"])
def galeria_importar():
    """
    Importa a la galería un apilado FITS hecho con otro programa (Siril, DeepSkyStacker,
    PixInsight...): importar_fits.py lo pasa al formato de los apilados propios y lo revela
    en segundo plano. El fichero llega como cuerpo de la petición, sin formulario (pueden
    ser cientos de MB): se copia al disco a trozos. ?nombre=<fichero>&objeto=<nombre opcional>.
    """
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("Hace falta iniciar sesión")}), 401
    nombre = os.path.basename(str(request.args.get("nombre", "") or ""))
    if not nombre.lower().endswith(importar_fits.EXTENSIONES):
        return jsonify({"ok": False, "mensaje": _("Elige un fichero FITS (.fits, .fit o .fts)")}), 400
    if importar_fits.ocupado():
        return jsonify({"ok": False, "mensaje": _("Ya se está importando otra foto")}), 409
    try:
        importar_fits.comprobar_espacio(request.content_length or 0)
    except importar_fits.ErrorImportar as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 507
    carpeta = os.path.join(editor_fotos.CARPETA_FOTOS, "importando")
    os.makedirs(carpeta, exist_ok=True)
    fd, ruta = tempfile.mkstemp(suffix=".fits", dir=carpeta)
    try:
        with os.fdopen(fd, "wb") as f:
            while True:
                trozo = request.stream.read(1 << 20)
                if not trozo:
                    break
                f.write(trozo)
        if os.path.getsize(ruta) == 0:
            raise importar_fits.ErrorImportar(_("El fichero ha llegado vacío"))
        estado = importar_fits.importar_en_hilo(ruta, nombre, request.args.get("objeto", ""))
    except Exception as e:
        try:
            os.remove(ruta)
        except OSError:
            pass
        if not isinstance(e, importar_fits.ErrorImportar):
            log.exception("Error recibiendo el FITS a importar")
        return jsonify({"ok": False, "mensaje": str(e)}), 400
    return jsonify(dict(estado, ok=True))


@app.route("/galeria/importar/estado")
def galeria_importar_estado():
    return jsonify(dict(importar_fits.ESTADO))


@app.route("/galeria/puntuar", methods=["POST"])
def galeria_puntuar():
    """Puntúa en segundo plano los apilados de la galería que aún no tienen nota (nota_apilado.py)."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("Hace falta iniciar sesión")}), 401
    carpeta = editor_fotos.CARPETA_FOTOS
    rutas = []
    for f in sorted(os.listdir(carpeta)):
        ruta = os.path.join(carpeta, f)
        if (not f.lower().endswith(".jpg") or not os.path.isfile(os.path.splitext(ruta)[0] + ".fits")
                or nota_apilado.leer(ruta)):
            continue
        meta = luna_anotada.meta_de(ruta)
        if not luna_anotada.es_luna(f, meta) and not manchas_solares.es_sol(f, meta):
            rutas.append(ruta)
    try:
        estado = nota_apilado.puntuar_varias(rutas)
    except RuntimeError as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    return jsonify(dict(estado, ok=True))


@app.route("/galeria/puntuar/estado")
def galeria_puntuar_estado():
    return jsonify(dict(nota_apilado.TRABAJO))


SIN_TIPO = N_("Sin tipo")      # clave del filtro de la galería: se traduce al pintarla


def _partes_galeria(nombre):
    """
    (objeto, fecha AAAAMMDD, hora HHMMSS) del nombre de una foto o vídeo de la galería; un sufijo
    detrás de la hora ('Sol_20261101_111033_video.jpg', '..._nucleo') no forma parte de nada: sin
    quitarlo, la tarjeta se ordenaba por «111033video» y caía al final. Sin fecha: (base, '', '').
    """
    base = os.path.splitext(os.path.basename(nombre))[0]
    m = re.fullmatch(r"(.+)_(\d{8})_(\d{6})(?:_[A-Za-z]+)?", base)
    return (m.group(1), m.group(2), m.group(3)) if m else (base, "", "")


def _tipo_foto_galeria(carpeta, nombre):
    """Familia del objeto de una foto de la galería (ver catalogo_offline.categoria_objeto)."""
    base = os.path.splitext(nombre)[0]
    tipo = ""
    ruta_json = os.path.join(carpeta, base + ".json")
    if os.path.isfile(ruta_json):
        try:
            import json
            with open(ruta_json, "r", encoding="utf-8") as f:
                datos = json.load(f)
            tipo = catalogo_offline.categoria_objeto(datos.get("tipo") or "", datos.get("objeto") or "")
        except Exception:
            pass
    if not tipo:
        tipo = catalogo_offline.categoria_objeto("", editor_fotos.partes_nombre(nombre)[0].replace("_", " "))
    return tipo or SIN_TIPO


# ─── Rastros guardados (rastros.py): fotos que el apilado descartó por un rastro ───
# de avión, satélite o posible meteoro, para revisarlas y rescatar los meteoros.

def _rastro_valido(base):
    return isinstance(base, str) and re.fullmatch(r"rastro_\d{8}_\d{6}", base) is not None


@app.route("/galeria/rastros")
def galeria_rastros():
    if 'usuario' not in session:
        return redirect(url_for('login'))
    lista = rastros.listar()
    conteo = {}
    for d in lista:
        conteo[d.get("tipo")] = conteo.get(d.get("tipo"), 0) + 1
    filtros = [(clave, info, conteo[clave]) for clave, info in rastros.TIPOS_RASTRO.items() if clave in conteo]
    filtros.sort(key=lambda f: f[0] != "meteoro")   # los meteoros, lo primero
    return render_template("rastros.html", rastros=lista, filtros=filtros)


@app.route("/galeria/rastros/borrar", methods=["POST"])
def galeria_rastros_borrar():
    """{"base": "rastro_..."} borra uno; {"menos_meteoros": true} borra aviones y satélites."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("No autorizado")}), 403
    datos = request.get_json(silent=True) or {}
    if datos.get("menos_meteoros"):
        borrados = [d["base"] for d in rastros.listar() if d.get("tipo") != "meteoro"]
        for base in borrados:
            rastros.borrar(base)
        return jsonify({"ok": True, "borrados": borrados,
                        "mensaje": ngettext("{n} rastro borrado", "{n} rastros borrados", len(borrados))})
    base = datos.get("base")
    if not _rastro_valido(base):
        return jsonify({"ok": False, "mensaje": _("Rastro no válido")}), 400
    rastros.borrar(base)
    return jsonify({"ok": True, "borrados": [base], "mensaje": _("Rastro borrado")})


@app.route("/galeria/rastros/a-galeria", methods=["POST"])
def galeria_rastros_a_galeria():
    """Revela el FITS del rastro como una foto de la galería (en segundo plano, como Cámara)."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("No autorizado")}), 403
    base = (request.get_json(silent=True) or {}).get("base")
    if not _rastro_valido(base):
        return jsonify({"ok": False, "mensaje": _("Rastro no válido")}), 400
    carpeta = rastros.CARPETA_RASTROS
    ruta_fits_rastro = os.path.join(carpeta, base + ".fits")
    if not os.path.isfile(ruta_fits_rastro):
        return jsonify({"ok": False, "mensaje": _("Este rastro se guardó sin FITS (había poco disco): solo queda la miniatura.")}), 404
    try:
        import json
        with open(os.path.join(carpeta, base + ".json"), "r", encoding="utf-8") as f:
            datos = json.load(f)
    except Exception:
        datos = {}
    objeto = rastros.TIPOS_RASTRO.get(datos.get("tipo"), rastros.TIPOS_RASTRO["satelite"])["objeto"]
    fecha = datetime.strptime(base[len("rastro_"):], "%Y%m%d_%H%M%S")
    nombre = f"{editor_fotos.nombre_archivo_objeto(objeto)}_{fecha:%Y%m%d_%H%M%S}"
    ruta_jpg = os.path.join("static", "fotos", nombre + ".jpg")
    if os.path.exists(ruta_jpg):
        return jsonify({"ok": True, "mensaje": _("Ya estaba en la galería ({archivo}).", archivo=nombre + ".jpg"), "archivo": nombre + ".jpg"})
    if GUARDADO_FOTO["en_curso"]:
        return jsonify({"ok": False, "mensaje": _("Ya se está guardando una foto; espera a que termine.")}), 409
    # El FITS en bruto va con los de las fotos sueltas (se borra con la foto de la galería)
    os.makedirs(CARPETA_CRUDOS_GALERIA, exist_ok=True)
    ruta_crudo = os.path.join(CARPETA_CRUDOS_GALERIA, nombre + ".fits")
    import shutil
    shutil.copy2(ruta_fits_rastro, ruta_crudo)
    with fits.open(ruta_crudo) as hdul:
        datos_fits = np.asarray(hdul[0].data)
        patron = str(hdul[0].header.get("BAYERPAT") or "").strip().upper()
        exposicion = hdul[0].header.get("EXPTIME") or hdul[0].header.get("EXPOSURE") or datos.get("exposicion") or 0
    meta = apilado.metadatos_firma(None, ruta_crudo, 1, float(exposicion))
    meta.update({"objeto": objeto, "fecha": fecha, "tipo": catalogo_offline.categoria_objeto(objeto)})
    return jsonify(_revelar_noche_en_galeria(datos_fits, patron, ruta_jpg, meta, nombre))


@app.route("/eliminar-imagen", methods=["POST"])
def eliminar_imagen():
    if 'usuario' not in session:
        return jsonify({"error": _("No autorizado")}), 403

    datos = request.get_json(silent=True) or {}
    nombre = str(datos.get("nombre", ""))

    # Solo nombres de fichero simples dentro de static/fotos: nada de "..", barras
    # ni rutas absolutas (antes {"nombre": "../../config.ini"} borraba ese fichero)
    if nombre != os.path.basename(nombre) or not re.fullmatch(r"[A-Za-z0-9_.\-]+\.jpg", nombre):
        return jsonify({"error": _("Nombre de imagen no válido")}), 400

    carpeta_fotos = os.path.abspath(os.path.join("static", "fotos"))
    ruta_jpg = os.path.abspath(os.path.join(carpeta_fotos, nombre))
    if os.path.dirname(ruta_jpg) != carpeta_fotos:
        return jsonify({"error": _("Nombre de imagen no válido")}), 400

    # Se obtiene el nombre base para generar el nombre del FITS
    nombre_base, extension = os.path.splitext(nombre)
    nombre_fits = f"{nombre_base}.fits"
    ruta_fits = os.path.join(carpeta_fotos, nombre_fits)
    # Si estaba en la galería pública, al terminar se retira del hosting (publicar.py)
    try:
        with open(os.path.join(carpeta_fotos, f"{nombre_base}.json"), encoding="utf-8") as f:
            era_publica = bool((json.load(f) or {}).get("publicada"))
    except (OSError, ValueError, AttributeError):
        era_publica = False

    mensajes = []
    try:
        # Intentar eliminar el archivo JPG
        if os.path.exists(ruta_jpg):
            os.remove(ruta_jpg)
            mensajes.append(_("Imagen '{nombre}' eliminada.", nombre=nombre))
        else:
            mensajes.append(_("Imagen '{nombre}' no encontrada.", nombre=nombre))

        # Intentar eliminar el archivo FITS
        if os.path.exists(ruta_fits):
            os.remove(ruta_fits)
            mensajes.append(_("Archivo FITS '{nombre}' eliminado.", nombre=nombre_fits))
        else:
            mensajes.append(_("Archivo FITS '{nombre}' no encontrado.", nombre=nombre_fits))

        # FITS en bruto de una foto suelta de Cámara (static/fotos/crudos), si lo hay
        ruta_crudo = os.path.join(carpeta_fotos, "crudos", nombre_fits)
        if os.path.exists(ruta_crudo):
            os.remove(ruta_crudo)
            mensajes.append(_("FITS en bruto eliminado."))

        # Datos de la firma (JSON hermano), si los hay
        ruta_json = os.path.join(carpeta_fotos, f"{nombre_base}.json")
        if os.path.exists(ruta_json):
            os.remove(ruta_json)
        # Original apartado por el editor (static/fotos/originales), si lo hay
        editor_fotos.borrar_original(os.path.join(carpeta_fotos, nombre_base))
        if era_publica:
            publicar.al_borrar(nombre)

        return jsonify({"ok": True, "mensaje": "✅ " + " ".join(mensajes)})
    except Exception as e:
        return jsonify({"error": _("❌ Error al eliminar: {e}", e=e)})


@app.route("/galeria/compartir/<nombre>")
def galeria_compartir(nombre):
    """
    Devuelve la foto firmada para compartirla o descargarla. Las guardadas con firma
    se sirven tal cual; las antiguas (sin JSON hermano) se firman al vuelo con lo que
    se pueda recuperar del nombre del archivo y del FITS. ?descargar=1 fuerza la descarga.
    """
    if 'usuario' not in session:
        return redirect(url_for('login'))
    carpeta_fotos = os.path.abspath(os.path.join("static", "fotos"))
    ruta_jpg = os.path.abspath(os.path.join(carpeta_fotos, nombre))
    if (nombre != os.path.basename(nombre) or not re.fullmatch(r"[A-Za-z0-9_.\-]+\.jpg", nombre)
            or os.path.dirname(ruta_jpg) != carpeta_fotos or not os.path.isfile(ruta_jpg)):
        return _("Imagen no encontrada"), 404
    descargar = request.args.get("descargar") == "1"
    nombre_salida = f"{os.path.splitext(nombre)[0]}_ScopePower.jpg"
    meta = firma.meta_de_archivo(ruta_jpg)
    if meta.get("firmada"):
        return send_file(ruta_jpg, mimetype="image/jpeg", as_attachment=descargar, download_name=nombre_salida)
    imagen = cv2.imread(ruta_jpg)
    if imagen is None:
        return _("No se pudo leer la imagen"), 500
    firma.completar_observatorio(meta)
    firmada = firma.firmar(imagen, meta)
    ok, jpg = cv2.imencode(".jpg", firmada, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        return _("No se pudo codificar la imagen"), 500
    return send_file(io.BytesIO(jpg.tobytes()), mimetype="image/jpeg", as_attachment=descargar, download_name=nombre_salida)


@app.route("/galeria/publicar/<nombre>", methods=["POST"])
@app.route("/galeria/retirar/<nombre>", methods=["POST"])
def galeria_publicar(nombre):
    """Marca o retira una foto de la galería pública (publicar.py) y pone la cola de subida en marcha."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "error": _("No autorizado")}), 403
    publicada = request.path.startswith("/galeria/publicar/")
    falta = publicar.por_que_no()
    if falta and publicada:
        return jsonify({"ok": False, "error": falta, "configurar": True}), 409
    try:
        publicar.marcar(nombre, publicada)
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        log.exception("Error al marcar %s para la galería pública", nombre)
        return jsonify({"ok": False, "error": _("No se pudo marcar la foto: {e}", e=e)}), 500
    return jsonify({"ok": True, "publicada": publicada, "estado": publicar.estado()})


@app.route("/publicar/estado")
def publicar_estado():
    """Cómo va la cola de subida de la galería pública (para la píldora de la galería)."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "error": _("No autorizado")}), 403
    return jsonify(publicar.estado())


@app.route("/publicar/sincronizar", methods=["POST"])
def publicar_sincronizar():
    """Vuelve a comparar la galería con el hosting y sube o borra lo que falte."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "error": _("No autorizado")}), 403
    if not publicar.sincronizar(verificar=True):
        return jsonify({"ok": False, "error": publicar.por_que_no()}), 409
    return jsonify({"ok": True, "estado": publicar.estado()})



@app.route("/publicar/config", methods=["GET", "POST"])
def publicar_config():
    """[Publicar] de config.ini y la clave del hosting (secretos.ini) desde Configuración. La clave nunca se devuelve."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "error": _("No autorizado")}), 403
    if request.method == "POST":
        datos = request.get_json(silent=True) or {}
        url_base = str(datos.get("url_base", "")).strip().rstrip("/")
        if url_base and not publicar.url_valida(url_base):
            return jsonify({"ok": False, "error": _("La dirección del hosting debe empezar por https://")}), 400
        nombre = str(datos.get("nombre", "")).strip()
        if nombre and not publicar.slug(nombre):
            return jsonify({"ok": False, "error": _("El nombre solo admite letras, números y guiones (de 2 a 41)")}), 400
        coordenadas = str(datos.get("coordenadas", "redondeadas")).strip().lower()
        if coordenadas not in ("redondeadas", "ninguna"):
            coordenadas = "redondeadas"
        _guardar_en_config("Publicar", {"activado": "true" if datos.get("activado") else "false", "url_base": url_base,
                                        "nombre": publicar.slug(nombre) if nombre else "",
                                        "autor_publico": str(datos.get("autor_publico", "")).strip()[:60], "coordenadas": coordenadas})
        clave = str(datos.get("clave", "")).strip()
        if clave:
            secretos.guardar(publicar.CLAVE_SECRETO, clave)
        log.info("Galería pública configurada: %s, nombre %r", "activada" if datos.get("activado") else "desactivada", publicar.slug(nombre))
        if publicar.leer_config()["configurado"]:
            publicar.sincronizar(verificar=True)
    cfg = publicar.leer_config()
    return jsonify({"ok": True, "activado": cfg["activado"], "url_base": cfg["url_base"], "nombre": cfg["nombre"],
                    "nombre_autor": publicar.slug(cfg["autor"]), "autor_publico": cfg["autor_publico"], "coordenadas": cfg["coordenadas"],
                    "clave_puesta": bool(cfg["clave"]), "configurado": cfg["configurado"], "falta": publicar.por_que_no(cfg),
                    "url": publicar.url_publica(cfg), "estado": publicar.estado()})

@app.route("/publicar/probar", methods=["POST"])
def publicar_probar():
    """Comprueba el endpoint del hosting y la clave (Configuración)."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "error": _("No autorizado")}), 403
    try:
        hosting = publicar.probar()
    except publicar.ErrorHosting as e:
        return jsonify({"ok": False, "error": str(e)})
    return jsonify({"ok": True, "hosting": hosting, "url": publicar.url_publica()})

@app.route("/planetario/fotos")
def planetario_fotos():
    """Fotos de la galería que se pueden pintar sobre el cielo del planetario, con sus esquinas en RA/Dec (fondo_planetario.py)."""
    if 'usuario' not in session:
        return jsonify({"error": "sin sesión"}), 401
    try:
        fotos, resolviendo = fondo_planetario.lista()
        return jsonify({"ok": True, "fotos": fotos, "pendientes": sum(1 for f in fotos if f.get("modo") != "completa"),
                        "resolviendo": resolviendo})
    except Exception as e:
        log.exception("Error listando las fotos para el planetario")
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/planetario/dss/<path:ruta>")
def planetario_dss(ruta):
    """Tesela del «Cielo real» (DSS2 color): la guardada en datos/dss/ o, si hay red, descargada y guardada."""
    datos = teselas_dss.obtener(ruta)
    if datos is None:
        return "", 404
    respuesta = Response(datos, mimetype="image/jpeg")
    respuesta.headers["Cache-Control"] = "public, max-age=2592000"
    return respuesta


@app.route("/planetario/giro")
def planetario_giro():
    """
    Giro previsto de la cámara apuntando a ?ra_h&dec_deg ahora, con la misma previsión que el
    mosaico (mosaico.wcs_previsto: orientación respecto a los ejes si está calibrada; si no, el
    último plate solving; si no, norte arriba). Así el rectángulo del planetario y la rejilla
    del mosaico salen con el mismo giro.
    """
    try:
        ra_h, dec = float(request.args["ra_h"]), float(request.args["dec_deg"])
        campo = mosaico.campo_camara()
        wcs, origen = mosaico.wcs_previsto(ra_h, dec, campo, (LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO))
        return jsonify({"ok": True, "grados": round(mosaico.angulo_de(mosaico.cd_de(wcs)), 1), "origen": origen})
    except (KeyError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        log.warning("Giro previsto para el planetario no disponible: %s", e)
        return jsonify({"ok": False, "error": str(e)})


@app.route("/planetario/dss-estado")
def planetario_dss_estado():
    """Cuánto ocupa la caché del «Cielo real» y si hay red con el DSS."""
    return jsonify(teselas_dss.estado())


@app.route("/planetario/foto/<nombre>")
def planetario_foto(nombre):
    """La foto de la galería reducida para pintarla en el planetario (se hace la primera vez)."""
    if 'usuario' not in session:
        return redirect(url_for('login'))
    try:
        # La versión que dice la lista (?v=completa o ?v=editada) si ya está hecha; ?modo=jpg, el JPG de la galería
        ruta = None
        if request.args.get("modo") != "jpg":
            editor_fotos.rutas(nombre)
            ruta = fondo_planetario.ruta_preparada(nombre, "editada" if request.args.get("v") == "editada" else "completa")
        if ruta is None:
            ruta = fondo_planetario.miniatura(nombre)
    except editor_fotos.ErrorEditor as e:
        return str(e), 404
    except Exception as e:
        log.exception("Error reduciendo la foto para el planetario")
        return str(e), 500
    respuesta = send_file(ruta, mimetype="image/jpeg")
    respuesta.headers["Cache-Control"] = "private, max-age=86400"
    return respuesta


@app.route("/galeria/anotaciones/<nombre>")
def galeria_anotaciones(nombre):
    """
    Objetos del campo de una foto de la galería, situados sobre su JPG (galeria_anotada.py):
    los pinta el visor como una capa encima de la foto. La primera vez resuelve el FITS con
    ASTAP (unos segundos); después sale de datos/anotaciones_galeria.json. Las fotos de la
    Luna no se resuelven: llevan sus mares, cráteres y montes (luna_anotada.py); las del Sol,
    sus manchas y el Número de Wolf (manchas_solares.py; ?sensibilidad=baja|normal|alta y
    ?detectar=1 para volver a contar aunque haya un conteo guardado).
    """
    try:
        __, ruta_jpg, __, __ = editor_fotos.rutas(nombre)
        meta = luna_anotada.meta_de(ruta_jpg)
        if manchas_solares.es_sol(nombre, meta):
            obs = firma.datos_observatorio()
            return jsonify(manchas_solares.objetos_foto(nombre, (obs["latitud"], obs["longitud"]), request.args.get("sensibilidad"),
                                                        forzar=request.args.get("detectar") == "1"))
        if luna_anotada.es_luna(nombre, meta):
            obs = firma.datos_observatorio()
            return jsonify(luna_anotada.objetos_foto(nombre, (obs["latitud"], obs["longitud"])))
        return jsonify(galeria_anotada.objetos_foto(nombre))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error anotando la foto de la galería")
        return jsonify({"ok": False, "mensaje": _("No se pudo anotar: {e}", e=e)}), 500


@app.route("/galeria/wolf/<nombre>", methods=["POST"])
def galeria_wolf_guardar(nombre):
    """
    Guarda el conteo de manchas corregido en el visor ({manchas, disco, sensibilidad}): queda en el
    JSON de la foto y en la serie datos/numero_wolf.csv. Devuelve la capa ya guardada.
    """
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("Hace falta iniciar sesión")}), 401
    try:
        obs = firma.datos_observatorio()
        return jsonify(manchas_solares.guardar(nombre, request.get_json(silent=True) or {}, (obs["latitud"], obs["longitud"])))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error guardando el Número de Wolf")
        return jsonify({"ok": False, "mensaje": _("No se pudo guardar: {e}", e=e)}), 500


@app.route("/galeria/sol/medidas/<nombre>")
def galeria_sol_medidas(nombre):
    """
    Oscurecimiento del limbo por colores, temperatura según la profundidad y diámetro de una foto
    del Sol (fotometria_solar.py), medidos sobre su crudo; se guardan en datos/medidas_sol.json.
    """
    try:
        __, ruta_jpg, __, __ = editor_fotos.rutas(nombre)
        if not manchas_solares.es_sol(nombre, luna_anotada.meta_de(ruta_jpg)):
            return jsonify({"ok": False, "mensaje": _("La foto no es del Sol")}), 409
        obs = firma.datos_observatorio()
        r = fotometria_solar.medir(nombre, (obs["latitud"], obs["longitud"]), forzar=request.args.get("forzar") == "1")
        return jsonify(dict(r, ok=True))
    except (editor_fotos.ErrorEditor, fotometria_solar.ErrorFotometria) as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error midiendo la foto del Sol")
        return jsonify({"ok": False, "mensaje": _("No se pudo medir: {e}", e=e)}), 500


@app.route("/galeria/sol/medir", methods=["POST"])
def galeria_sol_medir():
    """Mide en segundo plano las fotos del Sol con crudo que aún no tienen medida (la serie del diámetro)."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("Hace falta iniciar sesión")}), 401
    carpeta = editor_fotos.CARPETA_FOTOS
    nombres = [f for f in os.listdir(carpeta) if f.lower().endswith(".jpg")
               and manchas_solares.es_sol(f, luna_anotada.meta_de(os.path.join(carpeta, f))) and editor_dia.es_foto_dia(f)]
    obs = firma.datos_observatorio()
    try:
        estado = fotometria_solar.medir_varias(fotometria_solar.pendientes(nombres), (obs["latitud"], obs["longitud"]))
    except RuntimeError as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    return jsonify(dict(estado, ok=True))


@app.route("/galeria/sol/medir/estado")
def galeria_sol_medir_estado():
    return jsonify(dict(fotometria_solar.TRABAJO))


@app.route("/galeria/wolf/<nombre>/olvidar", methods=["POST"])
def galeria_wolf_olvidar(nombre):
    """Quita el conteo guardado de la foto y vuelve a detectar las manchas ({sensibilidad})."""
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("Hace falta iniciar sesión")}), 401
    try:
        obs = firma.datos_observatorio()
        datos = request.get_json(silent=True) or {}
        return jsonify(manchas_solares.olvidar(nombre, (obs["latitud"], obs["longitud"]), datos.get("sensibilidad")))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error olvidando el Número de Wolf")
        return jsonify({"ok": False, "mensaje": _("No se pudo volver a contar: {e}", e=e)}), 500


# ─── Editor de fotos de la galería (editor_fotos.py) ─────────────────────────
# Reprocesa el FITS guardado junto al JPG con los controles del apilado, el
# estirado nuevo o el clásico, la firma y el nombre del objeto.

@app.route("/galeria/editar/<nombre>")
def galeria_editar(nombre):
    if 'usuario' not in session:
        return redirect(url_for('login'))
    try:
        info = editor_fotos.info_foto(nombre)
    except editor_fotos.ErrorEditor as e:
        return str(e), 404
    return render_template("editar_foto.html", info=info, mostrar_volver=True)


@app.route("/galeria/editar/<nombre>/original")
def galeria_editar_original(nombre):
    """El JPG con el que se compara: el original apartado si ya se guardó alguna vez, si no el actual."""
    try:
        ruta = editor_fotos.jpg_original(nombre)
    except editor_fotos.ErrorEditor as e:
        return str(e), 404
    if not os.path.isfile(ruta):
        return _("Imagen no encontrada"), 404
    r = send_file(ruta, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/galeria/editar/<nombre>/guardada")
def galeria_editar_guardada(nombre):
    """La foto tal como está ahora en la galería, reducida: lo primero que enseña el editor de una foto ya editada."""
    try:
        jpg = editor_fotos.jpg_guardado(nombre, editor_fotos.lado_vista({"lado_vista": request.args.get("lado")}))
    except editor_fotos.ErrorEditor as e:
        return str(e), 404
    r = Response(jpg, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/galeria/editar/<nombre>/vista", methods=["POST"])
def galeria_editar_vista(nombre):
    """
    Vista previa del FITS reprocesado con los ajustes que manda la web, hasta la
    base de color: un solo cuerpo binario con el JPEG de la base, el PNG de las
    máscaras de estrellas y el PNG de la firma seguidos; la cabecera X-Vista
    (JSON) dice cuánto mide cada parte, el nivel del cielo y si la base es la
    guardada de la última vez (sin procesar). Los ajustes rápidos (brillo,
    temperatura, SCNR, saturación, curvas) los hace el navegador
    (static/js/retoque.js).
    """
    datos = request.get_json(silent=True) or {}
    try:
        paquete = editor_fotos.vista_previa(nombre, datos)
    except editor_fotos.ErrorEditor as e:
        return jsonify({"error": str(e)}), 409
    except Exception as e:
        log.exception("Error en la vista previa del editor")
        return jsonify({"error": _("No se pudo procesar: {e}", e=e)}), 500
    partes = ("base", "mascaras", "firma", "estrellas", "catalogo", "realce")   # las tres últimas: estrellas aparte, o vacías
    cabecera = {k: len(paquete[k]) for k in partes}
    cabecera.update(fondo=paquete["fondo"], ancho=paquete["ancho"], alto=paquete["alto"], guardada=bool(paquete.get("guardada")),
                    gradiente=paquete.get("gradiente"))
    r = Response(b"".join(paquete[k] for k in partes), mimetype="application/octet-stream")
    r.headers["X-Vista"] = json.dumps(cabecera)
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/galeria/editar/<nombre>/guardar", methods=["POST"])
def galeria_editar_guardar(nombre):
    datos = request.get_json(silent=True) or {}
    try:
        return jsonify(editor_fotos.guardar(nombre, datos))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409


@app.route("/galeria/editar/<nombre>/completa", methods=["POST"])
def galeria_editar_completa(nombre):
    """Procesa la foto entera a resolución completa con los ajustes del editor, sin guardarla (estado en /galeria/editar-completa)."""
    datos = request.get_json(silent=True) or {}
    try:
        return jsonify(editor_fotos.resolucion_completa(nombre, datos))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409


@app.route("/galeria/editar-completa")
def galeria_editar_completa_estado():
    return jsonify(editor_fotos.COMPLETA)


@app.route("/galeria/editar-completa/<int:ident>.jpg")
def galeria_editar_completa_jpg(ident):
    jpg = editor_fotos.jpg_completa(ident)
    if jpg is None:
        return _("Imagen no encontrada"), 404
    r = Response(jpg, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/galeria/editar/<nombre>/tiff", methods=["POST"])
def galeria_editar_tiff(nombre):
    """Procesa la foto entera con los ajustes del editor y la prepara como TIFF de 16 bits (estado en /galeria/editar-tiff)."""
    datos = request.get_json(silent=True) or {}
    try:
        return jsonify(editor_fotos.exportar_tiff(nombre, datos))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409


@app.route("/galeria/editar-tiff")
def galeria_editar_tiff_estado():
    return jsonify(editor_fotos.TIFF)


@app.route("/galeria/editar-tiff/<int:ident>.tif")
def galeria_editar_tiff_descargar(ident):
    tiff = editor_fotos.tiff_exportado(ident)
    if tiff is None:
        return _("Imagen no encontrada"), 404
    datos, nombre_tiff = tiff
    r = Response(datos, mimetype="image/tiff")
    r.headers["Content-Disposition"] = 'attachment; filename="%s"' % nombre_tiff
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/galeria/editar/<nombre>/norte", methods=["POST"])
def galeria_editar_norte(nombre):
    """Giro y espejo que dejan el norte arriba y el este a la izquierda (plate solving del FITS; unos segundos)."""
    try:
        giro, espejo = editor_fotos.giro_norte(nombre)
        return jsonify({"ok": True, "giro": giro, "espejo": espejo})
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error buscando el norte de la foto")
        return jsonify({"ok": False, "mensaje": _("No se pudo resolver: {e}", e=e)}), 500


@app.route("/galeria/editar/<nombre>/centrar", methods=["POST"])
def galeria_editar_centrar(nombre):
    """
    Centro del encuadre para el zoom del editor: {"modo": "toque", "u", "v", "ajustes": {...}}
    deshace el encuadre de la vista previa que se ve (hecha con esos ajustes) para
    saber qué píxel del FITS se tocó; {"modo": "objeto"} busca el objeto por sus
    coordenadas con el plate solving de la foto (unos segundos la primera vez).
    Devuelve {"ok", "centro": [fx, fy], "mensaje"}.
    """
    datos = request.get_json(silent=True) or {}
    try:
        if datos.get("modo") == "objeto":
            centro, mensaje = editor_fotos.centro_objeto(nombre)
            return jsonify({"ok": True, "centro": centro, "mensaje": mensaje[0].upper() + mensaje[1:]})
        centro = editor_fotos.centro_desde_toque(nombre, datos.get("ajustes") or {}, datos.get("u"), datos.get("v"))
        return jsonify({"ok": True, "centro": centro, "mensaje": _("Encuadre centrado donde has tocado")})
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error centrando el encuadre del editor")
        return jsonify({"ok": False, "mensaje": _("No se pudo centrar: {e}", e=e)}), 500


@app.route("/galeria/editar-estado")
def galeria_editar_estado():
    return jsonify(editor_fotos.EDICION)


@app.route("/galeria/editar/<nombre>/separar", methods=["POST"])
def galeria_editar_separar(nombre):
    """
    Separa las estrellas de la foto con StarNet2 (estrellas_aparte.py) en un hilo:
    varios minutos; la web sondea /galeria/separar-estado. Si ya están separadas,
    contesta al momento con listas=True.
    """
    if 'usuario' not in session:
        return jsonify({"ok": False, "mensaje": _("No autorizado")}), 403
    try:
        return jsonify(dict(editor_fotos.separar_estrellas(nombre), ok=True))
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409


@app.route("/galeria/separar-estado")
def galeria_separar_estado():
    return jsonify(editor_fotos.estado_separacion(request.args.get("nombre")))


@app.route("/galeria/editar/<nombre>/restaurar", methods=["POST"])
def galeria_editar_restaurar(nombre):
    try:
        editor_fotos.restaurar(nombre)
    except editor_fotos.ErrorEditor as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    return jsonify({"ok": True, "mensaje": _("Foto restaurada a su original")})


# ───────────────────────── Editor de día de la galería (editor_dia.py) ─────────────────────────
@app.route("/galeria/editar-dia/<nombre>")
def galeria_editar_dia(nombre):
    if 'usuario' not in session:
        return redirect(url_for('login'))
    try:
        info = editor_dia.info(nombre)
    except (editor_dia.ErrorEditorDia, editor_fotos.ErrorEditor) as e:
        return str(e), 404
    return render_template("editar_dia.html", info=info, config_video=_config_video(), mostrar_volver=True)


@app.route("/galeria/editar-dia/<nombre>/vista", methods=["POST"])
def galeria_editar_dia_vista(nombre):
    """JPEG de la foto revelada con los ajustes que manda la web, a unos 800 px."""
    datos = request.get_json(silent=True) or {}
    try:
        jpg = editor_dia.vista_previa(nombre, datos)
    except (editor_dia.ErrorEditorDia, editor_fotos.ErrorEditor) as e:
        return jsonify({"error": str(e)}), 409
    except Exception as e:
        log.exception("Error en la vista previa del editor de día")
        return jsonify({"error": _("No se pudo revelar: {e}", e=e)}), 500
    r = Response(jpg, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return r


@app.route("/galeria/editar-dia/<nombre>/guardar", methods=["POST"])
def galeria_editar_dia_guardar(nombre):
    datos = request.get_json(silent=True) or {}
    try:
        return jsonify(editor_dia.guardar(nombre, datos))
    except (editor_dia.ErrorEditorDia, editor_fotos.ErrorEditor) as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409


@app.route("/galeria/editar-dia-estado")
def galeria_editar_dia_estado():
    """El guardado del editor de día y el apilado del vídeo (si se está volviendo a apilar)."""
    return jsonify({"guardado": editor_dia.EDICION, "apilado": apilado_video.trabajo_apilado_video.estado()})


@app.route("/galeria/editar-dia/<nombre>/reapilar", methods=["POST"])
def galeria_editar_dia_reapilar(nombre):
    """{pct, ajustes, rotacion_campo}: vuelve a apilar el vídeo de la foto y la sustituye en la galería."""
    datos = request.get_json(silent=True) or {}
    conf = _config_video()
    try:
        hdr = editor_dia.cabecera(nombre)
        nombre_video = str((hdr or {}).get("VIDEO") or "")
        contexto = dict(_contexto_rotacion_video(),
                        rotacion_campo=apilado_video.modo_rotacion(datos.get("rotacion_campo") or conf["rotacion_campo"]))
        estado = editor_dia.reapilar(
            nombre, datos.get("pct", conf["mejores_pct"]),
            lambda rgb8, cubo16, info: _guardar_apilado_video_en_galeria(nombre_video, rgb8, cubo16, info),
            ajustes=datos.get("ajustes") or {}, contexto=contexto)
    except (editor_dia.ErrorEditorDia, editor_fotos.ErrorEditor) as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    return jsonify({"ok": True, "estado": estado})


@app.route("/galeria/editar-dia/<nombre>/restaurar", methods=["POST"])
def galeria_editar_dia_restaurar(nombre):
    try:
        editor_dia.restaurar(nombre)
    except (editor_dia.ErrorEditorDia, editor_fotos.ErrorEditor) as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    editor_dia.olvidar_cache()
    return jsonify({"ok": True, "mensaje": _("Foto restaurada a su original")})


# ───────────────────────── Luna 3D: montaje con una foto de la Luna (luna_3d.py) ─────────────────────────
def _lugar_observatorio():
    obs = firma.datos_observatorio()
    return obs["latitud"], obs["longitud"]


@app.route("/galeria/luna-3d/<nombre>")
def galeria_luna_3d(nombre):
    if 'usuario' not in session:
        return redirect(url_for('login'))
    try:
        info = luna_3d.info(nombre, _lugar_observatorio())
    except (luna_3d.ErrorLuna3D, editor_fotos.ErrorEditor) as e:
        return str(e), 404
    return render_template("luna_3d.html", info=info, mostrar_volver=True)


@app.route("/galeria/luna-3d/<nombre>/vista", methods=["POST"])
def galeria_luna_3d_vista(nombre):
    """JPEG del montaje con las opciones que manda la web, a unos 800 px; en X-Montaje, con qué fotos se hizo."""
    try:
        jpg, datos = luna_3d.vista_previa(nombre, request.get_json(silent=True) or {}, _lugar_observatorio())
    except (luna_3d.ErrorLuna3D, editor_fotos.ErrorEditor) as e:
        return jsonify({"error": str(e)}), 409
    except Exception as e:
        log.exception("Error en la vista previa de Luna 3D")
        return jsonify({"error": _("No se pudo componer: {e}", e=e)}), 500
    r = Response(jpg, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    r.headers["X-Montaje"] = json.dumps({k: datos[k] for k in ("relleno", "campo", "cubierto")})
    return r


@app.route("/galeria/luna-3d/<nombre>/guardar", methods=["POST"])
def galeria_luna_3d_guardar(nombre):
    """Compone el montaje a su tamaño y lo deja en la galería como una foto nueva."""
    try:
        datos = luna_3d.guardar(nombre, request.get_json(silent=True) or {}, _lugar_observatorio())
    except (luna_3d.ErrorLuna3D, editor_fotos.ErrorEditor) as e:
        return jsonify({"ok": False, "mensaje": str(e)}), 409
    except Exception as e:
        log.exception("Error guardando el montaje de Luna 3D")
        return jsonify({"ok": False, "mensaje": _("Error al guardar: {e}", e=e)}), 500
    voz.decir(_("Foto guardada en la galería"))
    return jsonify({"ok": True, "archivo": datos["archivo"], "mensaje": _("Guardada en la galería como {archivo}", archivo=datos["archivo"])})


@app.route("/configuracion")
def vista_configuracion():
    return render_template("configuracion.html")

@app.route("/config-datos")
def obtener_config_datos():
    cfg = _config_al_dia()
    return jsonify({
        "driver_telescopio": cfg["Dispositivos"]["driver_telescopio"],
        "driver_camara": cfg["Dispositivos"]["driver_camara"],
        "binning": cfg["Dispositivos"].getint("binning_camara"),
        "exposicion": cfg["Dispositivos"].getfloat("exposicion_captura"),
        "numero_maximo_imagenes": cfg["Dispositivos"].getint("numero_maximo_imagenes"),
        "ganancia_camara": cfg["Dispositivos"].get("ganancia_camara", "").strip(),   # "" = la del driver
        "focal_len": cfg["Dispositivos"].getfloat("focal_len"),
        "color_intensity": cfg["Dispositivos"].getfloat("color_intensity"),
        "zoom_preview": cfg["Dispositivos"].getint("zoom_preview"),
        "modo_apilado": apilado.leer_config_calidad()["modo"],    # mejores | incremental ([Apilado])
        "driver_enfocador": enfocador.leer_config()["driver"],      # [Enfocador]; vacío = sin enfocador
    })

@app.route("/camara/ganancia")
def camara_ganancia():
    """
    Ganancia configurada y, si la cámara está conectada, la actual y el rango
    del driver (GainMin/GainMax). Sin conectar solo devuelve la de config.ini.
    """
    salida = {"configurada": ganancia_configurada(), "conectada": camara.esta_conectado()}
    if salida["conectada"]:
        try:
            salida.update(camara.ejecutar(leer_ganancia, timeout=10))
        except ErrorHardware as e:
            salida["error"] = str(e)
    return jsonify(salida)


@app.route("/guardar-config-datos", methods=["POST"])
def guardar_config_datos():
    data = request.get_json()
    antes = _dispositivos()
    enfocador_antes = enfocador.leer_config()["driver"]
    # Leer, cambiar y guardar de una vez y con el cerrojo común: el 19-nov este guardado y el
    # del asentamiento llegaron en el mismo segundo y mezclaron config.ini (ver config_ini.py)
    with config_ini.editar() as cfg:
        for clave, valor in data.items():
            if clave in cfg["Dispositivos"] or clave in ("ganancia_camara",):
                cfg["Dispositivos"][clave] = str(valor).strip()
        # El modo de apilado va en [Apilado]; el apilador lo relee con cada foto
        if "modo_apilado" in data:
            if "Apilado" not in cfg:
                cfg["Apilado"] = {}
            modo = str(data["modo_apilado"]).strip().lower()
            cfg["Apilado"]["modo_apilado"] = modo if modo in ("mejores", "incremental") else "mejores"
        if "driver_enfocador" in data:
            if "Enfocador" not in cfg:
                cfg["Enfocador"] = {}
            cfg["Enfocador"]["driver"] = str(data["driver_enfocador"]).strip()
    _config_al_dia()               # el config global de la app, al día
    # Si cambia un driver, desconectar ese dispositivo: la siguiente conexión usa el nuevo
    despues = _dispositivos()
    avisos = []
    if despues["driver_camara"] != antes["driver_camara"] and camara.esta_conectado():
        camara.desconectar()
        avisos.append(_("cámara desconectada; se conectará con el driver nuevo"))
    if despues["driver_telescopio"] != antes["driver_telescopio"] and montura.esta_conectado():
        montura.desconectar()
        avisos.append(_("montura desconectada; pulsa Reconectar equipo en el inicio"))
    if enfocador.leer_config()["driver"] != enfocador_antes and enfocador_com.esta_conectado():
        enfocador_com.desconectar()
        avisos.append(_("enfocador desconectado; se conectará con el driver nuevo"))
    if avisos:
        return _("✅ Configuración guardada correctamente ({avisos})", avisos="; ".join(avisos))
    return _("✅ Configuración guardada correctamente")


# ───────────────────────── Asistente de configuración inicial ─────────────────────────
# Ventana paso a paso (templates/_asistente.html + static/js/asistente.js, incluidos en
# base.html) que se abre sola mientras config.ini tenga [General] asistente_pendiente = true
# (un config.ini recién creado desde la plantilla, ver config_inicial.py) y desde el botón de
# Configuración. Prueba la montura y la cámara de verdad, instala ASTAP si falta
# (instalar_astap.py) y al terminar lo guarda todo de una vez.
import instalar_astap


@app.context_processor
def _contexto_asistente():
    if not session.get('usuario'):
        return {}
    # humor_activado: el botón «Humor» de la barra solo se pinta si el usuario lo ha habilitado
    # en Avisos por voz de Configuración (base.html lo esconde desde el servidor, sin parpadeo)
    try:
        return {"asistente_pendiente": config_inicial.asistente_pendiente(),
                "humor_activado": humor.humorista.activado}
    except Exception:
        return {"asistente_pendiente": False, "humor_activado": False}


@app.route("/asistente/datos")
def asistente_datos():
    """Lo que ya está guardado, para rellenar el asistente."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    d = cfg["Dispositivos"] if "Dispositivos" in cfg else {}
    return jsonify({
        "pendiente": config_inicial.asistente_pendiente(),
        "focal_len": d.get("focal_len", ""),
        "driver_telescopio": d.get("driver_telescopio", ""),
        "driver_camara": d.get("driver_camara", ""),
        "exposicion": d.get("exposicion_captura", ""),
        "ganancia_camara": d.get("ganancia_camara", "").strip(),
        "latitud": LATITUD_OBSERVATORIO, "longitud": LONGITUD_OBSERVATORIO, "altitud": ALTITUD_OBSERVATORIO,
        "autor": firma.datos_observatorio(cfg)["autor"],
        "montura_conectada": montura.esta_conectado(),
        "camara_conectada": camara.esta_conectado(),
    })


def _asistente_leer_montura(tel):
    """Dentro del hilo de la montura: lo justo para demostrar que responde."""
    datos = {"ra": float(tel.RightAscension), "dec": float(tel.Declination), "nombre": None}
    try:
        datos["nombre"] = str(tel.Name)
    except Exception:
        pass
    return datos


def _asistente_leer_camara(cam):
    """Dentro del hilo de la cámara: sensor y ganancia, para el campo de visión y el paso de captura."""
    datos = {}
    for clave, atributo, tipo in (("ancho_px", "CameraXSize", int), ("alto_px", "CameraYSize", int),
                                  ("pixel_um", "PixelSizeX", float), ("nombre", "Name", str)):
        try:
            datos[clave] = tipo(getattr(cam, atributo))
        except Exception:
            datos[clave] = None
    datos["ganancia"] = leer_ganancia(cam)
    return datos


@app.route("/asistente/probar", methods=["POST"])
def asistente_probar():
    """
    {dispositivo: montura|camara, driver}: guarda el driver (TrabajadorCOM lo relee de config.ini
    al conectar) y conecta de verdad. Si se cancela el asistente, /asistente/restaurar-drivers
    deja el que había.
    """
    datos = request.get_json(silent=True) or {}
    dispositivo = datos.get("dispositivo")
    driver = str(datos.get("driver") or "").strip()
    if dispositivo not in ("montura", "camara") or not driver:
        return jsonify({"ok": False, "error": _("Elige un driver de la lista")}), 400
    if dispositivo == "montura":
        trabajador, clave, leer = montura, "driver_telescopio", _asistente_leer_montura
    else:
        trabajador, clave, leer = camara, "driver_camara", _asistente_leer_camara
    if _dispositivos()[clave] != driver:
        _guardar_en_config("Dispositivos", {clave: driver})
        if trabajador.esta_conectado():
            trabajador.desconectar()
    try:
        info = trabajador.ejecutar(leer, timeout=40)
    except ErrorHardware as e:
        log.info("Asistente: la %s no conecta con %s: %s", trabajador.nombre, driver, e)
        # consejo: el error ya trae el consejo general de _activar_seguimiento ("synscan" | "general")
        return jsonify({"ok": False, "error": str(e), "consejo": getattr(e, "consejo", "")})
    log.info("Asistente: %s conectada con %s: %s", trabajador.nombre, driver, info)
    return jsonify({"ok": True, "datos": info})


@app.route("/asistente/restaurar-drivers", methods=["POST"])
def asistente_restaurar_drivers():
    """Asistente cerrado sin terminar: vuelven los drivers que había antes de probar otros."""
    datos = request.get_json(silent=True) or {}
    actuales, cambios = _dispositivos(), {}
    for clave, trabajador in (("driver_telescopio", montura), ("driver_camara", camara)):
        valor = str(datos.get(clave) or "").strip()
        if valor and valor != actuales[clave]:
            cambios[clave] = valor
            if trabajador.esta_conectado():
                trabajador.desconectar()
    if cambios:
        _guardar_en_config("Dispositivos", cambios)
        log.info("Asistente cancelado: drivers restaurados %s", cambios)
    return jsonify({"ok": True, "restaurados": list(cambios)})


@app.route("/asistente/astap")
def asistente_astap():
    """Estado de ASTAP y su catálogo. ?campo=grados (lado corto del sensor) para recomendar catálogo."""
    try:
        campo = float(request.args.get("campo", ""))
    except ValueError:
        campo = None
    return jsonify(instalar_astap.estado(config_inicial.ruta_astap(), campo))


@app.route("/asistente/astap/instalar", methods=["POST"])
def asistente_astap_instalar():
    base = (request.get_json(silent=True) or {}).get("base")
    ok, motivo = instalar_astap.instalar(
        base, al_terminar=lambda ruta: _guardar_en_config("General", {"ruta_astap": ruta}))
    if ok:
        log.info("Asistente: instalando ASTAP con el catálogo %s en %s", base, instalar_astap.CARPETA_LOCAL)
    return jsonify({"ok": ok, "error": motivo, "progreso": instalar_astap.progreso()}), (200 if ok else 400)


@app.route("/asistente/astap/cancelar", methods=["POST"])
def asistente_astap_cancelar():
    instalar_astap.cancelar()
    return jsonify({"ok": True})


@app.route("/asistente/guardar", methods=["POST"])
def asistente_guardar():
    """Final del asistente: valida todo, lo guarda y quita la marca de configuración pendiente."""
    datos = request.get_json(silent=True) or {}
    dispositivos = {}
    try:
        focal = float(datos.get("focal_len"))
        if not 50 <= focal <= 5000:
            raise ValueError
        dispositivos["focal_len"] = f"{focal:g}"
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": _("La focal tiene que ser un número entre 50 y 5000 mm")}), 400
    if str(datos.get("exposicion", "")).strip():
        try:
            exposicion = float(datos["exposicion"])
            if not 0.001 <= exposicion <= 3600:
                raise ValueError
            dispositivos["exposicion_captura"] = f"{exposicion:g}"
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": _("La exposición tiene que estar entre 0,001 y 3600 s")}), 400
    if "ganancia_camara" in datos:
        ganancia = str(datos["ganancia_camara"]).strip()
        if ganancia and not ganancia.isdigit():
            return jsonify({"ok": False, "error": _("La ganancia tiene que ser un número entero (o vacía)")}), 400
        dispositivos["ganancia_camara"] = ganancia
    for clave in ("driver_telescopio", "driver_camara"):
        if str(datos.get(clave) or "").strip():
            dispositivos[clave] = str(datos[clave]).strip()

    if "latitud" in datos:
        error, __ = _guardar_observatorio({k: datos[k] for k in ("latitud", "longitud", "altitud", "autor") if k in datos}
                                         | {"origen": "asistente"}, hablar=False, stellarium=usar_stellarium())
        if error:
            return jsonify({"ok": False, "error": error}), 400

    antes = _dispositivos()
    _guardar_en_config("Dispositivos", dispositivos)
    despues = _dispositivos()
    if despues["driver_camara"] != antes["driver_camara"] and camara.esta_conectado():
        camara.desconectar()
    if despues["driver_telescopio"] != antes["driver_telescopio"] and montura.esta_conectado():
        montura.desconectar()

    general = {"asistente_pendiente": "false"}
    astap = instalar_astap.estado(config_inicial.ruta_astap())
    if astap["ruta"]:
        general["ruta_astap"] = astap["ruta"]
    _guardar_en_config("General", general)
    log.info("Asistente de configuración terminado: %s; ASTAP %s %s", dispositivos, astap["ruta"] or "no instalado", astap["catalogos"])
    voz.decir(_("Configuración guardada. ScopePower está listo"))
    humor.decir("configuracion_guardada")
    return jsonify({"ok": True, "astap": astap})

# ─────────────────────────────────────────────────────────────────────────────
#  Plan de la noche (ver plan_sesion.py): lista de objetos que se fotografían solos
# ─────────────────────────────────────────────────────────────────────────────

def _deps_plan():
    """Las piezas de ScopePower que necesita el hilo del plan (inyectadas para poder probarlo en seco)."""
    from types import SimpleNamespace

    def detener_apilado():
        bucle.detener(_("Plan de la noche: siguiente objeto"))
        pausar_apilado()
        if estado_captura.como_dict()["en_curso"]:
            estado_captura.cancelar.set()      # no esperar toda la exposición
        bucle.esperar_fin(90)

    def estado_apilado():
        e = apilado.obtener_estado_apilado()
        return {"total": e.get("total", 0), "procesando": e.get("procesando", False),
                "duracion_ultima_foto": e.get("duracion_ultima_foto")}

    def leer_dispositivos():
        cfg = configparser.ConfigParser(strict=False)
        cfg.read("config.ini")
        d = cfg["Dispositivos"] if "Dispositivos" in cfg else {}
        return {"numero_maximo_imagenes": d.get("numero_maximo_imagenes", "20"),
                "zoom_preview": d.get("zoom_preview", "0"),
                "exposicion_captura": d.get("exposicion_captura", "10")}

    def exposicion_config():
        try:
            return float(leer_dispositivos()["exposicion_captura"])
        except ValueError:
            return 10.0

    def reiniciar():
        bucle.detener(_("Plan de la noche"))
        reiniciar_apilado_global()

    return SimpleNamespace(
        lugar=lambda: (LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO),
        altura_general=lambda: float(ALTURA_MINIMA),
        exposicion_config=exposicion_config,
        goto_sincrono=goto_sincrono,
        arrancar_apilado=lambda usar_dark: _arrancar_apilado(True, usar_dark),
        detener_apilado=detener_apilado,
        estado_apilado=estado_apilado,
        guardar_galeria=guardar_apilado_en_galeria,
        esperar_guardado=esperar_guardado,
        reiniciar_apilado=reiniciar,
        anotar_objeto=lambda nombre, ra, dec, tipo: guardar_info_goto(nombre, {"type": tipo} if tipo else None, ra, dec, "Plan de la noche"),
        reprocesar_preview=_reprocesar_preview_en_segundo_plano,
        leer_dispositivos=leer_dispositivos,
        guardar_config=_guardar_en_config,
        calcular_altitud=lambda ra, dec: calcular_altitud(ra=ra, dec=dec),
        es_de_dia=es_de_dia,
        otro_trabajo_en_curso=_trabajos_en_curso,
        cancelar_centrado=lambda: centrado.trabajo_centrado.cancelar(),
        iniciar_mosaico=_mosaico_desde_plan,
        trabajo_mosaico=mosaico.trabajo_mosaico,
        bucle=bucle,
        decir=voz.decir,
    )


def _mosaico_desde_plan(nombre, ra_h, dec_deg, filas, columnas, solape_pct, fotos_por_tesela, usar_dark=True, tipo="", centrar=True):
    """Un objeto del plan que es un mosaico: lo lanza el trabajo del mosaico (el plan espera)."""
    motivo = _sin_espacio_en_disco()
    if motivo:
        raise RuntimeError(motivo)
    mosaico.trabajo_mosaico.iniciar(_deps_mosaico(), nombre, ra_h, dec_deg, filas, columnas, solape_pct, fotos_por_tesela,
                                    usar_dark=usar_dark, tipo=tipo, centrar=centrar, desde_plan=True)


def _resolver_nombre_plan(nombre):
    """
    Ficha para el plan: {nombre, ra_h, dec_deg, tipo, dinamico} o None. Misma cadena que el
    GoTo pero sin Stellarium: Luna y planetas (efemérides, se recalculan cada noche),
    catálogo local, cometas y asteroides del MPC y, por último, Internet.
    """
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        return None
    normalizado = reemplazar_numeros_en_texto(nombre)
    clave = quitar_tildes(normalizado.lower())
    if clave in ("sol", "sun"):
        raise ValueError(_("Al Sol no se va con el plan: usa el GoTo con el filtro solar puesto"))
    if clave in plan_sesion.CUERPOS:
        d = plan_sesion.CUERPOS[clave]
        ra, dec = plan_sesion.coordenadas_dinamicas({"dinamico": d, "ra_h": 0, "dec_deg": 0, "nombre": nombre},
                                                    LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO, Time.now())
        return {"nombre": plan_sesion.NOMBRES_CUERPOS[d], "ra_h": ra, "dec_deg": dec,
                "tipo": "Luna" if d == "moon" else "Planeta", "dinamico": d}
    # El nombre tal como lo escribió el usuario (M31, Vega), salvo que llevara números en letras
    nombre_bonito = nombre if quitar_tildes(nombre.lower()) == clave else normalizado
    ficha = catalogo_offline.buscar(normalizado)
    if ficha:
        return {"nombre": nombre_bonito, "ra_h": float(ficha["ra"]), "dec_deg": float(ficha["dec"]),
                "tipo": ficha.get("type") or "", "dinamico": None}
    if cuerpos_menores.buscar(normalizado) is not None:
        ra, dec, info_cm = cuerpos_menores.coordenadas(normalizado, LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO)
        return {"nombre": info_cm["nombre"], "ra_h": float(ra), "dec_deg": float(dec),
                "tipo": "Cometa" if info_cm["tipo"] == "cometa" else "Asteroide", "dinamico": "mpc:" + info_cm["nombre"]}
    try:
        c = SkyCoord.from_name(normalizado)
        return {"nombre": nombre_bonito, "ra_h": float(c.ra.hour), "dec_deg": float(c.dec.deg), "tipo": "", "dinamico": None}
    except Exception:
        return None


@app.route('/plan')
def plan_ver():
    """Lista, ajustes, visibilidad de cada objeto esta noche y el cronograma previsto."""
    plan = plan_sesion.leer()
    t = plan_sesion.trabajo_plan
    deps = _deps_plan()
    try:
        vis, programa = t.calcular(plan, deps=deps)
    except Exception as e:
        log.exception("Error calculando el plan de la noche")
        return jsonify({"error": str(e), "ajustes": plan["ajustes"], "objetos": plan["objetos"],
                        "estado": t.estado(), "resumen": plan_sesion.resumen(plan)}), 500
    pj = plan_sesion.programa_json(programa)
    previstos = {tr["id"]: tr for tr in pj["tramos"]}
    no_prog = {n["id"]: n for n in pj["no_programados"]}
    objetos = []
    for o in plan["objetos"]:
        d = dict(o)
        d["vis"] = vis.json(o["id"])
        if o["id"] in previstos:
            d["previsto"] = dict(previstos[o["id"]], programado=True)
        elif o["id"] in no_prog:
            d["previsto"] = {"programado": False, "motivo": no_prog[o["id"]]["motivo"],
                             "fotos_posibles": no_prog[o["id"]]["fotos_posibles"]}
        else:
            d["previsto"] = None
        objetos.append(d)
    altura_efectiva = max(float(plan["ajustes"]["altura_minima"]), float(ALTURA_MINIMA))
    return jsonify({
        "ajustes": plan["ajustes"], "objetos": objetos, "programa": pj,
        "noche_desde": plan_sesion._hhmm(vis.inicio), "noche_hasta": plan_sesion._hhmm(vis.fin),
        "noche_desde_ms": plan_sesion._ms(vis.inicio), "noche_hasta_ms": plan_sesion._ms(vis.fin),
        "ahora_ms": int(time.time() * 1000), "de_noche": vis.de_noche,
        "altura_efectiva": altura_efectiva, "altura_general": float(ALTURA_MINIMA),
        "tiempo_por_foto_s": round(plan_sesion.tiempo_por_foto(deps.exposicion_config(), plan.get("medido")), 1),
        "exposicion_config": deps.exposicion_config(),
        "estado": t.estado(), "version_lista": plan_sesion.version(), "resumen": plan_sesion.resumen(plan),
        "nombre": plan["nombre"], "planes": plan_sesion.planes(),
        "lugar": {"lat": LATITUD_OBSERVATORIO, "lon": LONGITUD_OBSERVATORIO, "alt": ALTITUD_OBSERVATORIO},
    })


@app.route('/plan/estado')
def plan_estado():
    return jsonify(plan_sesion.trabajo_plan.estado())


@app.route('/plan/objetos', methods=['POST'])
def plan_anadir():
    """{nombre, ra?, dec?, tipo?, fotos?, zoom?, exposicion?, giro?, mosaico?}: sin ra/dec se resuelve el nombre.
    mosaico = {filas, columnas, solape_pct}; fotos son entonces las de cada tesela."""
    datos = request.get_json(silent=True) or {}
    nombre = " ".join(str(datos.get("nombre", "")).split())
    if not nombre:
        return jsonify({"ok": False, "error": _("Falta el nombre del objeto")}), 400
    try:
        if datos.get("ra") is not None and datos.get("dec") is not None:
            clave = quitar_tildes(nombre.lower())
            if clave in ("sol", "sun"):
                raise ValueError(_("Al Sol no se va con el plan: usa el GoTo con el filtro solar puesto"))
            dinamico = plan_sesion.CUERPOS.get(clave)   # Luna y planetas: efemérides de cada noche
            ficha = {"nombre": plan_sesion.NOMBRES_CUERPOS[dinamico] if dinamico else nombre,
                     "ra_h": float(datos["ra"]), "dec_deg": float(datos["dec"]),
                     "tipo": str(datos.get("tipo") or ""), "dinamico": dinamico}
        else:
            ficha = _resolver_nombre_plan(nombre)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not ficha:
        return jsonify({"ok": False, "error": _("No encuentro «{nombre}» en los catálogos", nombre=nombre)}), 404
    try:
        o, dup = plan_sesion.anadir(ficha["nombre"], ficha["ra_h"], ficha["dec_deg"], ficha.get("tipo", ""),
                                    ficha.get("dinamico"), fotos=datos.get("fotos"), zoom=datos.get("zoom"),
                                    exposicion=datos.get("exposicion"), prioritario=bool(datos.get("prioritario")),
                                    giro=datos.get("giro"), mosaico=datos.get("mosaico"), en_plan=datos.get("plan") or None)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": _("Datos no válidos: {e}", e=e)}), 400
    plan = plan_sesion.leer()
    destino = next((p for p in plan_sesion.planes() if datos.get("plan") and plan_sesion.normalizar_clave(p["nombre"]) == plan_sesion.normalizar_clave(datos["plan"])), None)
    if destino and not destino["activo"]:
        return jsonify({"ok": True, "objeto": o, "duplicado": dup, "total": destino["total"], "plan": destino["nombre"]})
    return jsonify({"ok": True, "objeto": o, "duplicado": dup, "total": plan_sesion.resumen(plan)["total"], "plan": plan["nombre"]})


@app.route('/plan/objetos/<id_>', methods=['POST'])
def plan_editar(id_):
    datos = request.get_json(silent=True) or {}
    try:
        o = plan_sesion.editar(id_, **{k: datos[k] for k in ("fotos", "zoom", "exposicion", "nombre", "prioritario", "giro", "mosaico", "activo") if k in datos})
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": _("Datos no válidos: {e}", e=e)}), 400
    if o is None:
        return jsonify({"ok": False, "error": _("Ese objeto ya no está en el plan")}), 404
    return jsonify({"ok": True, "objeto": o})


@app.route('/plan/objetos/<id_>/borrar', methods=['POST'])
def plan_borrar(id_):
    t = plan_sesion.trabajo_plan
    actual = (t.estado().get("objeto") or {}).get("id")
    if t.en_curso and actual == id_:
        t.saltar()
    plan_sesion.borrar(id_)
    return jsonify({"ok": True, "total": plan_sesion.resumen()["total"]})


@app.route('/plan/objetos/<id_>/estado', methods=['POST'])
def plan_cambiar_estado(id_):
    datos = request.get_json(silent=True) or {}
    try:
        o = plan_sesion.cambiar_estado(id_, datos.get("estado"))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if o is None:
        return jsonify({"ok": False, "error": _("Ese objeto ya no está en el plan")}), 404
    return jsonify({"ok": True, "objeto": o})


@app.route('/plan/vaciar', methods=['POST'])
def plan_vaciar():
    if plan_sesion.trabajo_plan.en_curso:
        return jsonify({"ok": False, "error": _("Detén el plan antes de vaciarlo")}), 409
    plan_sesion.vaciar()
    return jsonify({"ok": True})


@app.route('/plan/planes')
def plan_planes():
    """Planes guardados con nombre y el nombre del activo."""
    return jsonify({"activo": plan_sesion.leer()["nombre"], "planes": plan_sesion.planes()})


@app.route('/plan/planes/<accion>', methods=['POST'])
def plan_planes_accion(accion):
    """{nombre, descartar?}: nombrar el activo, empezar uno nuevo, abrir uno guardado o borrarlo."""
    datos = request.get_json(silent=True) or {}
    nombre = str(datos.get("nombre") or "")
    if accion in ("nuevo", "abrir") and plan_sesion.trabajo_plan.en_curso:
        return jsonify({"ok": False, "error": _("Detén el plan antes de cambiar a otro")}), 409
    try:
        if accion == "nombrar":
            plan_sesion.nombrar(nombre)
        elif accion == "nuevo":
            plan_sesion.nuevo(nombre, descartar=bool(datos.get("descartar")))
        elif accion == "abrir":
            plan_sesion.abrir(nombre, descartar=bool(datos.get("descartar")))
        elif accion == "borrar":
            plan_sesion.borrar_plan(nombre)
        else:
            return jsonify({"ok": False, "error": _("Acción desconocida")}), 404
    except PermissionError as e:
        return jsonify({"ok": False, "error": str(e), "sin_nombre": True}), 409
    except (ValueError, OSError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "activo": plan_sesion.leer()["nombre"], "planes": plan_sesion.planes()})


@app.route('/plan/reiniciar-resultados', methods=['POST'])
def plan_reiniciar_resultados():
    if plan_sesion.trabajo_plan.en_curso:
        return jsonify({"ok": False, "error": _("Detén el plan antes de reiniciar los resultados")}), 409
    plan_sesion.reiniciar_resultados()
    return jsonify({"ok": True})


@app.route('/plan/ajustes', methods=['POST'])
def plan_ajustes():
    datos = request.get_json(silent=True) or {}
    try:
        ajustes = plan_sesion.guardar_ajustes(datos)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": _("Ajuste no válido: {e}", e=e)}), 400
    return jsonify({"ok": True, "ajustes": ajustes})


@app.route('/plan/messier', methods=['POST'])
def plan_messier():
    r = plan_sesion.messier_completo()
    return jsonify({"ok": True, **r, "total": plan_sesion.resumen()["total"]})


@app.route('/plan/importar', methods=['POST'])
def plan_importar():
    """
    {"plan": {...exportado por ScopePower...}}, {"nombres": "M31\\nM42\\n..."} (un nombre por línea)
    o {"telescopius_csv": "..."} (una lista exportada de Telescopius, con su encuadre).
    """
    datos = request.get_json(silent=True) or {}
    if datos.get("telescopius_csv"):
        try:
            objetos, malas = telescopius.leer_csv(str(datos["telescopius_csv"]))
        except telescopius.ErrorTelescopius as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        return jsonify(_importar_telescopius(objetos, malas))
    if isinstance(datos.get("plan"), dict):
        r = plan_sesion.importar(datos["plan"], _resolver_nombre_plan)
    elif datos.get("nombres"):
        r = plan_sesion.importar(str(datos["nombres"]), _resolver_nombre_plan)
    else:
        return jsonify({"ok": False, "error": _("No hay nada que importar: un plan de ScopePower o una lista de nombres")}), 400
    return jsonify({"ok": True, **r, "total": plan_sesion.resumen()["total"]})


def _ficha_cuerpo_telescopius(cuerpo):
    """Ficha con efemérides de un cuerpo del sistema solar de una lista de Telescopius
    (telescopius.cuerpo_movil): "luna", "marte"... o los nombres de un cometa o asteroide. None si no se puede."""
    if isinstance(cuerpo, str):
        return _resolver_nombre_plan(cuerpo)

    def buscar():
        return next((e for e in map(cuerpos_menores.buscar_seguro, cuerpo) if e), None)
    entrada = buscar()
    if entrada is None and cuerpos_menores.actualizar()[0]:     # listas del MPC sin bajar o viejas
        entrada = buscar()
    if entrada is None:
        return None
    ra, dec, info = cuerpos_menores.coordenadas(entrada["nombre"], LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO)
    return {"nombre": info["nombre"], "ra_h": float(ra), "dec_deg": float(dec),
            "tipo": "Cometa" if info["tipo"] == "cometa" else "Asteroide", "dinamico": "mpc:" + info["nombre"]}


def _importar_telescopius(objetos, malas):
    objetos, omitidos = telescopius.situar_cuerpos(objetos, _ficha_cuerpo_telescopius)
    r = plan_sesion.importar({"objetos": objetos}, _resolver_nombre_plan)
    r["no_encontrados"] = list(r.get("no_encontrados") or []) + list(malas)
    return {"ok": True, **r, "con_giro": sum(1 for o in objetos if o.get("giro") is not None),
            "moviles": sum(1 for o in objetos if o.get("dinamico")), "omitidos": omitidos,
            "total": plan_sesion.resumen()["total"]}


@app.route('/plan/telescopius')
def plan_telescopius():
    """Listas de Telescopius del usuario (API, con la clave de secretos.ini)."""
    clave = secretos.obtener("telescopius_clave")
    if not clave:
        return jsonify({"ok": True, "clave": False, "listas": []})
    try:
        return jsonify({"ok": True, "clave": True, "listas": telescopius.listas(clave)})
    except telescopius.ErrorTelescopius as e:
        return jsonify({"ok": False, "clave": True, "error": str(e)})


@app.route('/plan/telescopius/clave', methods=['POST'])
def plan_telescopius_clave():
    """Guarda (o borra, con "") la clave de la API de Telescopius en secretos.ini."""
    clave = str((request.get_json(silent=True) or {}).get("clave") or "").strip()
    if clave and not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", clave):
        return jsonify({"ok": False, "error": _("Esa clave no tiene la forma de una clave de la API de Telescopius")}), 400
    secretos.guardar("telescopius_clave", clave)
    return plan_telescopius()


@app.route('/plan/telescopius/importar', methods=['POST'])
def plan_telescopius_importar():
    """Trae al plan los objetos de una lista de Telescopius: {"lista": id}."""
    id_lista = str((request.get_json(silent=True) or {}).get("lista") or "")
    try:
        objetos, malas = telescopius.objetos_lista(secretos.obtener("telescopius_clave"), id_lista)
    except telescopius.ErrorTelescopius as e:
        return jsonify({"ok": False, "error": str(e)})
    if not objetos:
        return jsonify({"ok": False, "error": _("Esa lista de Telescopius no tiene objetos con coordenadas")})
    return jsonify(_importar_telescopius(objetos, malas))


@app.route('/plan/exportar')
def plan_exportar():
    import json as _json
    datos = _json.dumps(plan_sesion.exportar(), ensure_ascii=False, indent=1).encode("utf-8")
    nombre = f"plan_{datetime.now().strftime('%Y%m%d')}.json"
    return send_file(io.BytesIO(datos), mimetype="application/json", as_attachment=True, download_name=nombre)


@app.route('/plan/iniciar', methods=['POST'])
def plan_iniciar():
    motivo = _sin_espacio_en_disco()
    if motivo:
        return jsonify({"ok": False, "error": motivo}), 409
    if bucle.activo:
        return jsonify({"ok": False, "error": _("Hay un apilado en marcha: detenlo (y guárdalo si quieres) antes de empezar el plan")}), 409
    try:
        plan_sesion.trabajo_plan.iniciar(_deps_plan())
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    return jsonify({"ok": True, "estado": plan_sesion.trabajo_plan.estado()})


@app.route('/plan/pausar', methods=['POST'])
def plan_pausar():
    t = plan_sesion.trabajo_plan
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("El plan no está en marcha")}), 409
    t.pausar()
    return jsonify({"ok": True, "estado": t.estado()})


@app.route('/plan/reanudar', methods=['POST'])
def plan_reanudar():
    t = plan_sesion.trabajo_plan
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("El plan no está en marcha")}), 409
    motivo = _sin_espacio_en_disco() or _reanudar_con_pausa_darks()
    if motivo:
        return jsonify({"ok": False, "error": motivo}), 409
    t.reanudar()
    return jsonify({"ok": True, "estado": t.estado()})


@app.route('/plan/detener', methods=['POST'])
def plan_detener():
    t = plan_sesion.trabajo_plan
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("El plan no está en marcha")}), 409
    t.detener()
    return jsonify({"ok": True, "estado": t.estado()})


@app.route('/plan/saltar', methods=['POST'])
def plan_saltar():
    t = plan_sesion.trabajo_plan
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("El plan no está en marcha")}), 409
    t.saltar()
    return jsonify({"ok": True, "estado": t.estado()})


PUERTO_WEB = 5000


def _config_anuncio_ip():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    v = cfg["Voz"] if "Voz" in cfg else {}
    return {
        "anunciar_ip": str(v.get("anunciar_ip", "true")).lower() == "true",
        "intervalo_s": int(v.get("intervalo_anuncio_ip", 30)),
    }


anunciador = anuncio_ip.AnunciadorIP(PUERTO_WEB, voz.decir, intervalo_s=_config_anuncio_ip()["intervalo_s"])


# ─────────────────────────────────────────────────────────────────────────────
#  Modo Mosaico (ver mosaico.py): una región por teselas, apiladas y fundidas en una imagen
# ─────────────────────────────────────────────────────────────────────────────

def _deps_mosaico():
    """Las piezas de ScopePower que necesita el hilo del mosaico (como _deps_plan)."""
    from types import SimpleNamespace
    base = _deps_plan()
    return SimpleNamespace(
        lugar=base.lugar,
        goto_sincrono=goto_sincrono,
        arrancar_apilado=base.arrancar_apilado,
        detener_apilado=base.detener_apilado,
        estado_apilado=base.estado_apilado,
        reiniciar_apilado=base.reiniciar_apilado,
        leer_dispositivos=base.leer_dispositivos,
        guardar_config=_guardar_en_config,
        anotar_objeto=lambda nombre, ra, dec, tipo: guardar_info_goto(nombre, {"type": tipo} if tipo else None, ra, dec, "Mosaico"),
        guardar_galeria=guardar_mosaico_en_galeria,
        esperar_guardado=esperar_guardado,
        otro_trabajo_en_curso=_trabajos_en_curso,
        plan_en_marcha=lambda: (_("El plan de la noche está en marcha; detenlo antes.") if plan_sesion.trabajo_plan.en_curso else None),
        cancelar_centrado=lambda: centrado.trabajo_centrado.cancelar(),
        bucle=bucle,
        decir=voz.decir,
    )


def _posicion_montura_j2000():
    """(ra_h, dec_deg) J2000 de donde apunta la montura, o None si no se puede leer."""
    if not montura.esta_conectado():
        return None
    try:
        ra_m, dec_m = montura.ejecutar(lambda tel: (tel.RightAscension, tel.Declination), timeout=5, conectar=False)
        return coordenadas.desde_montura(ra_m, dec_m)
    except Exception as e:
        log.warning("Mosaico: no se pudo leer la posición de la montura: %s", e)
        return None


def _centro_mosaico(datos):
    """
    Centro del mosaico a partir de lo que manda la web: coordenadas explícitas, un nombre
    que resolver (misma cadena que el plan), el último GoTo o la posición de la montura.
    Devuelve {nombre, ra_h, dec_deg, tipo, fuente} o lanza ValueError. «fuente» (y el nombre por
    defecto «Mosaico») se guardan en español y mosaico.js los traduce al pintarlos.
    """
    nombre = " ".join(str(datos.get("nombre") or "").split())
    ra, dec = datos.get("ra_h"), datos.get("dec_deg")
    if ra is not None and dec is not None:
        tipo = str(datos.get("tipo") or "")
        if not tipo and nombre:
            ficha = catalogo_offline.buscar(nombre)
            tipo = (ficha or {}).get("type") or ""
        return {"nombre": nombre or "Mosaico", "ra_h": float(ra), "dec_deg": float(dec), "tipo": tipo, "fuente": N_("coordenadas")}
    if nombre:
        ficha = _resolver_nombre_plan(nombre)
        if not ficha:
            raise ValueError(_("No se encuentra «{nombre}» en los catálogos", nombre=nombre))
        return {"nombre": ficha["nombre"], "ra_h": ficha["ra_h"], "dec_deg": ficha["dec_deg"], "tipo": ficha.get("tipo") or "", "fuente": N_("nombre")}
    if ULTIMO_GOTO:
        # El GoTo de una tesela lleva el sufijo "· tesela k/N": el centro es el objeto, no la tesela
        objeto = re.sub(r"\s*·\s*tesela \d+/\d+$", "", str(ULTIMO_GOTO.get("objeto") or "")).strip() or "Mosaico"
        return {"nombre": objeto, "ra_h": float(ULTIMO_GOTO["ra"]), "dec_deg": float(ULTIMO_GOTO["dec"]),
                "tipo": apilado.tipo_objeto_goto(objeto), "fuente": N_("último GoTo")}
    pos = _posicion_montura_j2000()
    if pos is None:
        raise ValueError(_("No hay centro para el mosaico: apunta a un objeto, escribe un nombre o conecta la montura"))
    return {"nombre": "Mosaico", "ra_h": pos[0], "dec_deg": pos[1], "tipo": "", "fuente": N_("posición de la montura")}


def _previsualizar_mosaico(centro, filas, columnas, solape_pct, fotos=None, giro_manual=None):
    """
    Teselas previstas para dibujarlas en el planetario y en el panel: centros y esquinas en grados
    con el giro de la cámara que tendrá cada una a su hora (altacimutal), el solape real entre
    vecinas y la duración (ver mosaico.prever_rejilla).
    """
    campo = mosaico.campo_camara()
    conf = mosaico.leer_config()
    t = mosaico.trabajo_mosaico
    wcs_base, origen = None, ""
    wcs_ultimo = getattr(t, "_ultimo_wcs", None) if t.en_curso else None
    if giro_manual is not None and not t.en_curso:
        # Giro puesto a mano en el panel Encuadre del planetario (planificar): la rejilla lo sigue
        wcs_base = mosaico.wcs_tangente(centro["ra_h"] * 15.0, centro["dec_deg"],
                                        mosaico.cd_desde_angulo(campo["escala_arcsec"] / 3600.0, giro_manual),
                                        campo["ancho_px"], campo["alto_px"])
        origen = _("giro puesto a mano en Encuadre")
    elif wcs_ultimo is not None:
        wcs_base = mosaico.wcs_tangente(centro["ra_h"] * 15.0, centro["dec_deg"], mosaico.cd_de(wcs_ultimo), campo["ancho_px"], campo["alto_px"])
        origen = _("WCS de la tesela anterior")
    try:
        exposicion = float(_dispositivos_captura().get("exposicion_captura", 20))
    except Exception:
        exposicion = 20.0
    spf = plan_sesion.tiempo_por_foto(exposicion, (plan_sesion.leer() or {}).get("medido"))
    r = mosaico.prever_rejilla(centro["ra_h"], centro["dec_deg"], campo, filas, columnas, solape_pct,
                               fotos or conf["fotos_por_tesela"],
                               # Con giro a mano no se prevé cómo gira cada tesela: todas van con ese giro
                               None if giro_manual is not None and not t.en_curso else (LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO, ALTITUD_OBSERVATORIO),
                               wcs_base=wcs_base, origen_base=origen, segundos_por_foto=spf, exposicion_s=exposicion,
                               centrar=conf["centrar"])
    if not r["origen_angulo"]:
        r["origen_angulo"] = origen     # mosaico.py ya devuelve los suyos traducidos
    return r


def _dispositivos_captura():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini", encoding="utf-8")
    return cfg["Dispositivos"] if "Dispositivos" in cfg else {}


def _datos_rejilla(datos):
    conf = mosaico.leer_config()
    try:
        filas = int(datos.get("filas") or conf["filas"])
        columnas = int(datos.get("columnas") or conf["columnas"])
        solape = float(str(datos.get("solape_pct") or conf["solape_pct"]).replace(",", "."))
    except (TypeError, ValueError):
        raise ValueError(_("Filas, columnas y solape tienen que ser números"))
    if not (1 <= filas <= 6 and 1 <= columnas <= 6):
        raise ValueError(_("Filas y columnas: de 1 a 6"))
    return filas, columnas, min(60.0, max(5.0, solape))


@app.route('/mosaico')
def mosaico_ver():
    """Configuración, campo de la cámara, centro propuesto y estado del mosaico."""
    conf = mosaico.leer_config()
    try:
        centro = _centro_mosaico({})
    except ValueError as e:
        centro = {"error": str(e)}
    return jsonify({"config": conf, "campo": mosaico.campo_camara(), "centro": centro,
                    "estado": mosaico.trabajo_mosaico.estado(),
                    "tamano_deg": mosaico.tamano_mosaico(mosaico.campo_camara(), conf["filas"], conf["columnas"], conf["solape_pct"])})


@app.route('/mosaico/estado')
def mosaico_estado():
    return jsonify(mosaico.trabajo_mosaico.estado())


@app.route('/mosaico/previsualizar', methods=['POST'])
def mosaico_previsualizar():
    """Teselas previstas para un centro y una rejilla (sin mover nada): las pinta el planetario."""
    datos = request.get_json(silent=True) or {}
    try:
        centro = _centro_mosaico(datos)
        filas, columnas, solape = _datos_rejilla(datos)
        try:
            fotos = max(1, int(datos.get("fotos_por_tesela"))) if datos.get("fotos_por_tesela") else None
        except (TypeError, ValueError):
            fotos = None
        try:
            giro_manual = float(datos["giro_manual"]) if datos.get("giro_manual") is not None else None
        except (TypeError, ValueError):
            giro_manual = None
        r = _previsualizar_mosaico(centro, filas, columnas, solape, fotos, giro_manual)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        log.exception("Error previsualizando el mosaico")
        return jsonify({"ok": False, "error": str(e)}), 500
    r.update({"ok": True, "centro": centro, "filas": filas, "columnas": columnas, "solape_pct": solape})
    return jsonify(r)


@app.route('/mosaico/iniciar', methods=['POST'])
def mosaico_iniciar():
    """
    Arranca el mosaico. JSON: {nombre?, ra_h?, dec_deg?, tipo?, filas, columnas, solape_pct,
    fotos_por_tesela, usar_dark, centrar, guardar_galeria}. Los ajustes se guardan en [Mosaico].
    """
    datos = request.get_json(silent=True) or {}
    motivo = _sin_espacio_en_disco()
    if motivo:
        return jsonify({"ok": False, "error": motivo}), 409
    try:
        centro = _centro_mosaico(datos)
        filas, columnas, solape = _datos_rejilla(datos)
        cambios = {"filas": filas, "columnas": columnas, "solape_pct": f"{solape:g}"}
        if datos.get("fotos_por_tesela") is not None:
            cambios["fotos_por_tesela"] = max(1, int(datos["fotos_por_tesela"]))
        for clave in ("centrar", "guardar_galeria"):
            if clave in datos:
                cambios[clave] = bool(datos[clave])
        conf = mosaico.guardar_config(cambios)
        mosaico.trabajo_mosaico.iniciar(_deps_mosaico(), centro["nombre"], centro["ra_h"], centro["dec_deg"], filas, columnas, solape,
                                        conf["fotos_por_tesela"], usar_dark=bool(datos.get("usar_dark", True)),
                                        tipo=centro.get("tipo", ""), centrar=conf["centrar"])
    except (ValueError, RuntimeError) as e:
        return jsonify({"ok": False, "error": str(e)}), 409
    except Exception as e:
        log.exception("Error arrancando el mosaico")
        return jsonify({"ok": False, "error": str(e)}), 500
    log.info("Mosaico iniciado: %s %d×%d, solape %.0f %%, centro %s", centro["nombre"], filas, columnas, solape, centro["fuente"])
    return jsonify({"ok": True, "centro": centro, "estado": mosaico.trabajo_mosaico.estado()})


@app.route('/mosaico/pausar', methods=['POST'])
def mosaico_pausar():
    t = mosaico.trabajo_mosaico
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("No hay ningún mosaico en marcha")}), 409
    t.pausar()
    return jsonify({"ok": True, "estado": t.estado()})


@app.route('/mosaico/reanudar', methods=['POST'])
def mosaico_reanudar():
    t = mosaico.trabajo_mosaico
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("No hay ningún mosaico en marcha")}), 409
    motivo = _sin_espacio_en_disco() or _reanudar_con_pausa_darks()
    if motivo:
        return jsonify({"ok": False, "error": motivo}), 409
    t.reanudar()
    return jsonify({"ok": True, "estado": t.estado()})


@app.route('/mosaico/saltar', methods=['POST'])
def mosaico_saltar():
    t = mosaico.trabajo_mosaico
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("No hay ningún mosaico en marcha")}), 409
    t.saltar()
    return jsonify({"ok": True})


@app.route('/mosaico/detener', methods=['POST'])
def mosaico_detener():
    t = mosaico.trabajo_mosaico
    if not t.en_curso:
        return jsonify({"ok": False, "error": _("No hay ningún mosaico en marcha")}), 409
    t.detener()
    return jsonify({"ok": True})


@app.route('/mosaico/combinar', methods=['POST'])
def mosaico_combinar():
    """Vuelve a fundir las teselas que hay en disco (tras cambiar ajustes, o un mosaico a medias)."""
    t = mosaico.trabajo_mosaico
    if t.combinando:
        return jsonify({"ok": False, "error": _("Ya se está combinando")}), 409
    if not mosaico.teselas_en_disco():
        return jsonify({"ok": False, "error": _("No hay teselas apiladas")}), 404
    if t.en_curso:
        t._combinar_en_segundo_plano()
    else:
        threading.Thread(target=t.combinar_ahora, name="mosaico-recombinar", daemon=True).start()
    return jsonify({"ok": True})


@app.route('/mosaico/guardar', methods=['POST'])
def mosaico_guardar():
    r = guardar_mosaico_en_galeria()
    codigo = r.pop("codigo", 200)
    return jsonify(r), codigo


@app.route('/resultado-mosaico')
def mostrar_mosaico():
    if not os.path.exists(mosaico.RUTA_PREVIEW):
        return send_file("static/esperando.png", mimetype="image/png")
    response = send_file(mosaico.RUTA_PREVIEW, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.route('/descargar-fits-mosaico')
def descargar_fits_mosaico():
    if os.path.exists(mosaico.RUTA_FITS):
        return send_file(mosaico.RUTA_FITS, as_attachment=True)
    return _("❌ No hay mosaico."), 404


def guardar_mosaico_en_galeria():
    """
    Guarda el mosaico en la galería (<objeto>_<fecha>_mosaico.jpg y su FITS): el JPG se
    procesa a resolución completa en segundo plano, como guardar_apilado_en_galeria.
    """
    if GUARDADO["en_curso"]:
        return {"ok": False, "error": _("⏳ Ya hay un guardado en curso"), "codigo": 409}
    if not os.path.exists(mosaico.RUTA_FITS):
        return {"ok": False, "error": _("❌ No hay ningún mosaico que guardar."), "codigo": 404}
    e = mosaico.trabajo_mosaico.estado()
    nombre_objeto = e.get("nombre") or "Mosaico"
    rejilla = f"{e.get('filas') or 0}×{e.get('columnas') or 0}"
    nombre_objeto = re.sub(r'[^A-Za-z0-9\-]', '_', unidecode(nombre_objeto)).strip('_') or "Mosaico"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{nombre_objeto}_{timestamp}_mosaico"
    carpeta_destino = os.path.join("static", "fotos")
    os.makedirs(carpeta_destino, exist_ok=True)
    destino = os.path.join(carpeta_destino, base + ".jpg")
    destino_fits = os.path.join(carpeta_destino, base + ".fits")
    import shutil
    shutil.copy(mosaico.RUTA_FITS, destino_fits)
    GUARDADO.update({"en_curso": True, "ok": None, "archivo": base + ".jpg", "mensaje": _("⏳ Procesando el mosaico a resolución completa...")})

    def _procesar_y_guardar():
        import procesado
        try:
            with fits.open(destino_fits) as hdul:
                cubo = hdul[0].data.astype(np.float32)
                hdr = hdul[0].header
                n = int(hdr.get("NSTACK", 1) or 1)
                n_teselas = int(hdr.get("NTESELAS", 1) or 1)
                exp_total = float(hdr.get("EXPTOT", 0) or 0)
                zona = procesado.leer_zona(hdr)
                encuadre = procesado.encuadre_vista(header=hdr)
            balance = procesado.balance_estrellas(cubo, zona)
            cubo, __ = procesado.girar_campo(cubo, encuadre["fraccion"], encuadre["giro"], zona, espejo=encuadre["espejo"])
            rgb8 = procesado.procesar(cubo, n, procesado.leer_config(), escala=1.0, balance=balance)
            imagen_bgr = cv2.cvtColor(rgb8, cv2.COLOR_RGB2BGR)
            n_fotos = n * n_teselas
            meta = apilado.metadatos_firma(None, destino_fits, n_fotos, round(exp_total / n_fotos, 3) if n_fotos and exp_total else 0)
            meta["objeto"] = _("{objeto} · mosaico {rejilla}", objeto=e.get('nombre') or 'Mosaico', rejilla=rejilla)
            if meta["activa"]:
                imagen_bgr = firma.firmar(imagen_bgr, meta)
            cv2.imwrite(destino, imagen_bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])
            meta["firmada"] = bool(meta["activa"])
            meta["encuadre"] = {"zoom": int(round((1.0 - encuadre["fraccion"]) * 100)), "giro": encuadre["giro"], "espejo": encuadre["espejo"]}
            meta["mosaico"] = rejilla
            firma.guardar_meta(destino, meta)
            GUARDADO.update({"ok": True, "mensaje": _("✅ Mosaico guardado como {archivo} (y su FITS)", archivo=base + ".jpg")})
            mosaico.trabajo_mosaico.anotar_galeria(base + ".jpg")
            voz.decir(_("Mosaico guardado en la galería"))
            humor.decir("foto_guardada")
        except Exception as ex:
            log.exception("Error procesando el mosaico para la galería")
            try:
                shutil.copy(mosaico.RUTA_PREVIEW, destino)
            except Exception:
                pass
            GUARDADO.update({"ok": False, "mensaje": _("❌ Error al procesar; guardada la vista previa: {e}", e=ex)})
        finally:
            GUARDADO["en_curso"] = False

    threading.Thread(target=_procesar_y_guardar, name="guardar-mosaico", daemon=True).start()
    return {"ok": True, "mensaje": GUARDADO["mensaje"], "archivo": base + ".jpg", "en_curso": True, "codigo": 200}


# ───────────────────────── Guía «¿Qué quieres hacer hoy?» (guia.py) ─────────────────────────
# El botón principal del inicio: se elige una actividad y la guía lleva paso a paso hasta dejarla
# a un toque de «Empezar» (templates/_guia.html + static/js/guia.js, incluidos en base.html).
# Aquí solo se reúnen los datos del equipo; qué está bien y qué falta lo decide guia.py.
_cielo_guia_cache = {"hora": 0.0, "datos": None}


def _cielo_guia():
    """Día o noche, altura de la Luna y hora a la que anochece. Con caché: lo pide cada pantalla al abrirse."""
    if _cielo_guia_cache["datos"] and time.time() - _cielo_guia_cache["hora"] < 120:
        return _cielo_guia_cache["datos"]
    datos = {"de_dia": False, "altura_sol": None, "altura_luna": None, "noche_desde": None}
    try:
        lugar = EarthLocation(lat=LATITUD_OBSERVATORIO * u.deg, lon=LONGITUD_OBSERVATORIO * u.deg,
                              height=ALTITUD_OBSERVATORIO * u.m)
        ahora = Time.now()
        marco = AltAz(obstime=ahora, location=lugar)
        datos["altura_sol"] = round(float(get_body("sun", ahora, lugar).transform_to(marco).alt.deg), 1)
        datos["altura_luna"] = round(float(get_body("moon", ahora, lugar).transform_to(marco).alt.deg), 1)
        datos["de_dia"] = datos["altura_sol"] > ALTURA_SOL_DE_DIA
        if datos["de_dia"]:
            inicio, __ = esta_noche.ventana_nocturna(lugar, ahora)
            datos["noche_desde"] = esta_noche._hora_local(inicio).strftime("%H:%M")
    except Exception as e:
        log.warning("Guía: no se pudo calcular si es de día: %s", e)
    _cielo_guia_cache.update(hora=time.time(), datos=datos)
    return datos


def _captura_guia():
    """Exposición, ganancia, binning y número de fotos que usará el apilado (config.ini, en vivo)."""
    conf = _config_darks()
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    return {"exposicion": conf["exposicion"], "ganancia": conf["ganancia"], "binning": conf["binning"],
            "fotos": cfg["Dispositivos"].getint("numero_maximo_imagenes", fallback=0), "numero_darks": conf["numero_darks"]}


def _montura_moviendose():
    if not montura.esta_conectado():
        return False
    try:
        return bool(montura.ejecutar(lambda tel: bool(tel.Slewing), timeout=5))
    except ErrorHardware:
        return False


def _plan_guia(con_programa=False):
    """El plan de la noche para la guía: cuántos objetos tiene y, al final, cuántos caben esta noche."""
    plan = plan_sesion.leer()
    # Lo elegido en la guía entra como prioritario; el resto es lo que el plan ya traía de otras noches
    pendientes = [o for o in plan["objetos"] if o["estado"] != "hecho"]
    prioritarios = {o["id"] for o in pendientes if o.get("prioritario")}
    d = dict(plan_sesion.resumen(plan), en_curso=bool(plan_sesion.trabajo_plan.en_curso),
             prioritarios=len(prioritarios), otros=len(pendientes) - len(prioritarios))
    if con_programa:
        try:
            __, programa = plan_sesion.trabajo_plan.calcular(plan, deps=_deps_plan())
            pj = plan_sesion.programa_json(programa)
            dentro = {tr["id"] for tr in pj["tramos"]}
            d.update(programados=len(pj["tramos"]), elegidos_fuera=len(prioritarios - dentro), fin_previsto=pj["fin_previsto"])
        except Exception as e:
            log.exception("Guía: error calculando el plan de la noche")
            d["error"] = _("No se pudo calcular el plan de esta noche: {e}", e=e)
    return d


_mosaico_previsto_cache = {"clave": None, "hora": 0.0, "datos": None}


def _mosaico_previsto_guia(ses):
    """Lo que cubre y lo que tarda la rejilla elegida en la guía (misma previsión que la pestaña Mosaico)."""
    obj, rejilla = ses.get("objeto"), ses.get("rejilla")
    if not obj or not rejilla:
        return {}
    centro = {"nombre": obj["nombre"], "ra_h": obj["ra_h"], "dec_deg": obj["dec_deg"], "tipo": obj.get("tipo") or ""}
    # La previsión tarda segundos con muchas teselas (el giro de la cámara a la hora de cada una): se guarda un
    # par de minutos para la misma rejilla, que la web vuelve a preguntar cada vez que refresca el equipo
    clave = (obj["ra_h"], obj["dec_deg"], rejilla["filas"], rejilla["columnas"], rejilla["solape_pct"], rejilla["fotos_por_tesela"])
    if _mosaico_previsto_cache["clave"] == clave and time.time() - _mosaico_previsto_cache["hora"] < 120:
        return _mosaico_previsto_cache["datos"]
    try:
        r = _previsualizar_mosaico(centro, rejilla["filas"], rejilla["columnas"], rejilla["solape_pct"], rejilla["fotos_por_tesela"])
    except Exception as e:
        log.warning("Guía: no se pudo prever el mosaico: %s", e)
        return {"error": str(e)}
    datos = {k: r.get(k) for k in ("tamano_deg", "duracion_min", "fin_hora", "solape_min_pct", "giro_total_deg")}
    _mosaico_previsto_cache.update(clave=clave, hora=time.time(), datos=datos)
    return datos


def _datos_guia():
    """Lo que guia.py necesita saber del equipo. Solo se lee lo que pide el paso en curso."""
    ses = guia.sesion()
    if ses and ses.get("mosaico") and not ses.get("rejilla"):
        # Primera vez que se elige el mosaico: la rejilla más pequeña que cubre el objeto, con los ajustes de [Mosaico]
        conf = mosaico.leer_config()
        filas, columnas = guia.rejilla_recomendada((ses.get("objeto") or {}).get("tamano_arcmin"), mosaico.campo_camara(), conf["solape_pct"])
        ses = guia.fijar_rejilla(filas, columnas, conf["solape_pct"], conf["fotos_por_tesela"])
    paso = ses["paso"] if ses else ""
    datos = dict(_cielo_guia())
    datos.update({
        "montura": montura.esta_conectado(), "camara": camara.esta_conectado(), "conectando": _conexion_auto["en_curso"],
        "modo_montura": _montura_info["modo"] if montura.esta_conectado() else None,
        "disco": espacio_disco.vigilante.estado(),
        "lat": LATITUD_OBSERVATORIO, "lon": LONGITUD_OBSERVATORIO, "altura_minima": float(ALTURA_MINIMA),
        "alineacion": alineacion.trabajo_alineacion.estado(),
        "puesta_estacion": puesta_estacion.trabajo_puesta_estacion.estado(),
        "bucle_activo": bool(bucle.activo), "trabajo": _trabajos_en_curso(),
        "filtro_solar": {"confirmado": filtro_solar_confirmado(),
                         "hora": datetime.fromtimestamp(_filtro_solar["hora"]).strftime("%H:%M") if filtro_solar_confirmado() else None},
    })
    if not ses:
        return datos
    datos["captura"] = _captura_guia()
    if paso == "apuntar_disco":
        import orientacion_camara
        datos["moviendose"] = _montura_moviendose()
        datos["foto_dia"] = foto_dia.trabajo_foto_dia.estado()
        datos["orientacion_camara"] = orientacion_camara.ultima() is not None
    if paso in ("modo", "listo_camara"):
        datos["video_disponible"] = camara_sdk.es_sdk(_dispositivos()["driver_camara"])
    if paso in ("objeto", "captura", "mosaico", "listo_mosaico"):
        datos["campo"] = mosaico.campo_camara()
    if paso == "objeto" and ses.get("varios"):
        datos["plan"] = _plan_guia()
    if paso == "listo_plan":
        datos["plan"] = _plan_guia(con_programa=True)
    if paso in ("mosaico", "listo_mosaico"):
        datos["mosaico_previsto"] = _mosaico_previsto_guia(ses)
        datos["mosaico_en_curso"] = bool(mosaico.trabajo_mosaico.en_curso)
    if paso in ("objeto", "apuntar", "listo"):
        datos["ultimo_goto"] = ({"objeto": ULTIMO_GOTO.get("objeto", ""), "ra_h": ULTIMO_GOTO.get("ra"),
                                 "dec_deg": ULTIMO_GOTO.get("dec"), "hora": ULTIMO_GOTO.get("hora")} if ULTIMO_GOTO else None)
    if paso in ("apuntar", "listo"):
        datos["centrado"] = centrado.trabajo_centrado.estado()
        datos["centrado_objetivo"] = centrado.trabajo_centrado.objetivo
        datos["moviendose"] = _montura_moviendose() if paso == "apuntar" else False
    if paso in ("calibracion", "listo", "flats", "listo_calibracion", "listo_mosaico", "listo_plan"):
        cap = datos["captura"]
        lectura = _temperatura_camara() if paso == "calibracion" else darks.ultima_temperatura()
        datos["temperatura_sensor"] = lectura["valor"] if lectura else None
        datos["dark"] = darks.info_dark(cap["exposicion"], cap["ganancia"], cap["binning"], datos["temperatura_sensor"])
        datos["flat"] = flats.info_flat(cap["binning"])
        datos["trabajo_darks"] = darks.trabajo_darks.estado()
        datos["trabajo_flats"] = flats.trabajo_flats.estado()
    if paso == "apuntar_enfoque":
        datos["moviendose"] = _montura_moviendose()
        datos["centrado"] = centrado.trabajo_centrado.estado()
    return datos


def _estado_guia():
    datos = _datos_guia()
    salida = guia.estado(datos)
    ses = salida["sesion"]
    if ses:
        # Lo que pinta cada paso además de sus semáforos
        ses["captura"] = datos.get("captura")
        if ses["paso"] == "objeto":
            ses["ultimo_goto"] = datos.get("ultimo_goto")
        elif ses["paso"] == "captura":
            ses["recomendacion"] = guia.recomendacion_captura(guia.sesion(), datos)
        elif ses["paso"] == "calibracion":
            ses["trabajo_darks"] = datos.get("trabajo_darks")
            ses["hay_dark"] = bool((datos.get("dark") or {}).get("existe"))
            ses["hay_flat"] = bool((datos.get("flat") or {}).get("existe"))
            ses["opcion_dark"] = _leer_preferencias().get("opcion_dark", "ultimo")
            ses["biblioteca"] = guia.texto_biblioteca(darks.listar_darks(), datos["captura"], datos.get("temperatura_sensor"))
        elif ses["paso"] == "enfoque" and ses["actividad"] == "cielo_profundo":
            ses["estrella"] = guia.estrella_para_enfocar(LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO)
        elif ses["paso"] == "apuntar_disco":
            ses["orientacion_camara"] = bool(datos.get("orientacion_camara"))
        elif ses["paso"] == "apuntar_enfoque":
            # Con qué se puede enfocar ahora: de noche una estrella brillante; de día, el Sol; la Luna si está arriba
            de_dia = bool(datos.get("de_dia"))
            ses["estrella"] = None if de_dia else guia.estrella_para_enfocar(LATITUD_OBSERVATORIO, LONGITUD_OBSERVATORIO)
            ses["sol_visible"] = de_dia and (datos.get("altura_sol") or -90) > guia.ALTURA_MINIMA_DISCO
            ses["luna_visible"] = (datos.get("altura_luna") or -90) > guia.ALTURA_MINIMA_DISCO
        elif ses["paso"] in ("modo", "listo_camara"):
            ses["video_disponible"] = bool(datos.get("video_disponible"))
        elif ses["paso"] in ("mosaico", "listo_mosaico"):
            ses["campo"] = {k: (datos.get("campo") or {}).get(k) for k in ("ancho_deg", "alto_deg")}
            ses["previsto"] = datos.get("mosaico_previsto") or {}
    return salida


def _error_guia(e, codigo=400):
    return jsonify({"ok": False, "error": str(e)}), codigo


@app.route('/guia/estado')
def guia_estado():
    return jsonify(_estado_guia())


@app.route('/guia/empezar', methods=['POST'])
def guia_empezar():
    """
    {"actividad": clave}. Una actividad guiada abre su sesión; un acceso directo deja preparada su
    pantalla (preferencias de Cámara) y devuelve a dónde ir: {"ok", "destino", "al_llegar"}.
    """
    datos = request.get_json(silent=True) or {}
    try:
        act = guia.actividad(str(datos.get("actividad", "")))
        guia.empezar(act["clave"])
    except ValueError as e:
        return _error_guia(e)
    preferencias = dict(act.get("preferencias") or {})
    if act["clave"] == "enfocar" and not _cielo_guia()["de_dia"]:
        preferencias["modo_dia"] = "off"      # de noche se enfoca con una estrella, no en modo día
    if act.get("guiada"):
        # Las rutas de día dejan ya la pantalla Cámara en modo día con su objetivo (Sol, Luna o paisaje)
        for clave, valor in preferencias.items():
            seccion, clave_ini, __ = PREFERENCIAS[clave]
            _guardar_en_config(seccion, {clave_ini: valor})
        return jsonify(dict(_estado_guia(), ok=True))
    for clave, valor in preferencias.items():
        seccion, clave_ini, __ = PREFERENCIAS[clave]
        _guardar_en_config(seccion, {clave_ini: valor})
    return jsonify({"ok": True, "destino": act["destino"], "al_llegar": act.get("al_llegar", "")})


@app.route('/guia/paso', methods=['POST'])
def guia_paso():
    """{"accion": "siguiente" | "atras" | "saltar" | "ir", "paso": clave (solo con "ir")}."""
    datos = request.get_json(silent=True) or {}
    accion = str(datos.get("accion", "siguiente"))
    try:
        if accion == "ir":
            guia.ir_a(str(datos.get("paso", "")))
        else:
            guia.avanzar(-1 if accion == "atras" else 1, saltar=(accion == "saltar"))
    except ValueError as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/objeto', methods=['POST'])
def guia_objeto():
    """
    El objeto de la sesión: {"nombre", "ra_h", "dec_deg", "tipo", "tamano_arcmin"}; solo {"nombre"} lo busca
    como el plan de la noche; {"desde_goto": true} toma el último GoTo (elegido en el planetario o en GoTo).
    {"mosaico": true|false} decide si se hará en mosaico.
    """
    datos = request.get_json(silent=True) or {}
    try:
        if "mosaico" in datos and len(datos) == 1:
            guia.fijar_mosaico(bool(datos["mosaico"]))
        elif datos.get("desde_goto"):
            if not ULTIMO_GOTO:
                return _error_guia(_("Todavía no has ido a ningún objeto"))
            nombre = str(ULTIMO_GOTO.get("objeto") or _("Objeto"))
            ficha = catalogo_offline.buscar(nombre) or {}
            guia.fijar_objeto(nombre, ULTIMO_GOTO["ra"], ULTIMO_GOTO["dec"], ficha.get("type") or "")
        elif datos.get("ra_h") is not None and datos.get("dec_deg") is not None:
            guia.fijar_objeto(datos.get("nombre"), datos["ra_h"], datos["dec_deg"], datos.get("tipo") or "", datos.get("tamano_arcmin"))
        else:
            ficha = _resolver_nombre_plan(datos.get("nombre"))
            if not ficha:
                return _error_guia(_("No encuentro «{nombre}»", nombre=datos.get("nombre") or ""), 404)
            guia.fijar_objeto(ficha["nombre"], ficha["ra_h"], ficha["dec_deg"], ficha.get("tipo") or "")
    except (ValueError, TypeError) as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/captura', methods=['POST'])
def guia_captura():
    """{"exposicion": s, "ganancia": n | "" (la del driver), "fotos": n}: los guarda en [Dispositivos] de config.ini."""
    datos = request.get_json(silent=True) or {}
    if bucle.activo and not bucle.pausado:
        return _error_guia(_("El apilado está capturando; páusalo o detenlo antes de cambiar la exposición"), 409)
    try:
        exposicion = float(str(datos.get("exposicion", "")).replace(",", "."))
        fotos = int(datos.get("fotos"))
        ganancia = str(datos.get("ganancia", "") if datos.get("ganancia") is not None else "").strip()
        if ganancia:
            ganancia = str(int(ganancia))
    except (ValueError, TypeError):
        return _error_guia(_("Revisa los números: exposición en segundos, ganancia y fotos en números enteros"))
    if not 0.001 <= exposicion <= 3600:
        return _error_guia(_("La exposición tiene que estar entre 0,001 y 3600 segundos."))
    if not 1 <= fotos <= 100000:
        return _error_guia(_("El número de fotos tiene que ser al menos 1."))
    _guardar_en_config("Dispositivos", {"exposicion_captura": f"{exposicion:g}", "ganancia_camara": ganancia,
                                        "numero_maximo_imagenes": fotos})
    return jsonify(dict(_estado_guia(), ok=True))


# La galería en la guía: las últimas fotos, en pequeño (por la wifi de campo una foto de la galería pesa
# cerca de 1 MB), y a dónde lleva cada una: a su editor si se puede volver a revelar, o a la galería.
CARPETA_MINIATURAS_GUIA = os.path.join("datos", "miniaturas_guia")


def _fotos_guia(cuantas=4):
    carpeta = os.path.join("static", "fotos")
    try:
        nombres = [f for f in os.listdir(carpeta) if f.lower().endswith(".jpg")]
    except OSError:
        return [], 0
    nombres.sort(key=lambda f: os.path.getmtime(os.path.join(carpeta, f)), reverse=True)
    from urllib.parse import quote
    fotos = []
    for nombre in nombres[:cuantas]:
        objeto, fecha, hora = _partes_galeria(nombre)
        try:
            cuando = datetime.strptime(fecha + hora, "%Y%m%d%H%M%S").strftime(idioma.formato_fecha(hora=False)) if fecha else ""
        except ValueError:
            cuando = ""
        if os.path.isfile(os.path.join(carpeta, os.path.splitext(nombre)[0] + ".fits")):
            editar = "/galeria/editar/" + quote(nombre)
        elif editor_dia.es_foto_dia(nombre):
            editar = "/galeria/editar-dia/" + quote(nombre)
        else:
            editar = None
        fotos.append({"nombre": nombre, "objeto": objeto.replace("_", " "), "fecha": cuando, "editar": editar,
                      "miniatura": "/guia/miniatura/" + quote(nombre)})
    return fotos, len(nombres)


@app.route('/guia/fotos')
def guia_fotos():
    """Las últimas fotos de la galería para la guía: {"fotos": [{nombre, objeto, fecha, editar, miniatura}], "total"}."""
    fotos, total = _fotos_guia()
    return jsonify({"fotos": fotos, "total": total})


@app.route('/guia/miniatura/<nombre>')
def guia_miniatura(nombre):
    """Una foto de la galería reducida a 480 px (se hace la primera vez y se guarda en datos/miniaturas_guia)."""
    if 'usuario' not in session:
        return redirect(url_for('login'))
    if os.path.basename(nombre) != nombre or not nombre.lower().endswith(".jpg"):
        return _("Nombre de foto no válido"), 400
    origen = os.path.join("static", "fotos", nombre)
    if not os.path.isfile(origen):
        return _("No existe esa foto"), 404
    destino = os.path.join(CARPETA_MINIATURAS_GUIA, nombre)
    try:
        if not os.path.isfile(destino) or os.path.getmtime(destino) < os.path.getmtime(origen):
            from PIL import Image
            os.makedirs(CARPETA_MINIATURAS_GUIA, exist_ok=True)
            with Image.open(origen) as imagen:
                imagen.thumbnail((480, 480))
                imagen.convert("RGB").save(destino, "JPEG", quality=78)
    except Exception as e:
        log.warning("Guía: no se pudo hacer la miniatura de %s: %s", nombre, e)
        return send_file(ruta_absoluta(origen), mimetype="image/jpeg")
    return send_file(ruta_absoluta(destino), mimetype="image/jpeg", max_age=3600)


@app.route('/guia/varios', methods=['POST'])
def guia_varios():
    """{"activado": true|false}: varios objetos en la noche. La lista es la del plan de la noche (rutas /plan/*)."""
    datos = request.get_json(silent=True) or {}
    try:
        guia.fijar_varios(bool(datos.get("activado")))
    except ValueError as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/rejilla', methods=['POST'])
def guia_rejilla():
    """{"filas", "columnas", "solape_pct", "fotos_por_tesela"}: la rejilla del mosaico que arrancará la guía."""
    datos = request.get_json(silent=True) or {}
    try:
        filas, columnas, solape = _datos_rejilla(datos)
        fotos = int(datos.get("fotos_por_tesela") or mosaico.leer_config()["fotos_por_tesela"])
        if not 1 <= fotos <= 10000:
            raise ValueError(_("El número de fotos tiene que ser al menos 1."))
        guia.fijar_rejilla(filas, columnas, solape, fotos)
    except (ValueError, TypeError) as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/modo', methods=['POST'])
def guia_modo():
    """{"modo": "foto" | "video" | "timelapse"}: qué se va a hacer al final de una ruta de día."""
    datos = request.get_json(silent=True) or {}
    try:
        guia.fijar_modo(str(datos.get("modo", "")))
    except ValueError as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/hecho', methods=['POST'])
def guia_hecho():
    """{"paso": "apuntar_disco" | "encuadre", "nota": texto}: ese paso de la sesión ya está (centrar el disco, encuadrar)."""
    datos = request.get_json(silent=True) or {}
    try:
        guia.paso_hecho(str(datos.get("paso", "")), datos.get("nota") or "")
    except ValueError as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/marcar', methods=['POST'])
def guia_marcar():
    """{"clave": "alineacion" | "puesta_estacion" | "enfoque", "hecho": true|false}: «ya está hecho» esta noche."""
    datos = request.get_json(silent=True) or {}
    try:
        guia.marcar(str(datos.get("clave", "")), bool(datos.get("hecho", True)))
    except ValueError as e:
        return _error_guia(e)
    return jsonify(dict(_estado_guia(), ok=True))


@app.route('/guia/terminar', methods=['POST'])
def guia_terminar():
    guia.terminar()
    return jsonify(dict(_estado_guia(), ok=True))


@app.route("/red/estado")
def red_estado():
    """Direcciones de este PC para conectar desde el móvil (y estado del anuncio por voz)."""
    direcciones = anuncio_ip.direcciones_ip()
    ip_punto_acceso = punto_acceso.IP if punto_acceso.activado(config) else None
    # Un QR por red, como en la consola: el móvil solo llega a la de su Wi-Fi
    qr = consola_conexion.urls_para_qr(consola_conexion.urls_de_red(direcciones, PUERTO_WEB, None, ip_punto_acceso))
    return jsonify({
        "direcciones": [{"ip": ip, "adaptador": ad, "url": f"http://{ip}:{PUERTO_WEB}"} for ip, ad in direcciones],
        "qr": [{"url": u, "red": consola_conexion.nombre_corto_red(d or "")} for u, d in qr],
        "nombre": anuncio_ip.nombre_equipo(),
        "url_nombre": f"http://{anuncio_ip.nombre_equipo()}.local:{PUERTO_WEB}",
        "puerto": PUERTO_WEB,
        "anuncios": anunciador.anuncios,
        "conectado": anunciador.esta_conectado(),
        "anunciar_ip": _config_anuncio_ip()["anunciar_ip"],
        "avisos_cortafuegos": consola_conexion.avisos_cortafuegos(PUERTO_WEB),
        "punto_acceso": ip_punto_acceso,
    })


@app.route("/red/qr.svg")
def red_qr():
    """QR de una de las direcciones de /red/estado (?url=...), para enseñárselo a otro móvil."""
    url = request.args.get("url", "")
    validas = {f"http://{ip}:{PUERTO_WEB}" for ip, __ in anuncio_ip.direcciones_ip()}
    validas.add(f"http://{anuncio_ip.nombre_equipo()}.local:{PUERTO_WEB}")
    if punto_acceso.activado(config):
        validas.add(f"http://{punto_acceso.IP}:{PUERTO_WEB}")
    if url not in validas:
        return jsonify({"error": _("Dirección desconocida")}), 404
    svg = consola_conexion.qr_svg(url)
    if svg is None:
        return jsonify({"error": _("Falta la librería segno para dibujar el QR")}), 404
    return Response(svg, mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})


@app.route("/voz/anunciar-ip", methods=["POST"])
def voz_anunciar_ip():
    """Dicta ahora mismo la IP y el puerto por el altavoz (aunque los avisos estén apagados)."""
    activada = voz.locutor.config["activada"]
    voz.locutor.config["activada"] = True
    try:
        texto = anunciador.anunciar_ahora()
    finally:
        voz.locutor.config["activada"] = activada
    return jsonify({"ok": True, "texto": texto})


@app.route("/voz/estado")
def voz_estado():
    return jsonify(voz.locutor.estado())


@app.route("/voz/toggle", methods=["POST"])
def voz_toggle():
    datos = request.get_json(silent=True) or {}
    if "activada" in datos:
        activada = bool(datos["activada"])
    else:
        activada = not voz.locutor.config["activada"]
    voz.locutor.activar(activada)
    if activada:
        voz.decir(_("Avisos por voz activados"))
    return jsonify(voz.locutor.estado())


@app.route("/voz/config", methods=["POST"])
def voz_config():
    datos = request.get_json(silent=True) or {}
    try:
        voz.locutor.configurar(**datos)
    except (TypeError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(voz.locutor.estado())


@app.route("/voz/probar", methods=["POST"])
def voz_probar():
    datos = request.get_json(silent=True) or {}
    texto = datos.get("texto") or _("ScopePower listo. Telescopio y cámara conectados.")
    # La prueba suena aunque los avisos estén desactivados
    activada = voz.locutor.config["activada"]
    voz.locutor.config["activada"] = True
    try:
        encolado = voz.decir(texto)
    finally:
        voz.locutor.config["activada"] = activada
    return jsonify({"ok": encolado, **voz.locutor.estado()})


@app.errorhandler(Exception)
def error_no_capturado(e):
    """Registra el error con su traza y muestra un mensaje en vez de la página 500 en blanco."""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    log.exception("Error no capturado atendiendo %s %s", request.method, request.path)
    return render_template_string(
        "{% extends 'base.html' %}{% block title %}{{ titulo_corto }}{% endblock %}{% block content %}"
        "<div class='pagina-cabecera'><div><h1 class='pagina-titulo'>{{ titulo }}</h1></div></div>"
        "<div class='card card-centrada'><div class='aviso aviso-err'>{{ error }}</div>"
        "<p class='texto-3' style='margin:0'>{{ detalle }}</p></div>{% endblock %}",
        error=str(e), titulo_corto=_("Error"), titulo=_("Error inesperado"),
        detalle=_("Los detalles están en logs/scopepower.log")), 500


@app.route("/ascom-selector")
def ascom_selector():
    # Abre el selector de ASCOM EN LA PANTALLA DEL PC (con su botón Properties para el puerto
    # COM, la IP...) y espera a que se cierre. ?actual= deja marcado ese driver.
    tipo = request.args.get("tipo", "Telescope")
    # Muchos drivers no dejan cambiar su configuración mientras están conectados
    trabajador = montura if tipo == "Telescope" else camara
    if trabajador.esta_conectado():
        trabajador.desconectar()
    driver = perfil_ascom.elegir_driver(tipo, request.args.get("actual", ""))
    return jsonify({"driver": driver})


# ─── Instancia única ─────────────────────────────────────────────────────────
# En Windows, dos servidores Werkzeug pueden escuchar A LA VEZ en el mismo puerto
# (SO_REUSEADDR): la segunda copia de ScopePower no falla al arrancar, las dos
# lanzan sus hilos (apilado, disco, plan de la noche pisando config.ini) y el
# navegador habla con una u otra sin criterio. Por eso, antes de arrancar nada,
# se reserva el puerto con un socket SIN SO_REUSEADDR (con él ligado, ningún
# otro proceso puede ligarse). Se suelta justo antes de app.run.
CODIGO_SALIDA_YA_EN_MARCHA = 4


def _reservar_puerto_web(puerto):
    """Socket ligado al puerto (cerrarlo justo antes de app.run) o None si está ocupado."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", puerto))
        return s
    except OSError:
        s.close()
        return None


def _quien_ocupa_el_puerto(puerto):
    """'scopepower' si responde una web de Flask/Werkzeug, 'otro' si responde otra cosa,
    'nadie' si no contesta (puerto en un estado raro: se deja que Flask lo intente)."""
    import http.client
    try:
        con = http.client.HTTPConnection("127.0.0.1", puerto, timeout=3)
        con.request("GET", "/login")
        servidor = con.getresponse().getheader("Server", "") or ""
        con.close()
    except OSError:
        return "nadie"
    except Exception:
        return "otro"
    return "scopepower" if "Werkzeug" in servidor else "otro"


def _comprobar_instancia_unica(puerto):
    """Devuelve el socket de reserva, o sale del proceso si ScopePower ya está en marcha."""
    reserva = _reservar_puerto_web(puerto)
    if reserva is not None:
        return reserva
    quien = _quien_ocupa_el_puerto(puerto)
    if quien == "nadie":
        log.warning("El puerto %d aparece ocupado pero nadie responde: se sigue arrancando", puerto)
        return None
    if quien == "scopepower":
        log.warning("ScopePower ya está en marcha en este equipo (puerto %d): esta segunda copia se cierra", puerto)
        print(f"\nAVISO: ScopePower ya está en marcha en este equipo: http://127.0.0.1:{puerto}\n"
              "    Esta segunda copia se cierra; usa la que ya estaba abierta.\n", flush=True)
        voz.decir(_("ScopePower ya estaba en marcha. Esta segunda copia se cierra."))
        try:
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{puerto}/")
        except Exception:
            pass
        voz.esperar(timeout=8)
        sys.exit(CODIGO_SALIDA_YA_EN_MARCHA)
    log.error("El puerto %d lo está usando otro programa: ScopePower no puede arrancar", puerto)
    print(f"\nERROR: El puerto {puerto} lo está usando otro programa. Ciérralo y vuelve a arrancar ScopePower.\n", flush=True)
    voz.decir(_("El puerto {puerto} está ocupado por otro programa. ScopePower no puede arrancar.", puerto=puerto))
    voz.esperar(timeout=8)
    sys.exit(1)


if __name__ == '__main__':
    # Antes de arrancar hilos ni tocar config.ini: ¿ya hay un ScopePower en este equipo?
    _reserva_puerto = _comprobar_instancia_unica(PUERTO_WEB)
    log.info("ScopePower %s arrancando en el puerto %s", version.VERSION, PUERTO_WEB)
    os.makedirs(ruta_absoluta("capturas"), exist_ok=True)
    os.makedirs(ruta_absoluta("static"), exist_ok=True)
    # Objetos anotados: lo que dejó puesto el usuario la última vez ([Apilado] objetos_anotados)
    apilado.OBJETOS_ANOTADOS = config["Apilado"].get("objetos_anotados", "false").strip().lower() == "true" \
        if "Apilado" in config else False
    iniciar_hilo_apilado(ruta_absoluta("capturas"), alinear=True)
    # Espacio en disco: aviso por voz si baja del umbral de Configuración y pausa con menos de 1 GB
    espacio_disco.vigilante.iniciar(voz, al_quedar_sin_espacio=_pausar_por_disco_lleno)
    # Galería pública: si está configurada, comprueba el hosting y sigue con la cola pendiente (publicar.py)
    try:
        publicar.iniciar()
    except Exception:
        log.exception("No se pudo iniciar la galería pública")
    # Acabar la noche solo: foto guardada y montura detenida (fin_noche.py)
    vigilante_fin_noche.iniciar()
    # Punto de acceso de Windows para la tablet (siempre 192.168.137.1): [Red] punto_acceso
    punto_acceso.iniciar(config)
    # Si la app se cerró con el plan de la noche a medias, devolver a config.ini sus valores
    plan_sesion.restaurar_pendiente(_guardar_en_config)
    # Stellarium tarda en arrancar: lanzarlo ya, en un hilo, para que esté listo
    # cuando el usuario entre (config: [General] lanzar_stellarium_al_arrancar)
    # Elementos orbitales de cometas y asteroides (MPC): renovar si hay red, en un hilo
    cuerpos_menores.actualizar_en_segundo_plano()
    # Tabla IERS (rotación de la Tierra) para astropy: renovar si hay red, en un hilo
    datos_iers.actualizar_en_segundo_plano()
    # ¿Hay versión nueva en GitHub? Para el aviso del Inicio ([General] comprobar_actualizaciones)
    if config["General"].getboolean("comprobar_actualizaciones", fallback=True):
        actualizar.vigilar_en_segundo_plano()
    catalogo_offline.precargar()
    if usar_stellarium():
        threading.Thread(target=lanzar_stellarium_si_no_esta_activo, name="stellarium-arranque", daemon=True).start()
    if _config_anuncio_ip()["anunciar_ip"]:
        # Dicta IP y puerto cada 30 s hasta la primera conexión desde el móvil
        anunciador.iniciar()
    else:
        voz.decir(_("ScopePower iniciado. Servidor listo."))
    humor.decir("arranque")
    # threaded=True: cada petición en su hilo. El acceso a la montura y a la
    # cámara está serializado en hardware.py, así que la web sigue respondiendo
    # (estado, parar montura, cancelar) mientras hay una exposición en curso.
    # PC recién instalado (sin contraseña o con el asistente pendiente): se abre el navegador del
    # propio PC en la bienvenida / el asistente de configuración. Con la configuración hecha no se
    # abre nada (el mini PC de campo arranca solo y se maneja desde el móvil).
    abre_asistente = not config_inicial.hay_usuarios() or config_inicial.asistente_pendiente()
    # Consola: recuadro con las direcciones y su QR, título de la ventana, aviso del cortafuegos y
    # cuenta atrás para abrir el navegador de este PC (no si ya se abre solo el asistente)
    consola_conexion.iniciar(
        PUERTO_WEB, version.VERSION, anunciador, anuncio_ip.direcciones_ip, anuncio_ip.nombre_equipo(),
        os.path.dirname(os.path.abspath(__file__)),
        ip_punto_acceso=punto_acceso.IP if punto_acceso.activado(config) else None,
        preguntar=consola_conexion.leer_opciones()["preguntar_navegador"] and not abre_asistente)
    if abre_asistente:
        def _abrir_navegador():
            import webbrowser
            url = f"http://127.0.0.1:{PUERTO_WEB}/"
            log.info("Configuración inicial sin hacer: se abre %s en el navegador del PC", url)
            try:
                webbrowser.open(url)
            except Exception as e:
                log.warning("No se pudo abrir el navegador: %s", e)
        threading.Timer(2.0, _abrir_navegador).start()
    if _reserva_puerto is not None:
        _reserva_puerto.close()      # soltar la reserva justo antes de que Flask abra el puerto
    app.run(host='0.0.0.0', port=PUERTO_WEB, threaded=True)

