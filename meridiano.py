# meridiano.py
#
# Volteo de meridiano (meridian flip) de una montura ecuatorial alemana durante el apilado.
#
# En una alemana el tubo va a un lado del pilar y los contrapesos al otro. Un objeto que sube
# por el este se fotografía con el tubo al oeste del pilar (SideOfPier = pierWest en ASCOM);
# cuando cruza el meridiano, si se le sigue sin más, el tubo acaba bajando hacia el trípode y los
# contrapesos quedan arriba. Hay que «voltear»: girar los dos ejes para seguir el mismo objeto
# con el tubo al otro lado (pierEast). Una altacimutal no lo necesita y aquí no se hace nada.
#
# Qué hace:
#   - Antes de cada foto del apilado (bucle_captura.py, igual que el dither) se mira el ángulo
#     horario de donde apunta la montura y su lado del pilar.
#   - Si el objeto aún no ha pasado `minutos_tras_meridiano` y la foto que va a empezar acabaría
#     después, se espera sin exponer: mejor perder unos minutos que una foto movida por el volteo.
#   - Pasado ese margen, con el tubo aún al oeste, se voltea: GoTo al mismo sitio (una alemana
#     elige el lado según el ángulo horario del destino) y, si el driver se queda en el mismo lado
#     y deja fijar SideOfPier, se fuerza escribiéndolo. Después se recentra con plate solving y
#     se sigue apilando.
#   - El campo queda girado 180°: el apilado alinea cada foto con los WCS de ASTAP como un giro
#     de cualquier ángulo más un desplazamiento (apilado.matriz_alineado), así que no hay que
#     hacer nada más. Los flats siguen valiendo: la cámara gira con el tubo.
#
# La lógica que decide es pura (decidir) para poder probarla sin montura
# (herramientas/probar_meridiano.py); voltear() se ejecuta dentro del hilo de la montura.

import time
import logging
import threading
import configparser

from astropy.time import Time
import astropy.units as u

from idioma import _

log = logging.getLogger("scopepower.meridiano")

LADO_ESTE = 0      # ASCOM pierEast: tubo al este del pilar, mirando al oeste (tras el volteo)
LADO_OESTE = 1     # ASCOM pierWest: tubo al oeste, mirando al este (antes del meridiano)
ESPERA_GOTO_S = 240.0

NADA, ESPERAR, VOLTEAR = "nada", "esperar", "voltear"


class ErrorVolteo(Exception):
    """El volteo no se pudo hacer: la montura no se movió o siguió en el mismo lado del pilar."""


def leer_config(ruta="config.ini"):
    """
    [Meridiano] de config.ini:
      activado               auto (solo si el driver dice que es alemana), true o false
      minutos_tras_meridiano margen tras el meridiano antes de voltear (muchas monturas no
                             voltean con el objeto justo en él)
      recentrar              recentrar con plate solving tras el volteo
    """
    cfg = configparser.ConfigParser(strict=False)
    cfg.read(ruta, encoding="utf-8")
    m = cfg["Meridiano"] if "Meridiano" in cfg else {}
    activado = str(m.get("activado", "auto")).strip().lower()
    if activado not in ("auto", "true", "false"):
        activado = "auto"
    try:
        margen = float(m.get("minutos_tras_meridiano", 5))
    except ValueError:
        margen = 5.0
    return {"activado": activado,
            "minutos_tras_meridiano": max(0.0, min(60.0, margen)),
            "recentrar": str(m.get("recentrar", "true")).strip().lower() != "false"}


def aplica(conf, modo_montura):
    """True si hay que vigilar el meridiano: `modo_montura` es el de AlignmentMode
    ('altacimutal', 'ecuatorial', 'ecuatorial_alemana' o None)."""
    if conf["activado"] == "true":
        return True
    if conf["activado"] == "false":
        return False
    return modo_montura == "ecuatorial_alemana"


def wrap12(horas):
    """Ángulo horario en (−12, 12] h: positivo al oeste del meridiano."""
    h = (horas + 12.0) % 24.0 - 12.0
    return 12.0 if h == -12.0 else h


def hora_siderea_h(t_unix, longitud_deg):
    """Hora sidérea local aparente en horas."""
    return float(Time(t_unix, format="unix").sidereal_time("apparent", longitude=longitud_deg * u.deg).hour)


def angulo_horario_h(ra_h, t_unix, longitud_deg):
    """Ángulo horario (h, oeste positivo) de la AR `ra_h` (la de la montura: JNow o J2000, la
    diferencia, de minutos de arco, no cuenta aquí)."""
    return wrap12(hora_siderea_h(t_unix, longitud_deg) - ra_h)


def decidir(ha_h, lado, exposicion_s, conf, volteado=False):
    """
    Qué hacer antes de la siguiente foto:
      VOLTEAR  el objeto ha pasado el margen y el tubo sigue al oeste del pilar
      ESPERAR  aún no toca, pero la foto acabaría pasado el margen: se espera sin exponer
      NADA     se puede exponer
    `lado` es SideOfPier (0, 1) o None si el driver no lo da; sin él se voltea una sola vez por
    objeto (`volteado` lo recuerda quien llama). Con el objeto lejos del meridiano (|HA| > 6 h,
    por debajo del polo) no se hace nada.
    """
    if abs(ha_h) > 6.0:
        return NADA
    margen_h = conf["minutos_tras_meridiano"] / 60.0
    ya_al_este = (lado == LADO_ESTE) if lado is not None else volteado
    if ya_al_este:
        return NADA
    if ha_h >= margen_h:
        return VOLTEAR
    if ha_h > -1.0 and ha_h + exposicion_s / 3600.0 > margen_h:
        return ESPERAR
    return NADA


