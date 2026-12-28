# reenfoque.py
#
# Reenfocar a media noche sin perder lo que se estaba haciendo (apilado, plan o mosaico).
#
# Con el frío el tubo se encoge y el foco se va. La noche del 7 al 8-dic-2026 se enfocó con la
# Bahtinov a las 18:56 y no se volvió a enfocar: desde las 23:30 las estrellas fueron engordando
# foto a foto, y a la 00:36 el verde medía 7,5 px frente a 2,6 px una hora antes (el rojo, que en
# ese refractor enfoca en otro punto, apenas cambió). El apilado ya enseñaba la anchura en la web,
# pero nadie la miraba.
#
# Dos piezas:
#
#   VigilanteFoco: recibe la anchura de las estrellas (FWHM en verde, la de apilado.py) de cada
#   foto y dice cuándo el foco se ha ido: la mediana de las últimas FOTOS_MEDIANA fotos es un
#   `umbral` % más ancha que la mejor mediana de ese objeto (o de esa tesela). Se reinicia con el
#   apilado (otro objeto, otra altura, otro seeing) y después de reenfocar. Avisa una vez; vuelve a
#   avisar si sigue empeorando otro tanto.
#
#   PausaEnfoque: el flujo de reenfocar sin cortar el apilado, como «Pausar y hacer darks»
#   (pausa_darks.py). Pausa el bucle con motivo (el plan y el mosaico no reanudan una pausa con
#   motivo: esperan), espera a que acabe la foto en curso y:
#     - modo "auto" (enfocador motorizado): enciende el vivo con «Enfoque: solo verde» en el mismo
#       sitio, lanza el autoenfoque (curva en V con las estrellas del campo, autoenfoque.py), para
#       el vivo y reanuda. La montura no se mueve.
#     - modo "bahtinov" (a mano): apunta la montura donde está, va a la estrella brillante más
#       cercana (guia.ESTRELLAS_ENFOQUE), enciende el vivo con «Enfoque: solo verde» y espera a que
#       el usuario enfoque con la máscara en Cámara y pulse «Enfocado: volver». Entonces vuelve
#       al sitio apuntado, recentra con plate solving y reanuda. Las fotos siguientes se alinean
#       con las de antes por sus WCS, como tras un volteo de meridiano.
#   Cancelar a medias también vuelve al sitio y reanuda. Si no puede volver, deja el apilado en
#   pausa: seguir sería apilar la estrella. Si el apilado se detiene mientras tanto (aunque el plan
#   haya empezado ya otro), se termina sin moverse ni reanudar nada.
#
# El módulo no importa la app: recibe el bucle y unas funciones (mover la montura, centrar, el
# vivo, el autoenfoque...) para poder probarlo sin equipo (herramientas/probar_reenfoque.py).

import configparser
import logging
import math
import threading
import time

import numpy as np

from idioma import _

log = logging.getLogger("scopepower.reenfoque")

FOTOS_MEDIANA = 3           # la anchura «actual» es la mediana de las últimas 3 fotos (una con mal seeing no basta)
FOTOS_MINIMAS = 4           # y hacen falta al menos 4 fotos del objeto antes de decir nada
UMBRAL_POR_DEFECTO = 25.0   # % más ancha que la mejor del objeto: el 8-dic se pasó a las 23:34 (de 3,9 a 4,9 px)
FACTOR_NOCHE = 1.6         # con la mejor de la noche el umbral es 1,6 veces mayor (25 % → 40 %)
HORAS_NOCHE = 3.0           # sin fotos en tanto tiempo, la mejor de la noche se olvida
MINUTOS_ENTRE_AUTO = 20.0   # entre dos reenfoques automáticos: si no sirve, no se repite cada foto

MODOS = ("auto", "bahtinov")
FASES = ("", "esperando_foto", "yendo_estrella", "enfocando", "autoenfoque", "volviendo")


