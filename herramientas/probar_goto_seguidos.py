# herramientas/probar_goto_seguidos.py
#
# Prueba de varios GoTo seguidos por la ruta /goto de verdad, con una montura y una cámara
# falsas y sin ASTAP. Repite lo que pasó en el campo el 24-dic-2026: GoTo a M31, y otro a M33
# mientras el de M31 esperaba a que se asentara la montura. El centrado de M31 arrancaba igual
# y devolvía el telescopio a M31. Casos:
#
#   - GoTo a M33 con M31 en la espera previa al centrado: el telescopio se queda en M33.
#   - GoTo a M33 con el centrado de M31 ya en marcha (resolviendo la foto): lo mismo.
#   - «Cancelar centrado» durante la espera previa: no arranca ningún centrado.
#   - Una corrección cancelada mientras hacía cola detrás de otro GoTo no mueve la montura.
#
#   python herramientas\probar_goto_seguidos.py
#
# Sale con código 0 si todo pasa y 1 si no. Tarda alrededor de un minuto.

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from probar_servidor import preparar_copia              # noqa: E402

M31 = (0.7123, 41.269)
M33 = (1.5641, 30.660)
FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def cerca(a, b):
    return abs(a[0] - b[0]) < 0.02 and abs(a[1] - b[1]) < 0.2


class MonturaFalsa:
    """Llega exacta a donde le piden, `DURACION` segundos después; apunta cada GoTo."""
    DURACION = 4.0
    CanSlewAsync = True
    AtPark = False
    Connected = True

    def __init__(self):
        self.Tracking = True
        self.RightAscension, self.Declination = 5.0, 10.0
        self.destinos = []
        self._destino, self._llega = None, 0.0

    @property
    def Slewing(self):
        if self._destino and time.time() >= self._llega:
            self.RightAscension, self.Declination = self._destino
            self._destino = None
        return self._destino is not None

    def SlewToCoordinatesAsync(self, ra, dec):
        self.destinos.append((ra, dec))
        self._destino, self._llega = (ra, dec), time.time() + self.DURACION

    def AbortSlew(self):
        self._destino = None

    def SyncToCoordinates(self, ra, dec):
        self.RightAscension, self.Declination = ra, dec


def esperar(condicion, segundos):
    fin = time.time() + segundos
    while time.time() < fin:
        if condicion():
            return True
        time.sleep(0.05)
    return False


