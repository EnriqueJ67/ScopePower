# enfocador.py
#
# El enfocador motorizado (dic-2026: ToupTek GS-AAF en el tubo guía GS/FS de ToupTek, con
# driver ASCOM). Se maneja como la montura y la cámara: un TrabajadorCOM (hardware.py) es el
# único hilo que toca el objeto COM, y aquí solo están la configuración, las órdenes de mover
# y un enfocador simulado para probar sin equipo.
#
# Lo que se usa del interfaz ASCOM IFocuser: Absolute, MaxStep, Position, IsMoving, Move(),
# Halt(), Temperature, TempComp. Solo enfocadores absolutos (el AAF lo es): con uno relativo
# la curva en V no sabría volver a una posición.
#
# El simulador (driver «SIMULADO» en [Enfocador]) se mueve a una velocidad fija, tiene holgura
# como un piñón-cremallera de verdad y una temperatura que baja despacio. probar_autoenfoque.py
# lo usa con una óptica falsa para comprobar la curva en V y la Bahtinov.
import configparser
import logging
import threading
import time

from idioma import _

log = logging.getLogger("scopepower.enfocador")

PREFIJO_SIMULADO = "SIMULADO"     # driver del simulador de ScopePower (sin ASCOM)

# Valores por defecto de [Enfocador]. El GS-AAF da 0,0225° por paso (motor con reductora
# 100:1): cuántos pasos mide la zona de foco no se sabe hasta probarlo en el tubo.
POR_DEFECTO = {
    "driver": "",               # vacío = sin enfocador
    "paso_curva": 100,          # pasos entre dos puntos de la curva en V
    "puntos_curva": 9,          # puntos de la curva (la mitad a cada lado del foco de partida)
    "holgura": 0,               # holgura (backlash) del enfocador, en pasos
    "asentamiento_s": 1.0,      # espera tras moverlo, para que el tubo deje de vibrar
    "segundos_punto": 3.0,      # tiempo midiendo en cada punto (de día: varios fotogramas por el seeing)
    "fotogramas_punto": 3,      # y al menos estos fotogramas buenos
    "calibrado": "",            # fecha de la última calibración (autoenfoque.py); vacío = sin calibrar
}

ESPERA_MOVER_S = 120.0          # un movimiento que no acaba en este tiempo es un fallo


def leer_config(ruta="config.ini"):
    """[Enfocador] de config.ini, con los valores por defecto donde falte algo."""
    cfg = configparser.ConfigParser(strict=False)
    cfg.read(ruta)
    sec = cfg["Enfocador"] if "Enfocador" in cfg else {}
    salida = dict(POR_DEFECTO)
    for clave, defecto in POR_DEFECTO.items():
        bruto = str(sec.get(clave, "")).strip()
        if not bruto:
            continue
        try:
            salida[clave] = type(defecto)(float(bruto)) if not isinstance(defecto, str) else bruto
        except ValueError:
            log.warning("[Enfocador] %s = %r no es válido; se usa %r", clave, bruto, defecto)
    salida["paso_curva"] = max(1, int(salida["paso_curva"]))
    salida["puntos_curva"] = max(5, int(salida["puntos_curva"]))
    salida["holgura"] = max(0, int(salida["holgura"]))
    salida["fotogramas_punto"] = max(1, int(salida["fotogramas_punto"]))
    return salida


def configurado(ruta="config.ini"):
    return bool(leer_config(ruta)["driver"])


# ─── Órdenes, dentro del hilo del enfocador (TrabajadorCOM.ejecutar) ──────────

def _leer(f, nombre, defecto=None):
    try:
        return getattr(f, nombre)
    except Exception:
        return defecto


def leer_estado(f):
    """Lo que se enseña en la web. Dentro del hilo del enfocador."""
    temperatura = _leer(f, "Temperature")
    try:
        temperatura = round(float(temperatura), 1) if temperatura is not None else None
    except (TypeError, ValueError):
        temperatura = None
    return {"posicion": int(f.Position), "maximo": int(_leer(f, "MaxStep", 0) or 0),
            "moviendo": bool(f.IsMoving), "temperatura": temperatura,
            "absoluto": bool(_leer(f, "Absolute", True))}


def preparar(f):
    """Al conectar: sin compensación de temperatura del driver (el foco lo decide ScopePower)."""
    if not bool(_leer(f, "Absolute", True)):
        raise RuntimeError(_("el enfocador no es absoluto: ScopePower solo maneja enfocadores que saben su posición"))
    try:
        if bool(_leer(f, "TempCompAvailable", False)) and bool(_leer(f, "TempComp", False)):
            f.TempComp = False
    except Exception as e:
        log.info("No se pudo quitar la compensación de temperatura del enfocador: %s", e)


