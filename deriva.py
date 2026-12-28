# deriva.py
#
# Corrección de la deriva lenta del campo durante un apilado largo en el mismo objeto.
#
# Con la montura bien siguiendo, el campo se va moviendo poco a poco: error de puesta en
# estación en una ecuatorial (la estrella se va en Dec, unos segundos de arco por minuto
# con un error de polo de pocos minutos de arco), flexión, un modelo de alineación
# imperfecto en una altacimutal... Los codificadores de la montura no lo ven: creen que
# apuntan siempre al mismo sitio. El apilador sí: alinea cada foto con ASTAP y sabe a qué
# punto del cielo cae el centro de cada una. Sin corregir, el encuadre se va una decena
# de píxeles cada poco, el recorte de los bordes del apilado crece y el objeto se
# descentra a lo largo de la noche.
#
# Medida: de cada foto del bucle se guarda en su cabecera FITS cuánto ha movido la app
# la montura a propósito hasta entonces (dithers y correcciones, medido con los
# codificadores) y cuánto de eso fue corrección de deriva. Cuando el apilador la
# resuelve, la deriva es lo que se ha movido el centro en el cielo respecto a la primera
# foto de la sesión, menos lo que se movió a propósito. Con las medidas de la última
# media hora se ajusta una recta (velocidad de la deriva) y se predice dónde está ahora.
#
# Corrección: cada `cada_min` minutos como poco, si el encuadre se ha ido más de
# `umbral_px`, entre dos fotos se mueve la montura lo contrario con MoveAxis
# (correccion_ejes.py), igual que el dither. Si toca dither en esa misma vuelta, la
# corrección va dentro del dither (se desplaza su punto de partida) y no hay un
# movimiento más. Tras corregir no se vuelve a corregir hasta tener medida una foto
# hecha después, para no corregir dos veces lo mismo mientras ASTAP va por detrás.
#
# Lo que la app quiere es que el centro esté donde estaba en la primera foto más el
# desplazamiento del dither. El dither es aparte: su punto de partida se desplaza con
# cada corrección para que no la tome por un GoTo ajeno ni la deshaga.
#
# La sesión de medida empieza de nuevo (sin medidas ni referencia) al reiniciar el
# apilado y cuando algo ajeno mueve la montura (GoTo, centrado, mosaico, pad): eso no
# es deriva.

import math
import time
import threading
import logging

import astropy.units as u


log = logging.getLogger("scopepower.deriva")

VENTANA_S = 30 * 60.0          # medidas con que se ajusta la recta de la deriva
MEDIDAS_MAXIMAS = 60
MINIMO_RECTA = 3               # medidas para ajustar recta; con menos, la media de las que haya
TRAMO_MINIMO_RECTA_S = 120.0   # y que abarquen al menos esto (si no, la pendiente es ruido)
EXTRAPOLAR_MAXIMO_S = 15 * 60.0   # no se predice más allá de esto desde la última medida
DESVIO_AJENO_ARCSEC = 60.0     # la montura se ha movido más que esto sin nosotros: otra sesión
SALTO_MAXIMO_ARCSEC = 300.0   # 5′ de «deriva» de una foto a la siguiente no es deriva: algo ha movido el campo

# Claves de la cabecera FITS (8 caracteres como mucho)
CLAVE_SESION = "DRVSES"
CLAVE_MANDADO = ("DRVMANE", "DRVMANN")      # ″ este, ″ norte movidos a propósito (codificadores)
CLAVE_CORREGIDO = ("DRVCORE", "DRVCORN")    # de eso, ″ de corrección de deriva
CLAVE_NCORR = "DRVNCOR"                     # correcciones hechas hasta esa foto
CLAVE_TIEMPO = "DRVTIME"                    # mitad de la exposición (s Unix)


def desplazamiento(desde, hasta):
    """(″ este, ″ norte) de `hasta` visto desde `desde` (SkyCoord)."""
    e, n = desde.spherical_offsets_to(hasta)
    return float(e.to_value(u.arcsec)), float(n.to_value(u.arcsec))


def recta(medidas, t):
    """
    Valor predicho en `t` de una serie [(t, e, n), ...]: recta por mínimos cuadrados si hay
    MINIMO_RECTA medidas que abarcan TRAMO_MINIMO_RECTA_S, y si no la media. Devuelve
    (e, n, velocidad) con la velocidad en ″/min (este, norte) o None si no hay recta.
    """
    if not medidas:
        return None
    ts = [m[0] for m in medidas]
    if len(medidas) < MINIMO_RECTA or max(ts) - min(ts) < TRAMO_MINIMO_RECTA_S:
        k = len(medidas)
        return (sum(m[1] for m in medidas) / k, sum(m[2] for m in medidas) / k, None)
    t = min(t, max(ts) + EXTRAPOLAR_MAXIMO_S)
    tm = sum(ts) / len(ts)
    stt = sum((x - tm) ** 2 for x in ts)
    salida, vel = [], []
    for i in (1, 2):
        ym = sum(m[i] for m in medidas) / len(medidas)
        pendiente = sum((m[0] - tm) * (m[i] - ym) for m in medidas) / stt
        salida.append(ym + pendiente * (t - tm))
        vel.append(pendiente * 60.0)
    return salida[0], salida[1], (vel[0], vel[1])