def leer_config(ruta="config.ini"):
    """
    [Reenfoque] de config.ini:
      aviso       true: avisa por voz y en Apilado cuando las estrellas engordan (el foco se ha ido)
      umbral      % más ancha que la mejor del objeto para dar el foco por perdido
      automatico  true: con enfocador motorizado, reenfoca solo en el sitio al perderse el foco
      minutos_entre_automaticos  mínimo entre dos reenfoques automáticos
    """
    cfg = configparser.ConfigParser(strict=False)
    cfg.read(ruta, encoding="utf-8")
    r = cfg["Reenfoque"] if "Reenfoque" in cfg else {}

    def numero(clave, defecto, lo, hi):
        try:
            return max(lo, min(hi, float(r.get(clave, defecto))))
        except (TypeError, ValueError):
            return defecto

    return {"aviso": str(r.get("aviso", "true")).strip().lower() != "false",
            "umbral": numero("umbral", UMBRAL_POR_DEFECTO, 5.0, 200.0),
            "automatico": str(r.get("automatico", "true")).strip().lower() != "false",
            "minutos_entre_automaticos": numero("minutos_entre_automaticos", MINUTOS_ENTRE_AUTO, 0.0, 600.0)}


# ─── Vigilante: ¿se ha ido el foco? ──────────────────────────────────────────

class VigilanteFoco:
    """
    Dos referencias: la mejor anchura del objeto (o de la tesela), que se olvida con cada apilado
    nuevo, y la mejor de la noche, que se guarda entre objetos para que una deriva lenta, repartida
    entre teselas de diez minutos, también se vea. Con la de la noche el umbral es FACTOR_NOCHE
    veces mayor: de un objeto a otro la anchura cambia algo con la altura y el seeing (la noche
    del 7-dic, entre 3,5 y 4,1 px con el foco bien). Las dos se olvidan al reenfocar.
    """

    def __init__(self, umbral=UMBRAL_POR_DEFECTO, reloj=time.monotonic):
        self._lock = threading.Lock()
        self._reloj = reloj
        self.umbral = float(umbral)
        self.mejor_noche = None
        self._t_ultima = None
        self.reiniciar("inicio", noche=True)

    def reiniciar(self, motivo="", noche=False):
        """Otro objeto u otra tesela (noche=False) o recién enfocado (noche=True): se mide de nuevo."""
        with self._lock:
            self.fwhms = []
            self.mejor = None
            self.motivo = motivo
            if noche:
                self.mejor_noche = None
                # La anchura «actual» con la que se avisó por última vez: se guarda entre objetos
                # para no repetir el aviso en cada tesela si el foco sigue igual de mal
                self.avisado_en = None
        if motivo:
            log.debug("Vigilante del foco reiniciado: %s", motivo)

    def poner_umbral(self, umbral):
        with self._lock:
            self.umbral = float(umbral)

    def anotar(self, fwhm):
        """La anchura (px) de una foto. Devuelve estado()."""
        try:
            v = float(fwhm)
        except (TypeError, ValueError):
            return self.estado()
        if not (math.isfinite(v) and v > 0):
            return self.estado()
        with self._lock:
            ahora = self._reloj()
            if self._t_ultima is not None and ahora - self._t_ultima > HORAS_NOCHE * 3600.0:
                self.mejor_noche = None         # otra noche sin cerrar la app
            self._t_ultima = ahora
            self.fwhms.append(v)
            if len(self.fwhms) > 500:
                self.fwhms.pop(0)
            if len(self.fwhms) >= FOTOS_MEDIANA:
                actual = float(np.median(self.fwhms[-FOTOS_MEDIANA:]))
                if self.mejor is None or actual < self.mejor:
                    self.mejor = actual
                if self.mejor_noche is None or actual < self.mejor_noche:
                    self.mejor_noche = actual
        return self.estado()

    def _actual(self):
        if len(self.fwhms) < FOTOS_MEDIANA:
            return None
        return float(np.median(self.fwhms[-FOTOS_MEDIANA:]))

    def estado(self):
        with self._lock:
            actual = self._actual()
            aumento = (actual / self.mejor - 1.0) if (actual is not None and self.mejor) else None
            aumento_noche = (actual / self.mejor_noche - 1.0) if (actual is not None and self.mejor_noche) else None
            suficientes = len(self.fwhms) >= FOTOS_MINIMAS
            por_objeto = suficientes and aumento is not None and aumento * 100.0 >= self.umbral
            por_noche = (suficientes and aumento_noche is not None
                         and aumento_noche * 100.0 >= self.umbral * FACTOR_NOCHE)
            return {"n": len(self.fwhms), "mejor": round(self.mejor, 2) if self.mejor else None,
                    "mejor_noche": round(self.mejor_noche, 2) if self.mejor_noche else None,
                    "actual": round(actual, 2) if actual is not None else None,
                    "aumento": round(aumento * 100.0, 1) if aumento is not None else None,
                    "aumento_noche": round(aumento_noche * 100.0, 1) if aumento_noche is not None else None,
                    "umbral": self.umbral, "perdido": bool(por_objeto or por_noche),
                    "por_noche": bool(por_noche and not por_objeto),
                    "avisado": self.avisado_en is not None}

    def toca_avisar(self):
        """
        True la primera vez que el foco se da por perdido, y otra vez si desde ese aviso la
        anchura ha crecido otro `umbral` %. Marca el aviso.
        """
        e = self.estado()
        if not e["perdido"]:
            return False
        with self._lock:
            actual = self._actual()
            if self.avisado_en is not None and actual < self.avisado_en * (1.0 + self.umbral / 100.0):
                return False
            self.avisado_en = actual
        return True