def minutos_para_voltear(ha_h, conf):
    """Minutos hasta el volteo (negativo: ya toca)."""
    return (conf["minutos_tras_meridiano"] / 60.0 - ha_h) * 60.0


def leer_lado(tel):
    """SideOfPier (0 o 1), o None si el driver no lo da."""
    try:
        lado = int(tel.SideOfPier)
        return lado if lado in (LADO_ESTE, LADO_OESTE) else None
    except Exception:
        return None


def _esperar_goto(tel, dormir, t_max=ESPERA_GOTO_S):
    t0 = time.time()
    dormir(1.0)
    while bool(tel.Slewing):
        if time.time() - t0 > t_max:
            try:
                tel.AbortSlew()
            except Exception:
                pass
            raise ErrorVolteo(_("La montura no terminó el volteo en {s} s", s=round(t_max)))
        dormir(1.0)


def voltear(tel, ra_h, dec_deg, dormir=time.sleep):
    """
    Voltea la montura para seguir (ra_h, dec_deg) — coordenadas de la MONTURA — desde el otro
    lado del pilar. Se ejecuta DENTRO del hilo de la montura (montura.ejecutar). Devuelve
    {"antes", "despues", "forzado"}; lanza ErrorVolteo si sigue en el mismo lado.
    """
    antes = leer_lado(tel)
    try:
        if not bool(tel.Tracking):
            tel.Tracking = True
    except Exception:
        pass
    log.info("Volteo de meridiano: GoTo a AR %.4f h, Dec %+.3f° desde el lado %s", ra_h, dec_deg, antes)
    tel.SlewToCoordinatesAsync(float(ra_h), float(dec_deg))
    _esperar_goto(tel, dormir)
    despues = leer_lado(tel)
    forzado = False
    if antes is not None and despues == antes:
        puede = False
        try:
            puede = bool(tel.CanSetPierSide)
        except Exception:
            pass
        if not puede:
            raise ErrorVolteo(_("La montura sigue en el mismo lado del pilar tras el GoTo y su driver no deja cambiarlo"))
        log.info("Volteo de meridiano: el GoTo no cambió de lado; se fuerza con SideOfPier")
        tel.SideOfPier = LADO_ESTE if antes == LADO_OESTE else LADO_OESTE
        _esperar_goto(tel, dormir)
        despues = leer_lado(tel)
        forzado = True
        if despues == antes:
            raise ErrorVolteo(_("La montura sigue en el mismo lado del pilar tras el volteo"))
    log.info("Volteo de meridiano hecho: lado %s → %s%s", antes, despues, " (forzado)" if forzado else "")
    return {"antes": antes, "despues": despues, "forzado": forzado}


# ─────────────────────────────────────────────────────────────────────────────
#  Recentrado pendiente tras el volteo
# ─────────────────────────────────────────────────────────────────────────────
class RecentradoPendiente:
    """
    Si el recentrado tras el volteo falla (31-dic-2026, M 78: un pino tapaba el objeto y ASTAP
    no resolvió), el apilado sigue donde dejó el GoTo, que puede quedar a unos minutos de arco
    del objeto, y el encuadre ya no se corregía en toda la noche. Ahora queda pendiente: en
    cuanto el apilador resuelve una foto (foto_resuelta, desde apilado.py) el cielo vuelve a
    estar despejado y, antes de la foto siguiente, se recentra otra vez. Como mucho
    INTENTOS_MAX intentos por volteo; un GoTo nuevo o mover la montura a otro sitio lo anula.
    """

    INTENTOS_MAX = 3

    def __init__(self, reloj=time.time):
        self._lock = threading.Lock()
        self._reloj = reloj
        self.limpiar()

    def limpiar(self):
        with self._lock:
            self.objetivo = None       # SkyCoord ICRS del objeto a recentrar
            self.nombre = ""
            self.turno = None          # turno del centrado (centrado.py): un GoTo nuevo lo caduca
            self.desde = None          # cuándo falló el último intento
            self.intentos = 0          # intentos fallidos
            self.resuelta_t = None     # cuándo resolvió el apilador la última foto

    def marcar(self, objetivo, nombre, turno):
        """Anota un recentrado fallido. Devuelve True si queda pendiente y False si se agotaron
        los intentos (y se olvida)."""
        with self._lock:
            self.objetivo, self.nombre, self.turno = objetivo, nombre, turno
            self.intentos += 1
            self.desde = self._reloj()
            self.resuelta_t = None
            if self.intentos < self.INTENTOS_MAX:
                return True
        log.warning("Meridiano: el recentrado tras el volteo ha fallado %d veces; se deja como está",
                    self.INTENTOS_MAX)
        self.limpiar()
        return False

    def foto_resuelta(self):
        """El apilador ha resuelto una foto con ASTAP: hay estrellas otra vez."""
        with self._lock:
            if self.objetivo is not None:
                self.resuelta_t = self._reloj()

    def pendiente(self):
        with self._lock:
            return self.objetivo is not None

    def toca(self):
        """True si hay un recentrado pendiente y se ha resuelto una foto después del fallo."""
        with self._lock:
            return (self.objetivo is not None and self.resuelta_t is not None
                    and self.resuelta_t >= self.desde)


recentrado = RecentradoPendiente()
