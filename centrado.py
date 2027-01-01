# centrado.py
#
# Centrado automático en bucle cerrado tras un GOTO.
#
# En cada vuelta: foto corta -> plate solve -> error angular entre el centro
# real de la imagen y el objetivo -> si está dentro de tolerancia, fin; si no,
# corrección y otra vuelta. Se para cuando se alcanza la tolerancia, cuando se
# agota el número de vueltas o cuando una vuelta no mejora claramente a la
# anterior (holgura de la montura: seguir moviendo solo empeora).
#
# Corrección: en la primera vuelta se hace Sync a la posición resuelta y Slew al
# objetivo (así los GOTO siguientes también mejoran). En las demás vueltas NO se
# sincroniza: se ordena un desplazamiento relativo (posición que la montura cree
# tener + error medido). Las monturas baratas responden bien a movimientos
# pequeños aunque su idea absoluta de dónde apuntan sea mala, y encadenar Syncs
# en una SynScan toca su modelo de alineación.
#
# El Sync no siempre surte efecto: SynScan Pro puede dejarlo pendiente de confirmar
# o mezclarlo con su modelo de alineación. Por eso se lee la posición tras el Sync
# (si no cambió, se corrige en relativo en esa misma vuelta) y, si la vuelta con
# Sync no mejora, se prueba un desplazamiento relativo antes de darse por vencido.

import os
import time
import threading
import logging
import subprocess
import configparser

import numpy as np
from astropy.io import fits
from astropy.coordinates import SkyCoord
import astropy.units as u

from hardware import capturar_frame_con_pixel, pistas_platesolve, ganancia_configurada, asentamiento_montura, CapturaCancelada, ErrorHardware, estado_captura
import coordenadas
import rotacion_camara
from idioma import _, ngettext, fmt_num

log = logging.getLogger("scopepower.centrado")

RUTA_FITS_CENTRADO = os.path.join("static", "centrado_mono.fits")
# Vista previa JPG de la última foto del centrado (la enseña la pantalla GoTo)
RUTA_PREVIEW_CENTRADO = os.path.join("static", "centrado_preview.jpg")


class CentradoCancelado(CapturaCancelada):
    # Hereda de CapturaCancelada para que el hilo de la montura (hardware.py) la deje pasar tal cual
    # en vez de convertirla en un ErrorHardware
    pass


class TurnoCaducado(RuntimeError):
    """El centrado que se pide es de un GoTo que ya no vale: hay otro posterior o se ha cancelado."""


def leer_config():
    cfg = configparser.ConfigParser(strict=False)
    cfg.read("config.ini")
    c = cfg["Centrado"] if "Centrado" in cfg else {}
    d = cfg["Dispositivos"] if "Dispositivos" in cfg else {}
    return {
        "tolerancia_arcmin": float(c.get("tolerancia_arcmin", 3.0)),
        "max_vueltas": int(c.get("max_vueltas", 3)),
        "exposicion": float(c.get("exposicion_centrado", 5.0)),
        "sync_primera_vuelta": str(c.get("sync_primera_vuelta", "true")).lower() == "true",
        "centrar_tras_goto": str(c.get("centrar_tras_goto", "true")).lower() == "true",
        "asentamiento_s": asentamiento_montura("Centrado"),
        "binning": int(d.get("binning_camara", 1)),
        "focal": float(d.get("focal_len", 250)),
        "ruta_astap": cfg.get("General", "ruta_astap", fallback=""),
    }