# El de la app: lo alimenta apilado.py con cada foto y lo consulta el bucle de captura
vigilante = VigilanteFoco()


# ─── Estrella para enfocar a mano ────────────────────────────────────────────

def separacion_deg(ra1_h, dec1, ra2_h, dec2):
    a1, a2 = math.radians(ra1_h * 15.0), math.radians(ra2_h * 15.0)
    d1, d2 = math.radians(dec1), math.radians(dec2)
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(a1 - a2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def estrella_cercana(estrellas, ra_h, dec_deg, altura, altura_minima=25.0, magnitud_maxima=2.1):
    """
    La estrella brillante más cercana a (ra_h, dec_deg) que está por encima de `altura_minima`:
    cuanto menos se mueva la montura, antes se vuelve y menos riesgo de un volteo. `estrellas`:
    [(nombre, ra_h, dec_deg, mag)], `altura(ra_h, dec_deg)` en grados. Devuelve
    {nombre, ra_h, dec_deg, mag, separacion, altura} o None.
    """
    mejor = None
    for nombre, ra, dec, mag in estrellas:
        if mag > magnitud_maxima:
            continue
        try:
            alt = float(altura(ra, dec))
        except Exception:
            continue
        if alt < altura_minima:
            continue
        sep = separacion_deg(ra_h, dec_deg, ra, dec)
        if mejor is None or sep < mejor["separacion"]:
            mejor = {"nombre": nombre, "ra_h": ra, "dec_deg": dec, "mag": mag,
                     "separacion": round(sep, 1), "altura": round(alt, 1)}
    return mejor


# ─── El flujo ────────────────────────────────────────────────────────────────

class Cancelado(Exception):
    pass


class PausaEnfoque:
    def __init__(self, bucle, camara, pausar_apilado, reanudar_apilado, captura_en_curso,
                 posicion_actual, estrella_cercana, mover, centrar,
                 vivo_iniciar, vivo_parar, autoenfoque_iniciar, autoenfoque_estado, autoenfoque_parar,
                 al_terminar=None, decir=None, intervalo=0.5):
        """
        bucle               : BucleCaptura (activo, pausar(motivo), reanudar, parado_en_pausa)
        camara              : TrabajadorCOM de la cámara (para .ocupado)
        pausar_apilado / reanudar_apilado : las de apilado.py
        captura_en_curso()  : True mientras hay una exposición en marcha
        posicion_actual()   : (ra_h, dec_deg) J2000 adonde apunta ahora la montura
        estrella_cercana(ra_h, dec_deg) : la de estrella_cercana() de este módulo, o None
        mover(ra_h, dec_deg, cancelar)  : GoTo que espera a que llegue (sin centrar); lanza si falla
        centrar(ra_h, dec_deg, nombre, cancelar) : centra con plate solving; devuelve un texto
        vivo_iniciar() / vivo_parar()   : el vivo con «Enfoque: solo verde» (lanzan RuntimeError)
        autoenfoque_iniciar() / autoenfoque_estado() / autoenfoque_parar() : autoenfoque.trabajo
        al_terminar(enfocado)           : tras reenfocar (el vigilante y la deriva empiezan de nuevo)
        decir(texto)                    : voz del PC; opcional
        """
        self._bucle = bucle
        self._camara = camara
        self._pausar_apilado = pausar_apilado
        self._reanudar_apilado = reanudar_apilado
        self._captura_en_curso = captura_en_curso
        self._posicion_actual = posicion_actual
        self._estrella_cercana = estrella_cercana
        self._mover = mover
        self._centrar = centrar
        self._vivo_iniciar = vivo_iniciar
        self._vivo_parar = vivo_parar
        self._af_iniciar = autoenfoque_iniciar
        self._af_estado = autoenfoque_estado
        self._af_parar = autoenfoque_parar
        self._al_terminar = al_terminar
        self._decir = decir
        self._intervalo = intervalo
        self._lock = threading.Lock()
        self._cancelar = threading.Event()
        self._volver = threading.Event()
        self._hilo = None
        self.fase = ""
        self.modo = ""
        self.automatico = False     # lo lanzó el vigilante, no el usuario
        self.estrella = None
        self.origen = None          # (ra_h, dec_deg) adonde se vuelve
        self.mensaje = ""
        self.error = ""
        self.resultado = ""         # lo que dejó el autoenfoque o el recentrado
        self.reanudado = False
        self._salio = False
        self._arranque = None       # qué apilado se está reenfocando (bucle.inicio)
        self.t_ultimo_auto = None   # time.monotonic() del último reenfoque automático

    # ── Consultas ─────────────────────────────────────────────────────
    @property
    def activo(self):
        return self.fase != ""

    def estado(self):
        with self._lock:
            return {"fase": self.fase, "activo": self.fase != "", "modo": self.modo, "automatico": self.automatico,
                    "estrella": dict(self.estrella) if self.estrella else None, "mensaje": self.mensaje,
                    "error": self.error, "resultado": self.resultado, "reanudado": self.reanudado}

    def _voz(self, texto):
        if self._decir:
            try:
                self._decir(texto)
            except Exception:
                pass

    def _msg(self, texto, fase=None):
        with self._lock:
            self.mensaje = texto
            if fase is not None:
                self.fase = fase
        log.info("Reenfoque: %s", texto)

    # ── Acciones ──────────────────────────────────────────────────────
    def iniciar(self, modo, automatico=False):
        """Pausa el apilado y empieza el flujo. Lanza RuntimeError si no se puede."""
        if modo not in MODOS:
            raise ValueError(_("Modo de reenfoque desconocido"))
        with self._lock:
            if self.fase:
                raise RuntimeError(_("Ya se está reenfocando"))
            if not self._bucle.activo:
                raise RuntimeError(_("El apilado no está en marcha"))
            self.modo, self.automatico = modo, bool(automatico)
            self.estrella = self.origen = None
            self._salio = False
            self._arranque = getattr(self._bucle, "inicio", None)
            self.error = self.resultado = ""
            self.reanudado = False
            self.fase = "esperando_foto"
            self.mensaje = _("Apilado en pausa: esperando a que termine la foto en curso")
            if automatico:
                self.t_ultimo_auto = time.monotonic()
        self._cancelar.clear()
        self._volver.clear()
        self._pausar_apilado()
        self._bucle.pausar(_("En pausa para reenfocar"))
        log.info("Reenfoque %s (%s)", modo, "automático" if automatico else "pedido por el usuario")
        self._hilo = threading.Thread(target=self._ejecutar, name="reenfoque", daemon=True)
        self._hilo.start()

    def puede_automatico(self, minutos_entre):
        """Ha pasado bastante desde el último reenfoque automático (si no sirvió, no se repite cada foto)."""
        with self._lock:
            return (self.t_ultimo_auto is None
                    or time.monotonic() - self.t_ultimo_auto >= float(minutos_entre) * 60.0)

    def enfocado(self):
        """El usuario ha enfocado con la Bahtinov (y quitado la máscara): se vuelve al sitio."""
        with self._lock:
            if self.fase != "enfocando":
                raise RuntimeError(_("Todavía no toca volver: la montura aún no está en la estrella"))
        self._volver.set()

    def cancelar(self):
        """Deja de reenfocar: si la montura se movió, vuelve al sitio; después sigue el apilado."""
        with self._lock:
            if not self.fase:
                return
        log.info("Reenfoque cancelado en la fase %s", self.fase)
        self._cancelar.set()
        self._volver.set()

    def esperar(self, timeout=None):
        hilo = self._hilo
        if hilo is not None:
            hilo.join(timeout)
        return not self.activo

    # ── Hilo ──────────────────────────────────────────────────────────
    def _sigue(self):
        """El apilado que se pausó sigue en marcha: ni detenido ni sustituido por el objeto siguiente del plan."""
        return self._bucle.activo and getattr(self._bucle, "inicio", None) == self._arranque

    def _foto_terminada(self):
        return (getattr(self._bucle, "parado_en_pausa", True) and not self._camara.ocupado
                and not self._captura_en_curso())

    def _esperar(self, condicion, cortar_con_cancelar=True):
        """Espera a condicion(); False si el apilado se detiene (o se cancela, si se pide)."""
        while not condicion():
            if not self._sigue():
                return False
            if cortar_con_cancelar and self._cancelar.is_set():
                raise Cancelado()
            time.sleep(self._intervalo)
        return True

    def _ejecutar(self):
        enfocado = False
        try:
            try:
                if not self._esperar(self._foto_terminada):
                    self._terminar_sin_reanudar(_("El apilado se ha detenido; no se reenfoca"))
                    return
                enfocado = self._auto() if self.modo == "auto" else self._bahtinov()
            except Cancelado:
                self._msg(_("Reenfoque cancelado"))
            except Exception as e:
                if isinstance(e, RuntimeError):
                    log.warning("Reenfoque: %s", e)
                else:
                    log.exception("Reenfoque: falló")
                with self._lock:
                    self.error = str(e)
            finally:
                self._parar_vivo()
            if not self._sigue():
                self._terminar_sin_reanudar(_("El apilado se ha detenido; no se vuelve al objeto"))
                return
            if self._salio:
                en_el_objeto = self._volver_al_origen()
                if not self._sigue():
                    self._terminar_sin_reanudar(_("El apilado se ha detenido; no se vuelve al objeto"))
                    return
                if not en_el_objeto:
                    self._quedar_en_pausa()
                    return
            if enfocado and self._al_terminar:
                try:
                    self._al_terminar(True)
                except Exception:
                    log.exception("Reenfoque: al_terminar falló")
            self._reanudar(enfocado)
        except Exception:
            log.exception("Reenfoque: error inesperado al terminar")
            with self._lock:
                self.fase = ""

    def _auto(self):
        self._msg(_("Reenfocando con el enfocador motorizado: encendiendo el modo en vivo"), fase="autoenfoque")
        self._voz(_("El foco se ha ido. Reenfocando con el enfocador"))
        self._vivo_iniciar()
        self._af_iniciar()
        while True:
            e = self._af_estado() or {}
            if not e.get("en_curso"):
                break
            if not self._sigue() or self._cancelar.is_set():
                self._af_parar()
                while (self._af_estado() or {}).get("en_curso"):
                    time.sleep(self._intervalo)
                if not self._sigue():
                    return False
                raise Cancelado()
            if e.get("mensaje"):
                with self._lock:
                    self.mensaje = _("Autoenfoque: {m}", m=e["mensaje"])
            time.sleep(self._intervalo)
        e = self._af_estado() or {}
        if e.get("error"):
            raise RuntimeError(_("el autoenfoque ha fallado: {e}", e=e["error"]))
        with self._lock:
            self.resultado = e.get("mensaje") or ""
        return e.get("fase") == "terminado"

    def _bahtinov(self):
        """Va a la estrella y espera al usuario. True si dice que ha enfocado."""
        ra, dec = self._posicion_actual()
        with self._lock:
            self.origen = (float(ra), float(dec))
        estrella = self._estrella_cercana(ra, dec)
        if not estrella:
            raise RuntimeError(_("no hay ninguna estrella brillante lo bastante alta para enfocar"))
        with self._lock:
            self.estrella = estrella
        self._msg(_("Yendo a {estrella} para enfocar ({sep}° de aquí)", estrella=estrella["nombre"],
                    sep=estrella["separacion"]), fase="yendo_estrella")
        self._voz(_("Moviendo el telescopio a {estrella} para enfocar", estrella=estrella["nombre"]))
        self._salio = True          # desde aquí, pase lo que pase, hay que volver al objeto
        try:
            self._mover(estrella["ra_h"], estrella["dec_deg"], self._cancelar)
        except Exception:
            if self._cancelar.is_set():
                raise Cancelado()
            raise
        if self._cancelar.is_set():
            raise Cancelado()
        if not self._sigue():
            return False
        try:
            self._vivo_iniciar()
            texto = _("En {estrella}. Pon la máscara Bahtinov, enfoca en Cámara con el vivo, quita la máscara y "
                      "pulsa «Enfocado: volver»", estrella=estrella["nombre"])
        except RuntimeError as e:
            texto = _("En {estrella}. Enfoca con la máscara Bahtinov en Cámara ({e}), quítala y pulsa "
                      "«Enfocado: volver»", estrella=estrella["nombre"], e=e)
        self._msg(texto, fase="enfocando")
        self._voz(_("Telescopio en {estrella}. Pon la máscara y enfoca", estrella=estrella["nombre"]))
        while not self._volver.is_set():
            if not self._sigue():
                return False
            self._volver.wait(self._intervalo)
        return not self._cancelar.is_set()

    def _parar_vivo(self):
        try:
            self._vivo_parar()
        except Exception as e:
            log.warning("Reenfoque: no se pudo parar el vivo: %s", e)

    def _volver_al_origen(self):
        """Vuelve y recentra. False si la montura no pudo volver (el recentrado fallido no cuenta)."""
        ra, dec = self.origen
        self._msg(_("Volviendo al objeto y recentrando"), fase="volviendo")
        self._voz(_("Volviendo al objeto"))
        try:
            self._mover(ra, dec, None)
        except Exception as e:
            log.warning("Reenfoque: la vuelta al objeto falló: %s", e)
            with self._lock:
                self.error = _("no se pudo volver al objeto: {e}", e=e)
            return False
        if not self._sigue():
            return True
        try:
            texto = self._centrar(ra, dec, _("vuelta del reenfoque"), None)
            if texto:
                with self._lock:
                    self.resultado = (self.resultado + " · " if self.resultado else "") + _("recentrado: {r}", r=texto)
        except Exception as e:
            log.warning("Reenfoque: el recentrado falló (%s); se sigue apilando", e)
        return True

    def _quedar_en_pausa(self):
        """La montura no está en el objeto: el apilado se queda en pausa, con el motivo a la vista."""
        texto = _("Apilado en pausa: {e}. Haz GoTo al objeto y pulsa Reanudar", e=self.error)
        with self._lock:
            self.fase = ""
            self.mensaje = texto
            self.reanudado = False
        self._reanudar_apilado()        # solo espera el bucle: al pulsar Reanudar no hace falta nada más
        self._bucle.pausar(texto)
        log.error("Reenfoque terminado sin volver al objeto: %s", self.error)
        self._voz(_("Apilado en pausa: el telescopio no ha podido volver al objeto"))

    def _reanudar(self, enfocado):
        if self.error:
            texto = _("No se pudo reenfocar ({e}); sigue el apilado", e=self.error)
        elif self._cancelar.is_set():
            texto = _("Reenfoque cancelado; sigue el apilado")
        elif enfocado:
            texto = _("Reenfocado; sigue el apilado") + (f" ({self.resultado})" if self.resultado else "")
        else:
            texto = _("Sigue el apilado")
        with self._lock:
            self.fase = ""
            self.mensaje = texto
            self.reanudado = True
        self._reanudar_apilado()
        self._bucle.reanudar()
        log.info("Reenfoque terminado: %s", texto)
        self._voz(_("Reenfocado; sigue el apilado") if enfocado and not self.error
                  else _("Sigue el apilado"))

    def _terminar_sin_reanudar(self, texto):
        with self._lock:
            self.fase = ""
            self.mensaje = texto
            self.reanudado = False
        log.info("Reenfoque terminado sin reanudar: %s", texto)