def main():
    copia = preparar_copia()
    os.chdir(copia)
    sys.path.insert(0, copia)
    import ScopePower as sp
    import centrado
    import coordenadas
    from hardware import CapturaCancelada, estado_captura

    coordenadas._sistema = "J2000"
    trabajo = centrado.trabajo_centrado
    tel = MonturaFalsa()
    sp.montura._dispositivo = tel          # los hilos y las colas son los de verdad
    sp.camara._dispositivo = object()
    sp.es_de_dia = lambda *a, **k: False
    sp.calcular_altitud = lambda *a, **k: 60.0
    sp.asentamiento_montura = lambda *a, **k: 2.0
    sp.voz.decir = sp.humor.decir = lambda *a, **k: None
    # Como el vigilante del seguimiento: con la montura en movimiento, la foto espera a que llegue.
    # El 24-dic la foto «de M31» se hizo así ya en M33, y de ahí la vuelta a M31
    trabajo.antes_de_foto = lambda: esperar(lambda: not sp.montura.ejecutar(lambda t: t.Slewing), 30)
    trabajo._guardar_fits = trabajo._guardar_preview = lambda *a, **k: None
    conf = centrado.leer_config()
    conf.update(exposicion=1.0, asentamiento_s=0.5, centrar_tras_goto=True, sync_primera_vuelta=True)
    centrado.leer_config = lambda: dict(conf)
    resolver_s = [0.2]

    def foto(cam, exposicion, *a, **k):
        estado_captura.empezar(exposicion)
        try:
            if estado_captura.cancelar.wait(exposicion):
                raise CapturaCancelada()
        finally:
            estado_captura.terminar()
        return None, 3.76, 3.76

    def resolver(*a, **k):
        apunta = (tel.RightAscension * 15.0, tel.Declination)
        time.sleep(resolver_s[0])
        return apunta

    centrado.capturar_frame_con_pixel = foto
    centrado.resolver_con_astap = resolver

    cliente = sp.app.test_client()
    with cliente.session_transaction() as sesion:
        sesion["usuario"] = "prueba"

    def goto(nombre, donde):
        r = cliente.post("/goto", data={"objeto": nombre, "ra": donde[0], "dec": donde[1]}).get_json() or {}
        if "message" not in r:
            comprobar(False, f"GoTo a {nombre} aceptado: {r}")

    def acaba_centrado(nombre):
        return esperar(lambda: trabajo.terminado and trabajo.objeto == nombre and trabajo.resultado == "centrado", 25)

    def se_queda_en_m33():
        comprobar(acaba_centrado("M33"), f"M33 acaba centrado (estado: {trabajo.objeto} {trabajo.resultado} {trabajo.omitido})")
        time.sleep(3)
        hasta = max(i for i, d in enumerate(tel.destinos) if cerca(d, M33))
        comprobar(not any(cerca(d, M31) for d in tel.destinos[tel.destinos.index(
            next(d for d in tel.destinos if cerca(d, M33))):]), f"ningún GoTo a M31 después del de M33 ({len(tel.destinos)} en total)")
        comprobar(hasta >= 0 and not tel.Slewing and cerca((tel.RightAscension, tel.Declination), M33), "el telescopio está en M33")

    print("GoTo a M33 mientras M31 espera a que se asiente la montura (24-dic-2026)")
    goto("M31", M31)
    comprobar(esperar(lambda: trabajo.previo and trabajo.previo["hasta"], 15), "M31 está en la espera previa al centrado")
    goto("M33", M33)
    se_queda_en_m33()

    print("GoTo a M33 con el centrado de M31 en marcha")
    tel.destinos.clear()
    resolver_s[0] = 6.0
    goto("M31", M31)
    comprobar(esperar(lambda: trabajo.en_curso and trabajo.objeto == "M31" and trabajo.paso == "resolver", 20),
              "el centrado de M31 está resolviendo la foto")
    goto("M33", M33)
    resolver_s[0] = 0.2
    se_queda_en_m33()

    print("Cancelar durante la espera previa")
    tel.destinos.clear()
    goto("M31", M31)
    comprobar(esperar(lambda: trabajo.previo and trabajo.previo["hasta"], 15), "M31 está en la espera previa al centrado")
    cliente.post("/centrado/cancelar")
    e = cliente.get("/centrado/estado").get_json()
    comprobar(e["previo"] is None and e["omitido"], "la pantalla dice que se ha cancelado")
    time.sleep(4)
    comprobar(not trabajo.en_curso and trabajo.objeto != "M31", "el centrado no arranca")
    comprobar(len(tel.destinos) == 1, "la montura no se mueve más")

    print("Corrección cancelada mientras esperaba en la cola de la montura")
    tel.destinos.clear()
    from astropy.coordinates import SkyCoord
    esperar(lambda: not tel.Slewing, 10)
    trabajo._cancelar.set()
    try:
        trabajo._corregir(sp.montura, SkyCoord(M31[0] * 15, M31[1], unit="deg"), SkyCoord(M33[0] * 15, M33[1], unit="deg"),
                          sincronizar=True, asentamiento=0)
        comprobar(False, "la corrección se corta")
    except Exception as e:
        comprobar(isinstance(e, centrado.CentradoCancelado), f"la corrección se corta como cancelada, no como error de la montura ({type(e).__name__})")
    comprobar(not tel.destinos, "ni Sync ni movimiento")

    print()
    print(f"❌ {len(FALLOS)} comprobaciones fallidas" if FALLOS else "✅ Todo bien")
    sys.stdout.flush()
    os._exit(1 if FALLOS else 0)       # los hilos de ScopePower siguen vivos


if __name__ == "__main__":
    main()