def resolver_con_astap(ruta_fits, ruta_astap, timeout=90):
    """
    Resuelve un FITS con ASTAP. Devuelve (ra_grados, dec_grados) del centro de
    la imagen o None si no resuelve / se cuelga.
    """
    base = os.path.splitext(ruta_fits)[0]
    ini = base + ".ini"
    for f in (ini, base + ".wcs"):
        try:
            os.remove(f)
        except OSError:
            pass
    try:
        subprocess.run(f'"{ruta_astap}" -f "{ruta_fits}" -solve -r 50',
                       shell=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        log.warning("ASTAP no terminó en %s s", timeout)
        return None
    if not os.path.exists(ini):
        return None
    ra = dec = None
    resuelto = False
    with open(ini) as f:
        for linea in f:
            if linea.startswith("PLTSOLVD=T"):
                resuelto = True
            elif linea.startswith("CRVAL1="):
                ra = float(linea.split("=", 1)[1])
            elif linea.startswith("CRVAL2="):
                dec = float(linea.split("=", 1)[1])
    rotacion_camara.anotar_ini(ini, "centrado")   # el giro de la cámara, para el planetario
    for f in (ini, base + ".wcs"):
        try:
            os.remove(f)
        except OSError:
            pass
    if not resuelto or ra is None or dec is None:
        return None
    return ra, dec


class TrabajoCentrado:
    """Estado observable del centrado en curso (uno a la vez)."""

    def __init__(self):
        self.antes_de_foto = None     # callback opcional antes de cada foto (vigilante del seguimiento)
        self._lock = threading.Lock()
        self._cancelar = threading.Event()
        # Cada GoTo pide turno (nuevo_goto). Otro GoTo o «Cancelar centrado» lo caducan, y la espera
        # del GoTo anterior ya no puede arrancar su centrado (el 24-dic-2026 el de M31 arrancó con
        # el telescopio de camino a M33 y lo devolvió a M31).
        self._turno = 0
        self.imagen_version = 0    # sube con cada vista previa nueva (la web la refresca por ella)
        # Fase previa al centrado (p. ej. el asentamiento de la montura tras el GoTo) y
        # motivo por el que se omitió: así la pantalla GoTo nunca se queda muda entre
        # "telescopio en el objeto" y la primera foto del centrado.
        self.previo = None         # {"mensaje", "inicio", "hasta"}
        self.omitido = None        # {"mensaje", "hora"}
        self._reiniciar()

    def _reiniciar(self):
        self.en_curso = False
        self.terminado = False
        self.vuelta = 0
        self.max_vueltas = 0
        self.tolerancia = 0.0
        self.errores = []          # error en minutos de arco por vuelta
        self.mensaje = ""
        self.paso = ""             # foto | resolver | medir | corregir | asentar (dentro de la vuelta)
        self.paso_inicio = None
        self.resultado = ""        # centrado | fuera_tolerancia | sin_mejora | error | cancelado
        self.detalle = ""
        self.sin_resolver = False  # error porque ASTAP no resolvió la foto (nubes, un árbol)
        self.objetivo = None       # (ra_h, dec_deg)
        self.objeto = ""
        self.imagen = None         # {"version", "hora", "vuelta"} de la última vista previa

    def estado(self):
        with self._lock:
            ahora = time.time()
            previo = None
            if self.previo and not self.en_curso:
                previo = {"mensaje": self.previo["mensaje"],
                          "transcurrido": round(ahora - self.previo["inicio"], 1),
                          "restante": (round(max(0.0, self.previo["hasta"] - ahora), 1)
                                       if self.previo.get("hasta") else None)}
            omitido = None
            if self.omitido and ahora - self.omitido["hora"] < 120:
                omitido = {"mensaje": self.omitido["mensaje"], "hace": round(ahora - self.omitido["hora"], 1)}
            return {
                "en_curso": self.en_curso,
                "terminado": self.terminado,
                "vuelta": self.vuelta,
                "max_vueltas": self.max_vueltas,
                "tolerancia": self.tolerancia,
                "errores": list(self.errores),
                "error_final": self.errores[-1] if self.errores else None,
                "mensaje": self.mensaje,
                "paso": self.paso,
                "paso_s": round(ahora - self.paso_inicio, 1) if self.paso_inicio else 0.0,
                "previo": previo,
                "omitido": omitido,
                "resultado": self.resultado,
                "detalle": self.detalle,
                "sin_resolver": self.sin_resolver,
                "objeto": self.objeto,
                "imagen": dict(self.imagen) if self.imagen else None,
                "captura": estado_captura.como_dict(),
            }

    def _msg(self, texto, paso=None):
        with self._lock:
            self.mensaje = texto
            if paso is not None and paso != self.paso:
                self.paso, self.paso_inicio = paso, time.time()
        log.info(texto)

    def nuevo_goto(self):
        """Hay un GoTo nuevo: caduca la espera del anterior y cancela su centrado si está en marcha.
        Devuelve el turno, que se pasa a anunciar_previo, anunciar_omitido e iniciar."""
        with self._lock:
            self._turno += 1
            turno, en_curso, habia_previo = self._turno, self.en_curso, self.previo is not None
            self.previo = None
            self.omitido = None
            if en_curso:
                self._cancelar.set()
                estado_captura.cancelar.set()
        if en_curso or habia_previo:
            log.info("GoTo nuevo: se anula el centrado del anterior (%s)", "en marcha" if en_curso else "en espera")
        return turno

    def turno_actual(self):
        """El turno vigente, para quien va a centrar más tarde sin que haya un GoTo nuevo."""
        with self._lock:
            return self._turno

    def turno_vigente(self, turno):
        with self._lock:
            return turno == self._turno

    def esperar_turno(self, turno, segundos):
        """Duerme `segundos` o hasta que caduque el turno. Devuelve si sigue vigente."""
        fin = time.time() + segundos
        while self.turno_vigente(turno):
            falta = fin - time.time()
            if falta <= 0:
                return True
            time.sleep(min(0.25, falta))
        return False

    def esperar_libre(self, turno, segundos):
        """Espera a que acabe el centrado cancelado del GoTo anterior (ASTAP puede tardar un poco
        en soltarlo). Devuelve si el turno sigue vigente."""
        fin = time.time() + segundos
        while self.en_curso and self._cancelar.is_set() and time.time() < fin and self.turno_vigente(turno):
            time.sleep(0.25)
        return self.turno_vigente(turno)

    def anunciar_previo(self, mensaje, segundos=None, turno=None):
        """Lo que pasa ANTES de que arranque el centrado (esperar a la montura, asentamiento).
        `segundos`, si se sabe cuánto va a durar: la web enseña la cuenta atrás."""
        with self._lock:
            if turno is not None and turno != self._turno:
                return
            ahora = time.time()
            self.previo = {"mensaje": mensaje, "inicio": ahora,
                           "hasta": ahora + float(segundos) if segundos else None}
            self.omitido = None
        log.info("Centrado, fase previa: %s", mensaje)

    def anunciar_omitido(self, motivo, turno=None):
        """El centrado no se va a hacer (de día, cámara ocupada...): la web lo dice y deja de esperar."""
        with self._lock:
            if turno is not None and turno != self._turno:
                return
            self.previo = None
            self.omitido = {"mensaje": motivo, "hora": time.time()}
        log.info("Centrado omitido: %s", motivo)

    def cancelar(self):
        """Cancela el centrado en marcha o, si aún no ha empezado, la espera tras el GoTo."""
        with self._lock:
            self._turno += 1
            en_espera = self.previo is not None and not self.en_curso
            if not en_espera:
                self._cancelar.set()
                estado_captura.cancelar.set()
        if en_espera:
            self.anunciar_omitido(_("Centrado cancelado por el usuario"))

    def _comprobar_cancelacion(self):
        if self._cancelar.is_set():
            raise CentradoCancelado()

    # ──────────────────────────────────────────────────────────────────
    def iniciar(self, camara, montura, objetivo_ra_h, objetivo_dec, objeto="",
                conf=None, calcular_altitud=None, altura_minima=0.0, resolver=None, turno=None):
        """
        Arranca el centrado en un hilo propio. `resolver(ruta_fits)` permite
        inyectar otro resolvedor (pruebas); por defecto ASTAP. Con `turno` (de nuevo_goto)
        lanza TurnoCaducado si ya hay otro GoTo o se ha cancelado.
        """
        conf = conf or leer_config()
        with self._lock:
            if turno is not None and turno != self._turno:
                raise TurnoCaducado(_("Centrado cancelado por el usuario"))
            if self.en_curso:
                raise RuntimeError(_("Ya hay un centrado en curso"))
            if camara.ocupado:
                raise RuntimeError(_("La cámara está ocupada con otra captura"))
            self._reiniciar()
            self._cancelar.clear()
            self.previo = None
            self.omitido = None
            self.en_curso = True
            self.max_vueltas = conf["max_vueltas"]
            self.tolerancia = conf["tolerancia_arcmin"]
            self.objetivo = (float(objetivo_ra_h), float(objetivo_dec))
            self.objeto = objeto
            self.mensaje = _("Iniciando centrado...")

        hilo = threading.Thread(
            target=self._ejecutar, name="centrado", daemon=True,
            args=(camara, montura, conf, calcular_altitud, altura_minima,
                  resolver or (lambda ruta: resolver_con_astap(ruta, conf["ruta_astap"]))))
        hilo.start()
        return hilo

    def _ejecutar(self, camara, montura, conf, calcular_altitud, altura_minima, resolver):
        objetivo = SkyCoord(ra=self.objetivo[0] * u.hourangle, dec=self.objetivo[1] * u.deg)
        resultado, detalle = "error", ""
        con_sync = False     # la última corrección fue Sync + GoTo (y la montura aplicó el Sync)
        try:
            for vuelta in range(1, conf["max_vueltas"] + 1):
                with self._lock:
                    self.vuelta = vuelta
                self._comprobar_cancelacion()

                # 1) Foto corta
                self._msg(_("Vuelta {vuelta}/{max}: exponiendo {s} s", vuelta=vuelta, max=conf['max_vueltas'], s=round(conf['exposicion'])), paso="foto")
                if self.antes_de_foto:
                    try:
                        self.antes_de_foto()
                    except Exception as e:
                        log.warning("Vigilante del seguimiento en el centrado: %s", e)
                    self._comprobar_cancelacion()     # el vigilante puede haber esperado a la montura un buen rato
                frame, sensor_type = camara.ejecutar(
                    lambda cam: (capturar_frame_con_pixel(cam, conf["exposicion"], conf["binning"],
                                                          descripcion=_("Centrado {vuelta}/{max}", vuelta=vuelta, max=conf['max_vueltas']),
                                                          ganancia=ganancia_configurada()),
                                 getattr(cam, "SensorType", None)),
                    timeout=conf["exposicion"] + 90)
                self._guardar_fits(frame, objetivo, conf)
                self._guardar_preview(frame, sensor_type, vuelta)
                self._comprobar_cancelacion()

                # 2) Resolver
                self._msg(_("Vuelta {vuelta}/{max}: resolviendo la imagen (plate solving con ASTAP)", vuelta=vuelta, max=conf['max_vueltas']), paso="resolver")
                solucion = resolver(RUTA_FITS_CENTRADO)
                self._comprobar_cancelacion()     # cancelado mientras resolvía: ni anunciar «centrado»
                if solucion is None:
                    self.sin_resolver = True
                    resultado, detalle = "error", _("No se pudo resolver la imagen en la vuelta {vuelta}", vuelta=vuelta)
                    return
                ra_deg, dec_deg = solucion
                real = SkyCoord(ra=ra_deg * u.deg, dec=dec_deg * u.deg)

                if calcular_altitud is not None:
                    if calcular_altitud(ra_deg / 15.0, dec_deg) < float(altura_minima):
                        resultado, detalle = "error", _("El telescopio apunta por debajo de la altura mínima; centrado cancelado")
                        return

                # 3) Medir el error
                error = float(objetivo.separation(real).arcmin)
                with self._lock:
                    self.errores.append(round(error, 2))
                self._msg(_("Vuelta {vuelta}/{max}: el telescopio está a {error}' del objetivo", vuelta=vuelta, max=conf['max_vueltas'], error=fmt_num(error, 1)), paso="medir")

                if error <= conf["tolerancia_arcmin"]:
                    resultado, detalle = "centrado", ngettext("Centrado a {error}' del objetivo en {n} vuelta", "Centrado a {error}' del objetivo en {n} vueltas", vuelta, error=fmt_num(error, 1))
                    return
                if vuelta > 1 and error > 0.8 * self.errores[-2]:
                    # Si la vuelta anterior corrigió con Sync, puede que la app de la montura
                    # mezclara la muestra con su modelo de alineación en vez de aplicarla
                    # (visto con SynScan Pro el 29-oct-2026: 23,2' -> 19,2' tras una alineación
                    # de 6 puntos). Antes de rendirse se prueba un desplazamiento relativo.
                    if not con_sync or vuelta == conf["max_vueltas"]:
                        resultado, detalle = "sin_mejora", _("Se queda a {error}' (antes {antes}'): la montura no mejora, probablemente por holgura",
                                                              error=fmt_num(error, 1), antes=fmt_num(self.errores[-2], 1))
                        return
                    log.warning("La corrección con Sync no ha mejorado (%.1f' -> %.1f'): se prueba un desplazamiento relativo",
                                self.errores[-2], error)
                if vuelta == conf["max_vueltas"]:
                    resultado, detalle = "fuera_tolerancia", _("Se queda a {error}' tras {vuelta} vueltas (tolerancia {tol}')", error=fmt_num(error, 1),
                                                                vuelta=vuelta, tol=fmt_num(conf['tolerancia_arcmin'], 1))
                    return

                # 4) Corregir
                self._comprobar_cancelacion()
                self._msg(_("Vuelta {vuelta}/{max}: moviendo la montura para corregir {error}'", vuelta=vuelta, max=conf['max_vueltas'], error=fmt_num(error, 1)), paso="corregir")
                con_sync = self._corregir(montura, objetivo, real, sincronizar=(vuelta == 1 and conf["sync_primera_vuelta"]),
                                          asentamiento=conf["asentamiento_s"],
                                          rotulo=_("Vuelta {vuelta}/{max}", vuelta=vuelta, max=conf['max_vueltas']))

        except CentradoCancelado:
            resultado, detalle = "cancelado", _("Centrado cancelado por el usuario")
        except CapturaCancelada:
            resultado, detalle = "cancelado", _("Centrado cancelado por el usuario")
        except ErrorHardware as e:
            resultado, detalle = "error", _("Error de hardware: {e}", e=e)
        except Exception as e:
            log.exception("Error en el centrado")
            resultado, detalle = "error", _("Error inesperado: {e}", e=e)
        finally:
            with self._lock:
                self.resultado = resultado
                self.detalle = detalle
                self.mensaje = detalle
                self.en_curso = False
                self.terminado = True
            log.info("Centrado terminado: %s (%s) errores=%s", resultado, detalle, self.errores)
            try:
                import voz
                import humor
                voz.decir(detalle.replace("'", " " + _("minutos de arco")))
                if resultado == "centrado":
                    humor.decir("centrado_ok")
                elif resultado == "error":
                    humor.decir("centrado_fallo")
            except Exception:
                pass

    def _guardar_fits(self, frame, objetivo, conf):
        os.makedirs(os.path.dirname(RUTA_FITS_CENTRADO), exist_ok=True)
        datos, px, py = frame
        hdu = fits.PrimaryHDU(np.asarray(datos, dtype=np.uint16))
        hdu.header["BZERO"] = 32768
        hdu.header["BSCALE"] = 1
        # Pistas para ASTAP: escala de placa y posición aproximada (sin ellas no resuelve)
        pistas_platesolve(hdu.header, conf["focal"], px, py, conf["binning"],
                          ra_h=objetivo.ra.hour, dec_deg=objetivo.dec.deg)
        hdu.writeto(RUTA_FITS_CENTRADO, overwrite=True)

    def _guardar_preview(self, frame, sensor_type, vuelta):
        """JPG pequeño de la foto del centrado para la pantalla GoTo. Nunca interrumpe el centrado."""
        try:
            import cv2
            datos = np.asarray(frame[0])
            patron = {2: "RGGB", 3: "CMYG", 4: "CMYG2", 5: "LRGB"}.get(sensor_type)
            if datos.ndim == 2 and patron:
                from AutoStrechSTF import miniatura_cfa_rgb
                mini = miniatura_cfa_rgb(datos, patron, ancho=600)
                mini = cv2.cvtColor(mini, cv2.COLOR_RGB2BGR)
            else:
                # Cámara mono (o ya en color): reducir y estirar por percentiles
                if datos.ndim == 3:
                    datos = datos.mean(axis=2)
                d = datos.astype(np.float32)
                alto = max(1, int(d.shape[0] * 600 / d.shape[1]))
                d = cv2.resize(d, (600, alto), interpolation=cv2.INTER_AREA)
                lo, hi = np.percentile(d, (0.5, 99.7))
                mini = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
                mini = (np.sqrt(mini) * 255).astype(np.uint8)
            os.makedirs(os.path.dirname(RUTA_PREVIEW_CENTRADO), exist_ok=True)
            cv2.imwrite(RUTA_PREVIEW_CENTRADO, mini, [cv2.IMWRITE_JPEG_QUALITY, 82])
            with self._lock:
                self.imagen_version += 1
                self.imagen = {"version": self.imagen_version, "hora": time.strftime("%H:%M:%S"), "vuelta": vuelta}
        except Exception as e:
            log.warning("No se pudo generar la vista previa del centrado: %s", e)

    def _corregir(self, montura, objetivo, real, sincronizar, asentamiento, rotulo=None):
        """Mueve la montura hacia el objetivo. Devuelve True si la corrección fue con Sync
        (y la montura lo aplicó), False si fue un desplazamiento relativo."""
        # Error en el cielo: hacia dónde hay que mover (objetivo - real)
        rotulo = rotulo or _("Corrección")
        d_ra = (objetivo.ra.deg - real.ra.deg + 180.0) % 360.0 - 180.0   # grados, con envoltura
        d_dec = objetivo.dec.deg - real.dec.deg
        error = float(objetivo.separation(real).arcmin)

        def _relativo(tel):
            # Desplazamiento relativo sobre lo que la montura cree que apunta
            return ((tel.RightAscension + d_ra / 15.0) % 24.0,
                    max(-90.0, min(90.0, tel.Declination + d_dec)))

        def _mover(tel):
            # Pudo cancelarse mientras esperaba su turno en el hilo de la montura (p. ej. detrás de
            # un GoTo nuevo): ni Sync ni movimiento
            self._comprobar_cancelacion()
            con_sync = False
            if sincronizar:
                # real y objetivo son J2000 (plate solving / catálogo): a sistema de la montura
                ra_s, dec_s = coordenadas.a_montura(real.ra.hour, real.dec.deg)
                tel.SyncToCoordinates(ra_s, dec_s)
                time.sleep(0.5)
                # Comprobar que la montura se ha quedado con la posición nueva: SynScan Pro
                # puede dejar la muestra pendiente de confirmar en su ventana del mini PC
                residuo = float(SkyCoord(ra=tel.RightAscension * u.hourangle, dec=tel.Declination * u.deg).separation(
                    SkyCoord(ra=ra_s * u.hourangle, dec=dec_s * u.deg)).arcmin)
                if residuo > max(1.0, 0.2 * error):
                    log.warning("Sync no aplicado: tras el Sync la montura sigue a %.1f' de la posición enviada "
                                "(error %.1f'); se corrige con un desplazamiento relativo", residuo, error)
                    ra_dest, dec_dest = _relativo(tel)
                else:
                    log.info("Sync aplicado: la montura queda a %.2f' de la posición enviada", residuo)
                    ra_dest, dec_dest = coordenadas.a_montura(objetivo.ra.hour, objetivo.dec.deg)
                    con_sync = True
            else:
                ra_dest, dec_dest = _relativo(tel)
            tel.Tracking = True
            if getattr(tel, "CanSlewAsync", False):
                tel.SlewToCoordinatesAsync(ra_dest, dec_dest)
            else:
                tel.SlewToCoordinates(ra_dest, dec_dest)
            # Esperar a que termine el movimiento (máx. 120 s)
            inicio = time.time()
            time.sleep(0.5)
            while tel.Slewing:
                if time.time() - inicio > 120:
                    raise ErrorHardware(_("La montura no terminó el movimiento en {s} s", s=120))
                if self._cancelar.is_set():
                    try:
                        tel.AbortSlew()
                    except Exception:
                        pass
                    raise CentradoCancelado()
                time.sleep(0.5)
            return con_sync

        con_sync = montura.ejecutar(_mover, timeout=150)
        if asentamiento > 0:
            self._msg(_("{rotulo}: esperando {s} s a que se asiente la montura", rotulo=rotulo, s=round(asentamiento)), paso="asentar")
            fin = time.time() + asentamiento
            while time.time() < fin:
                self._comprobar_cancelacion()
                time.sleep(min(0.5, max(0.0, fin - time.time())))
        return con_sync


trabajo_centrado = TrabajoCentrado()
