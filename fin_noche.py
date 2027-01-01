# fin_noche.py
#
# Acabar la noche solo: dejar el apilado haciendo fotos, irse a dormir y encontrar por la mañana la
# foto guardada en la galería y la montura detenida.
#
# Antes, sin un plan de la noche, el apilado seguía al objeto hasta el horizonte y nadie paraba la
# montura; y con plan o mosaico, al terminar (o si se quedaba en pausa por un fallo: volteo de
# meridiano, cámara, disco lleno) la montura seguía en marcha. Una voz no despierta a nadie, y una
# ecuatorial alemana que sigue horas tras el meridiano puede llevar el tubo contra el trípode.
#
# Un hilo mira cada pocos segundos lo que hay en marcha (apilado, plan o mosaico) y acaba cuando:
#   - el objeto baja de [FinNoche] altura_minima. Si empezó ya por debajo y aún no la ha pasado, vale
#     la de [General]: quien apila un objeto bajo lo hace a propósito;
#   - amanece;
#   - el plan o el mosaico terminan (o se paran por un error);
#   - algo ha fallado (apilado en pausa por una avería, o parado por errores de la cámara) y nadie lo
#     atiende en `minutos_sin_atender`. Un plan no acaba por eso: pasa al objeto siguiente;
#   - la montura alemana lleva media hora pasado el volteo sin voltear, también en pausa.
# Con un plan sin pausar, la altura y el amanecer los lleva el propio plan; mientras espera a que suba
# el objeto siguiente, aquí solo se detiene la montura si el anterior ha bajado demasiado.
#
# Acabar es: parar las fotos, detener la montura, guardar en la galería y, si se ha elegido, llevar la
# montura a su posición de inicio. Después se comprueba que sigue detenida y queda un resumen en
# datos/fin_noche.json que enseñan Inicio y Apilado. Si lo para el usuario, no se hace nada: está
# delante.
#
# Lo que toca el equipo llega en `deps` (ScopePower._deps_fin_noche), para poder probarlo sin él
# (herramientas/probar_fin_noche.py).

import configparser
import json
import logging
import os
import threading
import time
from datetime import datetime

from idioma import _

log = logging.getLogger("scopepower.fin_noche")

RUTA = os.path.join("datos", "fin_noche.json")
INTERVALO_S = 5.0
INTERVALO_MONTURA_S = 30.0
LECTURAS_SEGUIDAS = 2             # una lectura suelta del driver no acaba la noche
MINUTOS_TRAS_VOLTEO = 30.0        # pasado el momento del volteo sin que la montura haya volteado
OTRO_OBJETO_DEG = 2.0
INTENTOS_PARAR = 10
ESPERA_INTENTO_S = 60.0
MARGEN_SOL_DEG = 10.0


def leer_config(ruta="config.ini"):
    cfg = configparser.ConfigParser(strict=False)
    cfg.read(ruta, encoding="utf-8")
    s = cfg["FinNoche"] if "FinNoche" in cfg else {}

    def numero(clave, defecto, minimo, maximo):
        try:
            return max(minimo, min(maximo, float(s.get(clave, defecto))))
        except ValueError:
            return defecto
    return {"activado": str(s.get("activado", "true")).strip().lower() != "false",
            "altura_minima": numero("altura_minima", 25.0, 0.0, 80.0),
            "montura": "home" if str(s.get("montura", "detener")).strip().lower() == "home" else "detener",
            "minutos_sin_atender": numero("minutos_sin_atender", 10.0, 1.0, 120.0)}


def separacion_deg(a, b):
    """Grados entre dos (ra_h, dec_deg)."""
    from astropy.coordinates import angular_separation
    import math
    return math.degrees(angular_separation(math.radians(a[0] * 15), math.radians(a[1]),
                                           math.radians(b[0] * 15), math.radians(b[1])))