def recortar(posicion, maximo):
    p = max(0, int(round(posicion)))
    return min(p, int(maximo)) if maximo else p


def empezar_movimiento(f, posicion):
    """Manda mover a `posicion` (recortada a 0…MaxStep) sin esperar. Devuelve la posición pedida."""
    destino = recortar(posicion, int(_leer(f, "MaxStep", 0) or 0))
    f.Move(destino)
    return destino


def parar(f):
    try:
        f.Halt()
    except Exception as e:
        log.info("El enfocador no admite Halt: %s", e)


class Enfocador:
    """
    El enfocador para el resto de la app: envuelve un TrabajadorCOM (o cualquier objeto con
    ejecutar(fn, timeout=...)) y espera a que los movimientos acaben fuera de su hilo, sondeando,
    para que «Parar» pueda entrar mientras se mueve.
    """

    def __init__(self, trabajador):
        self.trabajador = trabajador

    def estado(self, timeout=10):
        return self.trabajador.ejecutar(leer_estado, timeout=timeout)

    def mover(self, posicion, cancelar=None, espera_max=ESPERA_MOVER_S):
        """Mueve a `posicion` y espera a que pare. Devuelve la posición final. `cancelar`: threading.Event."""
        destino = self.trabajador.ejecutar(lambda f: empezar_movimiento(f, posicion), timeout=15)
        inicio = time.monotonic()
        while True:
            time.sleep(0.1)
            est = self.estado()
            if not est["moviendo"]:
                return est["posicion"]
            if cancelar is not None and cancelar.is_set():
                self.parar()
                return self.estado()["posicion"]
            if time.monotonic() - inicio > espera_max:
                self.parar()
                raise RuntimeError(_("el enfocador no llegó a {p} en {s} s", p=destino, s=round(espera_max)))

    def parar(self):
        try:
            self.trabajador.ejecutar(parar, timeout=10)
        except Exception as e:
            log.warning("No se pudo parar el enfocador: %s", e)


# ─── Simulador ───────────────────────────────────────────────────────────────

class EnfocadorSimulado:
    """
    Enfocador ASCOM de mentira. `posicion_optica` es dónde está de verdad el tubo: con holgura,
    al cambiar de sentido el motor gira `holgura` pasos sin moverlo. `reloj` se puede cambiar
    por uno acelerado en las pruebas.
    """

    def __init__(self, maximo=20000, inicial=10000, velocidad=2000.0, holgura=0, temperatura=12.0,
                 reloj=time.monotonic):
        self.Connected = False
        self.Absolute = True
        self.MaxStep = int(maximo)
        self.MaxIncrement = int(maximo)
        self.StepSize = 0.0  # desconocido, como en muchos drivers
        self.TempCompAvailable = False
        self.TempComp = False
        self.velocidad = float(velocidad)
        self.holgura = int(holgura)
        self.reloj = reloj
        self._lock = threading.Lock()
        self._pos = float(inicial)      # posición del motor
        self._optica = float(inicial)   # posición del tubo
        self._juego = 0.0               # dónde está el motor dentro de la holgura (0…holgura)
        self._destino = float(inicial)
        self._t = reloj()
        self._t0 = self._t
        self._temperatura0 = float(temperatura)

    def _avanzar(self):
        ahora = self.reloj()
        dt, self._t = ahora - self._t, ahora
        falta = self._destino - self._pos
        if falta == 0:
            return
        d = max(-self.velocidad * dt, min(self.velocidad * dt, falta))
        self._pos += d
        # Holgura: el tubo solo se mueve cuando el piñón ha recorrido todo el juego
        juego = self._juego + d
        if juego > self.holgura:
            self._optica += juego - self.holgura
            juego = float(self.holgura)
        elif juego < 0:
            self._optica += juego
            juego = 0.0
        self._juego = juego

    @property
    def Position(self):
        with self._lock:
            self._avanzar()
            return int(round(self._pos))

    @property
    def IsMoving(self):
        with self._lock:
            self._avanzar()
            return self._pos != self._destino

    @property
    def posicion_optica(self):
        with self._lock:
            self._avanzar()
            return self._optica

    @property
    def Temperature(self):
        # Baja medio grado por hora, como una noche normal
        return self._temperatura0 - 0.5 * (self.reloj() - self._t0) / 3600.0

    def Move(self, posicion):
        with self._lock:
            self._avanzar()
            self._destino = float(recortar(posicion, self.MaxStep))

    def Halt(self):
        with self._lock:
            self._avanzar()
            self._destino = self._pos


_simulado = None


def crear_simulado(driver=PREFIJO_SIMULADO):
    """Fábrica para TrabajadorCOM: el mismo simulador mientras dure la app (no pierde la posición al reconectar)."""
    global _simulado
    if _simulado is None:
        _simulado = EnfocadorSimulado()
    return _simulado