class Deriva:
    """Estado de la medida y la corrección de la deriva (uno por servidor: `estado`)."""

    def __init__(self, reloj=time.time):
        self._lock = threading.Lock()
        self._reloj = reloj
        self.sesion = 0
        self.correcciones_totales = 0
        self._reiniciar_sesion()

    # ── Sesión ────────────────────────────────────────────────────────
    def _reiniciar_sesion(self):
        self.sesion += 1
        self.mandado = (0.0, 0.0)          # ″ (este, norte) movidos a propósito desde el inicio
        self.corregido = (0.0, 0.0)        # de eso, corrección de deriva
        self.n_correcciones = 0
        self.ultima_correccion_t = None
        self.ultima_correccion = None      # (″ este, ″ norte) de la última corrección
        self.ultimo_apuntado = None        # SkyCoord de los codificadores tras nuestro último movimiento
        self.referencia = None             # (centro SkyCoord, mandado, corregido) de la primera foto medida
        self.medidas = []                  # [(t, e, n, n_correcciones)]: deriva propia en ″ (este, norte)
        self.ultimo_error = None           # (″ este, ″ norte): encuadre respecto a donde debería estar

    def reiniciar(self, motivo=""):
        with self._lock:
            hubo = self.referencia is not None or self.n_correcciones
            self._reiniciar_sesion()
        if hubo:
            log.info("Deriva: medida reiniciada%s", f" ({motivo})" if motivo else "")

    # ── Cabecera de cada foto ─────────────────────────────────────────
    def cabecera(self, exposicion=0.0):
        """Claves FITS {clave: (valor, comentario)} para la foto que se acaba de hacer."""
        with self._lock:
            return {
                CLAVE_SESION: (self.sesion, "Sesion de medida de la deriva"),
                CLAVE_MANDADO[0]: (round(self.mandado[0], 2), "Movido a proposito hacia el este (arcsec)"),
                CLAVE_MANDADO[1]: (round(self.mandado[1], 2), "Movido a proposito hacia el norte (arcsec)"),
                CLAVE_CORREGIDO[0]: (round(self.corregido[0], 2), "De ello, correccion de deriva este (arcsec)"),
                CLAVE_CORREGIDO[1]: (round(self.corregido[1], 2), "De ello, correccion de deriva norte (arcsec)"),
                CLAVE_NCORR: (self.n_correcciones, "Correcciones de deriva hasta esta foto"),
                CLAVE_TIEMPO: (round(self._reloj() - max(0.0, float(exposicion or 0)) / 2.0, 1),
                               "Mitad de la exposicion (s Unix)"),
            }

    # ── Medida (hilo del apilador) ────────────────────────────────────
    def medir(self, cabecera, centro):
        """
        Anota la foto resuelta con cabecera FITS `cabecera` cuyo centro cae en el cielo en
        `centro` (SkyCoord). La primera de cada sesión es la referencia. Devuelve la deriva
        medida (″ este, ″ norte) o None si la foto no cuenta (de otra sesión, sin claves).
        """
        try:
            sesion = int(cabecera[CLAVE_SESION])
            mandado = (float(cabecera[CLAVE_MANDADO[0]]), float(cabecera[CLAVE_MANDADO[1]]))
            corregido = (float(cabecera[CLAVE_CORREGIDO[0]]), float(cabecera[CLAVE_CORREGIDO[1]]))
            n_corr = int(cabecera[CLAVE_NCORR])
            t = float(cabecera[CLAVE_TIEMPO])
        except (KeyError, TypeError, ValueError):
            return None
        with self._lock:
            if sesion != self.sesion:
                return None
            if self.referencia is None:
                self.referencia = (centro, mandado, corregido)
                self.medidas = [(t, 0.0, 0.0, n_corr)]
                self.ultimo_error = (0.0, 0.0)
                return (0.0, 0.0)
            c0, m0, k0 = self.referencia
            e, n = desplazamiento(c0, centro)
            d = (e - (mandado[0] - m0[0]), n - (mandado[1] - m0[1]))
            ultima = self.medidas[-1] if self.medidas else (t, 0.0, 0.0)
            salto = math.hypot(d[0] - ultima[1], d[1] - ultima[2])
            if salto > SALTO_MAXIMO_ARCSEC:
                log.warning("Deriva: el centro ha saltado %.0f″ desde la foto anterior sin que la app lo moviera; "
                            "se empieza otra medida", salto)
                self._reiniciar_sesion()
                return None
            self.medidas.append((t, d[0], d[1], n_corr))
            self.medidas = [m for m in self.medidas if m[0] >= t - VENTANA_S][-MEDIDAS_MAXIMAS:]
            # El encuadre de esta foto respecto a donde debería estar (primera foto + dither)
            self.ultimo_error = (d[0] + corregido[0] - k0[0], d[1] + corregido[1] - k0[1])
            return d

    # ── Corrección (hilo del bucle, entre fotos) ──────────────────────
    def _prevision(self, t):
        return recta([m[:3] for m in self.medidas], t)

    def pendiente(self, umbral_arcsec, cada_s, ahora=None):
        """
        (″ este, ″ norte) que hay que mover la montura ahora para devolver el encuadre a su
        sitio, o None si no toca: pocas medidas, aún no hay una foto medida después de la
        última corrección, no ha pasado `cada_s` desde ella o el error no llega al umbral.
        """
        ahora = self._reloj() if ahora is None else ahora
        with self._lock:
            if self.referencia is None or len(self.medidas) < 2:
                return None
            if self.ultima_correccion_t is not None and ahora - self.ultima_correccion_t < cada_s:
                return None
            if self.medidas[-1][3] < self.n_correcciones:
                return None      # la última corrección aún no se ha visto en ninguna foto
            p = self._prevision(ahora)
            if p is None:
                return None
            k0 = self.referencia[2]
            error = (p[0] + self.corregido[0] - k0[0], p[1] + self.corregido[1] - k0[1])
            if math.hypot(*error) < umbral_arcsec:
                return None
            return (-error[0], -error[1])

    def anotar_movimiento(self, movido, correccion=(0.0, 0.0), apuntado=None):
        """
        La app ha movido la montura `movido` (″ este, ″ norte, medido con los codificadores);
        de ello, `correccion` era corrección de deriva. `apuntado`: SkyCoord de los
        codificadores al acabar, para saber luego si algo ajeno la ha movido.
        """
        with self._lock:
            self.mandado = (self.mandado[0] + movido[0], self.mandado[1] + movido[1])
            if correccion and math.hypot(*correccion) > 0:
                self.corregido = (self.corregido[0] + correccion[0], self.corregido[1] + correccion[1])
                self.n_correcciones += 1
                self.correcciones_totales += 1
                self.ultima_correccion_t = self._reloj()
                self.ultima_correccion = tuple(correccion)
            if apuntado is not None:
                self.ultimo_apuntado = apuntado

    def comprobar_apuntado(self, apuntado):
        """
        `apuntado`: dónde dicen los codificadores que apunta la montura antes de una foto.
        Si desde la foto anterior (o desde nuestro último movimiento) se ha ido más de
        DESVIO_AJENO_ARCSEC, algo ajeno la ha movido: se empieza otra sesión de medida. Se
        compara con la última lectura y no con la del principio, para que lo poco que vagan
        los codificadores siguiendo el cielo no se acumule. Devuelve True si se reinició.
        """
        with self._lock:
            anterior, self.ultimo_apuntado = self.ultimo_apuntado, apuntado
            if anterior is None:
                return False
            desvio = float(anterior.separation(apuntado).arcsec)
        if desvio > DESVIO_AJENO_ARCSEC:
            self.reiniciar(f"la montura se ha movido {desvio:.0f}″ fuera del apilado")
            with self._lock:
                self.ultimo_apuntado = apuntado
            return True
        return False

    def encuadre(self, apuntado):
        """
        SkyCoord del centro de la primera foto resuelta de la sesión: el encuadre real del apilado,
        medido en el cielo y no con los codificadores. None si aún no hay ninguna o si la montura
        (`apuntado`, según sus codificadores) ya no está donde se hizo la última foto.
        """
        with self._lock:
            if self.referencia is None:
                return None
            if (self.ultimo_apuntado is not None
                    and float(self.ultimo_apuntado.separation(apuntado).arcsec) > DESVIO_AJENO_ARCSEC):
                return None
            return self.referencia[0].icrs

    # ── Estado para la web ────────────────────────────────────────────
    def estado(self, escala_arcsec_px=None):
        with self._lock:
            p = self._prevision(self._reloj()) if self.medidas else None
            vel = p[2] if p else None
            esc = escala_arcsec_px or None

            def px(v):
                return round(v / esc, 1) if esc else None

            return {
                "medidas": len(self.medidas),
                "referencia": self.referencia is not None,
                "velocidad_arcsec_min": ([round(vel[0], 2), round(vel[1], 2)] if vel else None),
                "velocidad_px_min": ([px(vel[0]), px(vel[1])] if vel and esc else None),
                "error_px": ([px(self.ultimo_error[0]), px(self.ultimo_error[1])]
                             if self.ultimo_error and esc else None),
                "error_arcsec": ([round(self.ultimo_error[0], 1), round(self.ultimo_error[1], 1)]
                                 if self.ultimo_error else None),
                "correcciones": self.n_correcciones,
                "correcciones_totales": self.correcciones_totales,
                "ultima_correccion": (time.strftime("%H:%M:%S", time.localtime(self.ultima_correccion_t))
                                      if self.ultima_correccion_t else ""),
                "ultima_correccion_px": ([px(self.ultima_correccion[0]), px(self.ultima_correccion[1])]
                                         if self.ultima_correccion and esc else None),
            }


estado = Deriva()