def paso_del_sol(alt, az, lat, lon, desde=None, margen=MARGEN_SOL_DEG):
    """
    Con el tubo quieto en (alt, az), ¿le pasa el Sol por delante en las próximas 24 h? Devuelve
    {"t": unix de cuando se acerca a menos de `margen`, "grados": lo más cerca que llega} o None.
    """
    import numpy as np
    import astropy.units as u
    from astropy.coordinates import AltAz, EarthLocation, SkyCoord, get_sun
    from astropy.time import Time
    desde = time.time() if desde is None else desde
    t = desde + np.arange(0, 24 * 3600, 120.0)
    tiempos = Time(t, format="unix")
    marco = AltAz(obstime=tiempos, location=EarthLocation(lat=lat * u.deg, lon=lon * u.deg))
    sol = get_sun(tiempos).transform_to(marco)
    tubo = SkyCoord(az=np.full(t.size, az % 360.0) * u.deg, alt=np.full(t.size, alt) * u.deg, frame=marco)
    sep = np.where(sol.alt.deg > -1.0, sol.separation(tubo).deg, 999.0)
    if sep.min() >= margen:
        return None
    return {"t": float(t[int(np.argmax(sep < margen))]), "grados": float(sep.min())}


class _Sesion:
    """Lo que se va viendo desde que arranca el apilado, el plan o el mosaico."""

    def __init__(self, tipo, turno, archivo):
        self.tipo = tipo
        self.turno = turno              # turno del centrado: si cambia tras un fallo, el usuario está delante
        self.archivo_antes = archivo    # lo último guardado en la galería antes de empezar
        self.mosaico = tipo == "mosaico"  # ha habido un mosaico (suelto o dentro del plan)
        self.noche = False              # ya ha sido de noche: el día siguiente es el amanecer
        self.montura = False            # se ha leído la montura alguna vez
        self.apuntado = None            # (ra_h, dec) del objeto
        self.alcanzada = False          # el objeto ha estado por encima de la altura mínima
        self.bajas = 0
        self.sin_voltear = 0
        self.averia_desde = None
        self.t_montura = None


class Vigilante:
    def __init__(self, deps, reloj=time.time, dormir=time.sleep, ruta=RUTA, config=leer_config):
        self.deps = deps
        self._reloj = reloj
        self._dormir = dormir
        self._ruta = ruta
        self._config = config
        self._lock = threading.Lock()
        self.sesion = None
        self.acabando = False
        self.resumen = self._leer()

    # ── Resumen ───────────────────────────────────────────────────────
    def _leer(self):
        try:
            with open(self._ruta, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _escribir(self, resumen):
        with self._lock:
            self.resumen = resumen
            try:
                os.makedirs(os.path.dirname(self._ruta) or ".", exist_ok=True)
                with open(self._ruta, "w", encoding="utf-8") as f:
                    json.dump(resumen, f, ensure_ascii=False, indent=1)
            except OSError as e:
                log.warning("Fin de la noche: no se pudo guardar el resumen: %s", e)

    def visto(self):
        if self.resumen and not self.resumen.get("visto"):
            self._escribir(dict(self.resumen, visto=True))

    def estado(self):
        r = self.resumen
        return dict(self._config(), acabando=self.acabando, resumen=r if r and not r.get("visto") else None)

    # ── Vigilancia ────────────────────────────────────────────────────
    def iniciar(self):
        threading.Thread(target=self._ejecutar, name="fin-noche", daemon=True).start()

    def _ejecutar(self):
        while True:
            try:
                self.vuelta()
            except Exception:
                log.exception("Fin de la noche: error inesperado")
            self._dormir(INTERVALO_S)

    def vuelta(self):
        conf = self._config()
        if not conf["activado"]:
            self.sesion = None
            return
        s = self.deps.situacion()
        tipo = "plan" if s["plan"] else "mosaico" if s["mosaico"] else "apilado" if s["bucle"] else None
        ses = self.sesion
        if tipo is None:
            if ses is not None:
                self._ha_parado(ses, s, conf)
            return
        if ses is None:
            ses = self.sesion = _Sesion(tipo, s["turno"], s["archivo"])
            self.visto()
        ses.tipo = tipo
        ses.mosaico = ses.mosaico or s["mosaico"]
        self._en_marcha(ses, s, conf)

    def _ha_parado(self, ses, s, conf):
        """Ya no hay nada en marcha: ¿ha acabado, ha fallado o lo ha parado el usuario?"""
        if ses.tipo in ("plan", "mosaico"):
            if s[ses.tipo + "_resultado"] in ("terminado", "error"):
                self.acabar(s[ses.tipo + "_mensaje"])
            else:
                self.sesion = None
            return
        if not s["errores"] or s["ocupado"] or (ses.averia_desde is not None and s["turno"] != ses.turno):
            self.sesion = None
            return
        self._averia(ses, s, conf, s["mensaje"])

    def _averia(self, ses, s, conf, texto):
        """Cuenta los minutos que lleva un fallo sin que nadie lo atienda. True si ya ha hecho algo."""
        if ses.averia_desde is None:
            ses.averia_desde = self._reloj()
            ses.turno = s["turno"]
            log.warning("Fin de la noche: apilado parado por un fallo (%s); se espera %g min", texto,
                        conf["minutos_sin_atender"])
        if self._reloj() - ses.averia_desde < conf["minutos_sin_atender"] * 60:
            return False
        if ses.tipo == "plan" and not s["sin_espacio"]:
            ses.averia_desde = None
            self.deps.seguir_plan(texto)
        else:
            self.acabar(_("{motivo} (nadie lo ha atendido en {n} min)", motivo=texto.rstrip(". "),
                          n=round(conf["minutos_sin_atender"])))
        return True

    def _en_marcha(self, ses, s, conf):
        pausa_plan = s["plan_pausado"] if ses.tipo == "plan" else s["mosaico_pausado"] if ses.tipo == "mosaico" else False
        if s["bucle"] and s["pausado"] and s["motivo_pausa"] and not s["atendido"]:
            averia = s["motivo_pausa"]
        elif not s["bucle"] and s["errores"] and pausa_plan:
            averia = s["mensaje"]
        else:
            averia = ""
        if not averia:
            ses.averia_desde = None
        elif self._averia(ses, s, conf, averia):
            return

        # Un plan sin pausar ya mira él la altura y el amanecer
        lo_lleva_el_plan = ses.tipo == "plan" and not pausa_plan
        if not self.deps.es_de_dia():
            ses.noche = True
        elif ses.noche and not lo_lleva_el_plan:
            self.acabar(_("Ha amanecido"))
            return

        ahora = self._reloj()
        if ses.t_montura is not None and ahora - ses.t_montura < INTERVALO_MONTURA_S:
            return
        ses.t_montura = ahora
        m = self.deps.leer_montura()
        if m is None:
            return
        ses.montura = True
        donde = (m["ra"], m["dec"])
        if ses.apuntado is None or separacion_deg(ses.apuntado, donde) > OTRO_OBJETO_DEG:
            ses.apuntado, ses.alcanzada, ses.bajas = donde, False, 0
        if m["alt"] >= conf["altura_minima"]:
            ses.alcanzada = True
        limite = conf["altura_minima"] if ses.alcanzada else min(conf["altura_minima"], self.deps.altura_general())
        ses.bajas = ses.bajas + 1 if m["alt"] < limite else 0
        ses.sin_voltear = ses.sin_voltear + 1 if (m["tras_volteo_min"] or 0) >= MINUTOS_TRAS_VOLTEO else 0
        baja, sin_voltear = ses.bajas >= LECTURAS_SEGUIDAS, ses.sin_voltear >= LECTURAS_SEGUIDAS
        if not (baja or sin_voltear):
            return
        motivo = (_("El objeto ha bajado de {n}° de altura", n=round(limite)) if baja else
                  _("La montura ha pasado el meridiano sin voltear"))
        if not lo_lleva_el_plan:
            self.acabar(motivo)
        elif s["plan_fase"] == "esperando":
            if m["siguiendo"]:
                log.warning("Fin de la noche: %s mientras el plan espera; se detiene la montura hasta el siguiente GoTo", motivo)
                self._parar_montura()
        elif sin_voltear:
            ses.sin_voltear = 0
            self.deps.seguir_plan(motivo)

    # ── Acabar ────────────────────────────────────────────────────────
    def _parar_montura(self, reconectar=False):
        try:
            return bool(self.deps.parar_montura(reconectar))
        except Exception as e:
            log.error("Fin de la noche: no se pudo detener la montura: %s", e)
            return False

    def acabar(self, motivo):
        ses = self.sesion
        self.acabando = True
        try:
            self._acabar(ses, motivo)
        finally:
            self.acabando = False
            self.sesion = None

    def _acabar(self, ses, motivo):
        deps, conf = self.deps, self._config()
        log.warning("Fin de la noche: %s. Se paran las fotos, se detiene la montura y se guarda", motivo)
        lineas, bien = [], True
        try:
            deps.detener_todo(motivo)
        except Exception:
            log.exception("Fin de la noche: error al parar las fotos")
        turno = deps.situacion()["turno"]

        def sin_usuario():
            # Un GoTo o un apilado nuevo mientras se acaba: el usuario ha vuelto, la montura es suya
            s = deps.situacion()
            return s["turno"] == turno and not (s["bucle"] or s["plan"] or s["mosaico"] or s["ocupado"])

        # Primero detenerla (lo que puede chocar) y después guardar, que tarda
        con_montura = ses.montura or deps.montura_conectada()
        parada = con_montura and self._parar_montura()
        try:
            g = deps.guardar(ses.archivo_antes, ses.mosaico)
        except Exception as e:
            log.exception("Fin de la noche: error al guardar")
            g = {"ok": False, "texto": _("No se pudo guardar la foto: {e}", e=e)}
        if g.get("texto"):
            lineas.append(g["texto"])
        bien = bien and g.get("ok", True)

        estado_montura = "sin_montura"
        if not con_montura:
            lineas.append(_("La montura no está conectada a ScopePower: comprueba que no siga en marcha"))
            bien = False
        else:
            for n in range(1, INTENTOS_PARAR):
                if parada or not sin_usuario():
                    break
                self._dormir(ESPERA_INTENTO_S)
                if sin_usuario():
                    parada = self._parar_montura(reconectar=n % 2 == 1)
            en_home = False
            if parada and conf["montura"] == "home" and sin_usuario():
                try:
                    r = deps.home()
                    en_home = bool(r.get("en_cero"))
                    aviso = "; ".join(r.get("avisos") or [])
                except Exception as e:
                    aviso = str(e)
                if not en_home:
                    log.warning("Fin de la noche: la montura no ha llegado a la posición de inicio: %s", aviso)
                    lineas.append(_("No ha llegado a la posición de inicio: {e}", e=aviso or "?"))
                    bien = False
            if not sin_usuario():
                estado_montura = "usuario"
            else:
                parada = self._parar_montura()      # comprobarlo al final: nada la ha vuelto a poner en marcha
                estado_montura = ("home" if en_home else "detenida") if parada else "error"
            if estado_montura == "error":
                lineas.append(_("¡La montura no contesta o no se ha detenido! Compruébala cuanto antes"))
                bien = False
            elif estado_montura != "usuario":
                lineas.append(_("Montura en su posición de inicio, detenida") if en_home else _("Montura detenida"))
                sol = self._aviso_sol()
                if sol:
                    lineas.append(sol)
        self._escribir({"hora": datetime.now().strftime("%H:%M"), "t": self._reloj(), "motivo": motivo, "lineas": lineas,
                        "bien": bien, "montura": estado_montura, "visto": False})
        log.warning("Fin de la noche terminado: %s", " · ".join(lineas))
        if estado_montura == "error":
            deps.decir(_("Atención: la montura no se ha detenido"))
        else:
            deps.decir(_("Apilado terminado por esta noche"))

    def _aviso_sol(self):
        try:
            p = self.deps.sol()
        except Exception as e:
            log.warning("Fin de la noche: no se pudo calcular el paso del Sol: %s", e)
            return _("Tapa el tubo antes de que le dé el Sol")
        if p is None:
            return ""
        return _("El Sol pasará por delante del tubo hacia las {hora}: tápalo antes",
                 hora=datetime.fromtimestamp(p["t"]).strftime("%H:%M"))
