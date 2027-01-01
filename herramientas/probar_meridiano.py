# herramientas/probar_meridiano.py
#
# Prueba sintética del volteo de meridiano de una alemana (meridiano.py) sin equipo:
#   - la decisión antes de cada foto (esperar, voltear, nada) con márgenes y exposiciones;
#   - el volteo con una montura alemana falsa: una que voltea sola con el GoTo, otra que solo
#     voltea si se le escribe SideOfPier, y otra que no puede (error, sin seguir exponiendo);
#   - el bucle del apilado: espera sin exponer, voltea una vez y se pausa si el volteo falla;
#   - los signos de MoveAxis por lado del pilar (correccion_ejes.clave_signos);
#   - que el apilado alinea una foto girada 180° (los WCS de antes y después del volteo).
#
#   python herramientas\probar_meridiano.py
#
# Sale con código 0 si todo pasa y 1 si no.

import os
import sys
import time
import tempfile
import threading

import numpy as np
from astropy.wcs import WCS

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.chdir(RAIZ)
sys.path.insert(0, RAIZ)

import meridiano                                   # noqa: E402
import correccion_ejes as ce                        # noqa: E402
from bucle_captura import BucleCaptura              # noqa: E402

FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


CONF = {"activado": "auto", "minutos_tras_meridiano": 5.0, "recentrar": True}


# ─────────────────────────────────────────────────────────────────────────────
def prueba_decision():
    print("Decisión antes de cada foto")
    m = 1.0 / 60.0
    comprobar(meridiano.wrap12(23.5) == -0.5 and meridiano.wrap12(-13.0) == 11.0 and meridiano.wrap12(12.0) == 12.0,
              "el ángulo horario se lleva a (−12, 12] h")
    comprobar(meridiano.decidir(-2.0, 1, 300, CONF) == meridiano.NADA, "dos horas antes del meridiano: se expone")
    comprobar(meridiano.decidir(-2 * m, 1, 600, CONF) == meridiano.ESPERAR,
              "a 2 min del meridiano una foto de 10 min acabaría pasado el margen (5 min): se espera")
    comprobar(meridiano.decidir(-2 * m, 1, 60, CONF) == meridiano.NADA,
              "a 2 min del meridiano una foto de 1 min acaba antes del margen: se expone")
    comprobar(meridiano.decidir(6 * m, 1, 60, CONF) == meridiano.VOLTEAR, "pasado el margen con el tubo al oeste: se voltea")
    comprobar(meridiano.decidir(6 * m, 0, 60, CONF) == meridiano.NADA, "ya al este del pilar: nada")
    comprobar(meridiano.decidir(2.0, 0, 600, CONF) == meridiano.NADA, "tras el volteo, al oeste del meridiano: nada")
    comprobar(meridiano.decidir(6 * m, None, 60, CONF) == meridiano.VOLTEAR, "sin SideOfPier: se voltea una vez...")
    comprobar(meridiano.decidir(6 * m, None, 60, CONF, volteado=True) == meridiano.NADA, "...y no se repite")
    comprobar(meridiano.decidir(8.0, 1, 60, CONF) == meridiano.NADA, "por debajo del polo (|HA| > 6 h): nada")
    comprobar(abs(meridiano.minutos_para_voltear(0.0, CONF) - 5.0) < 1e-9, "minutos hasta el volteo en el meridiano = margen")
    comprobar(meridiano.aplica(CONF, "ecuatorial_alemana") and not meridiano.aplica(CONF, "altacimutal")
              and not meridiano.aplica(CONF, "ecuatorial") and not meridiano.aplica(CONF, None),
              "en auto solo vigila una alemana")
    comprobar(meridiano.aplica(dict(CONF, activado="true"), "altacimutal")
              and not meridiano.aplica(dict(CONF, activado="false"), "ecuatorial_alemana"),
              "true/false fuerzan o apagan")
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "config.ini")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("[Meridiano]\nactivado = cosa\nminutos_tras_meridiano = 500\nrecentrar = false\n")
        c = meridiano.leer_config(ruta)
        comprobar(c == {"activado": "auto", "minutos_tras_meridiano": 60.0, "recentrar": False,
                       "si_falla_recentrado": "pausar"},
                  "config.ini: valores raros se llevan a algo seguro")
        comprobar(meridiano.leer_config(os.path.join(d, "no_existe.ini"))["minutos_tras_meridiano"] == 5.0,
                  "sin [Meridiano]: margen de 5 min")


# ─────────────────────────────────────────────────────────────────────────────
class AlemanaFalsa:
    """Montura alemana falsa: el GoTo elige lado por el ángulo horario del destino (con un
    margen propio del driver), SideOfPier se puede escribir si `puede_fijar_lado`."""

    def __init__(self, ha_h, lado=1, margen_driver_h=0.0, puede_fijar_lado=True, nunca_voltea=False):
        self.ha_h = ha_h
        self._lado = lado
        self.margen_driver_h = margen_driver_h
        self.CanSetPierSide = puede_fijar_lado
        self.nunca_voltea = nunca_voltea
        self.Tracking = False
        self.Slewing = False
        self.gotos = []
        self.escrituras_lado = 0

    @property
    def SideOfPier(self):
        return self._lado

    @SideOfPier.setter
    def SideOfPier(self, valor):
        self.escrituras_lado += 1
        if not self.nunca_voltea:
            self._lado = int(valor)

    def SlewToCoordinatesAsync(self, ra_h, dec):
        self.gotos.append((ra_h, dec))
        if not self.nunca_voltea and self.ha_h > self.margen_driver_h:
            self._lado = 0

    def AbortSlew(self):
        pass


def prueba_volteo():
    print("Volteo con una alemana falsa")
    dormir = lambda s: None     # noqa: E731
    tel = AlemanaFalsa(ha_h=0.1)
    r = meridiano.voltear(tel, 5.5, 22.0, dormir=dormir)
    comprobar(r == {"antes": 1, "despues": 0, "forzado": False} and tel.gotos == [(5.5, 22.0)] and tel.Tracking,
              "el GoTo al mismo sitio la voltea (y deja el seguimiento encendido)")

    tel = AlemanaFalsa(ha_h=0.1, margen_driver_h=0.5)
    r = meridiano.voltear(tel, 5.5, 22.0, dormir=dormir)
    comprobar(r["forzado"] and r["despues"] == 0 and tel.escrituras_lado == 1,
              "un driver con su propio margen no voltea con el GoTo: se fuerza escribiendo SideOfPier")

    tel = AlemanaFalsa(ha_h=0.1, margen_driver_h=0.5, puede_fijar_lado=False)
    try:
        meridiano.voltear(tel, 5.5, 22.0, dormir=dormir)
        comprobar(False, "sin CanSetPierSide y sin voltear: error")
    except meridiano.ErrorVolteo:
        comprobar(True, "sin CanSetPierSide y sin voltear: error")

    tel = AlemanaFalsa(ha_h=0.1, nunca_voltea=True)
    try:
        meridiano.voltear(tel, 5.5, 22.0, dormir=dormir)
        comprobar(False, "si ni escribiendo SideOfPier cambia de lado: error")
    except meridiano.ErrorVolteo:
        comprobar(True, "si ni escribiendo SideOfPier cambia de lado: error")


# ─────────────────────────────────────────────────────────────────────────────
class CamaraLibre:
    ocupado = False


def _bucle_con(meridiano_fn, fotos=3, espera_max=8.0):
    capturas = []
    bucle = BucleCaptura(capturar=lambda dark: capturas.append(time.time()) or {"ok": True, "mensaje": "foto"},
                         camara=CamaraLibre(), meridiano=meridiano_fn)
    bucle._parar.wait = lambda s: time.sleep(min(s, 0.01))      # sin esperas reales
    bucle.iniciar()
    t0 = time.time()
    while len(capturas) < fotos and bucle.activo and not bucle.pausado and time.time() - t0 < espera_max:
        time.sleep(0.01)
    bucle.detener()
    bucle.esperar_fin(5)
    return bucle, capturas


def prueba_bucle():
    print("Bucle del apilado")
    # Secuencia: dos fotos normales, luego toca esperar dos veces, voltear, y seguir
    guion = ["nada", "nada", "esperar", "esperar", "voltear"]
    llamadas = []
    lock = threading.Lock()

    def fn():
        with lock:
            n = len(llamadas)
            llamadas.append(n)
        accion = guion[n] if n < len(guion) else "nada"
        if accion == "voltear":
            return {"accion": "volteado", "mensaje": "Volteo de meridiano hecho"}
        return {"accion": accion, "mensaje": "volteo de meridiano en 3 min", "aviso": "volteo de meridiano en 3 min"}

    bucle, capturas = _bucle_con(fn, fotos=4)
    e = bucle.estado()
    comprobar(len(capturas) >= 4 and e["volteos"] == 1, "espera sin exponer, voltea una vez y sigue apilando")
    comprobar(len(llamadas) >= len(guion) + 2, "se mira el meridiano antes de cada foto")

    bucle, capturas = _bucle_con(lambda: {"accion": "error", "mensaje": "la montura no voltea"}, fotos=1, espera_max=2.0)
    comprobar(not capturas and bucle.pausado and "no voltea" in bucle.motivo_pausa,
              "si el volteo falla el apilado se pausa sin exponer")

    def revienta():
        raise RuntimeError("fallo raro")
    bucle, capturas = _bucle_con(revienta, fotos=1, espera_max=2.0)
    comprobar(not capturas and bucle.pausado, "una excepción en el meridiano también pausa (mejor que chocar)")

    bucle, capturas = _bucle_con(None, fotos=2)
    comprobar(len(capturas) >= 2 and bucle.estado()["volteos"] == 0, "sin vigilante de meridiano el bucle va como antes")


# ─────────────────────────────────────────────────────────────────────────────
def prueba_recentrado_pendiente():
    print("Recentrado pendiente si no resuelve tras el volteo (31-dic-2026: un pino tapaba M 78)")
    reloj = [1000.0]
    p = meridiano.RecentradoPendiente(reloj=lambda: reloj[0])
    comprobar(not p.pendiente() and p.segundos_para_reintentar() is None, "sin fallo no hay nada pendiente")
    p.marcar("M 78", "M 78", 7)
    comprobar(p.pendiente() and p.segundos_para_reintentar() == p.REINTENTO_S,
              "si no resuelve queda pendiente y el reintento espera")
    reloj[0] += p.REINTENTO_S / 2
    comprobar(0 < p.segundos_para_reintentar() < p.REINTENTO_S, "a medio camino aún no toca")
    reloj[0] += p.REINTENTO_S / 2
    comprobar(p.segundos_para_reintentar() == 0 and p.objetivo == "M 78" and p.turno == 7, "pasado el plazo, toca reintentar")
    for _n in range(20):
        p.marcar("M 78", "M 78", 7)
        reloj[0] += p.REINTENTO_S
    comprobar(p.pendiente() and p.intentos == 21, "sin límite de intentos mientras no resuelva")
    p.limpiar()
    comprobar(not p.pendiente() and p.intentos == 0, "un recentrado que sale (o un GoTo o volteo nuevo) lo olvida")
    c = meridiano.leer_config(os.path.join("no", "existe.ini"))
    comprobar(c["si_falla_recentrado"] == "pausar", "por defecto, si falla por otra causa, se pausa")
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "config.ini")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("[Meridiano]\nsi_falla_recentrado = Seguir\n")
        comprobar(meridiano.leer_config(ruta)["si_falla_recentrado"] == "seguir", "o se sigue apilando si se elige")

    # En el bucle: «recentrado» no cuenta como volteo, y se vuelve a mirar antes de exponer
    guion = ["nada", "recentrado", "nada"]
    llamadas = []

    def fn():
        n = len(llamadas)
        llamadas.append(n)
        accion = guion[n] if n < len(guion) else "nada"
        return {"accion": accion, "mensaje": "Recentrado tras el volteo: recentrado: centrado"}
    bucle, capturas = _bucle_con(fn, fotos=3)
    e = bucle.estado()
    comprobar(len(capturas) >= 3 and e["volteos"] == 0, "el bucle recentra sin exponer y sigue apilando")


# ─────────────────────────────────────────────────────────────────────────────
def prueba_signos():
    print("Signos de MoveAxis por lado del pilar")

    class Tel:
        def __init__(self, lado):
            self.SideOfPier = lado
    comprobar(ce.clave_signos(Tel(1), "eq") == "eq" and ce.clave_signos(Tel(0), "eq") == "eq_e",
              "una alemana al este del pilar guarda sus propios signos")
    comprobar(ce.clave_signos(Tel(0), "altaz") == "altaz" and ce.clave_signos(object(), "eq") == "eq",
              "altacimutal y drivers sin SideOfPier: la clave de siempre")
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "signos.json")
        ce.guardar_signos(1, 1, "eq", ruta)
        ce.guardar_signos(1, -1, "eq_e", ruta)
        comprobar(ce.leer_signos("eq", ruta) == (1, 1) and ce.leer_signos("eq_e", ruta) == (1, -1),
                  "los signos de cada lado no se pisan")


# ─────────────────────────────────────────────────────────────────────────────
def _wcs(ra, dec, giro_deg, escala_arcsec=3.2, crpix=(1504.0, 1004.0)):
    w = WCS(naxis=2)
    w.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    w.wcs.crval = [ra, dec]
    w.wcs.crpix = [crpix[0] + 1, crpix[1] + 1]
    s = escala_arcsec / 3600.0
    c, si = np.cos(np.radians(giro_deg)), np.sin(np.radians(giro_deg))
    w.wcs.cd = np.array([[-s * c, s * si], [s * si, s * c]])
    return {"wcs": w, "crpix": crpix}


def prueba_alineado_180():
    print("Alineado del apilado tras el giro de 180°")
    from apilado import matriz_alineado
    ref = _wcs(83.82, -5.39, 12.0)
    tras = _wcs(83.82 + 0.004, -5.39 - 0.003, 192.0)        # volteada y recentrada unos segundos de arco aparte
    M = matriz_alineado(ref, tras)
    giro = np.degrees(np.arctan2(M[1, 0], M[0, 0]))
    escala = np.hypot(M[0, 0], M[1, 0])
    comprobar(abs(abs(giro) - 180.0) < 0.05 and abs(escala - 1.0) < 1e-3, f"la matriz es un giro de 180° (sale {giro:.2f}°)")
    # Unas estrellas: su posición en la foto volteada, llevada por M, cae donde en la referencia
    rng = np.random.default_rng(3)
    px_ref = rng.uniform([100, 100], [2900, 1900], size=(20, 2))
    cielo = ref["wcs"].all_pix2world(px_ref, 0)
    px_tras = tras["wcs"].all_world2pix(cielo, 0)
    llevado = (M[:, :2] @ px_tras.T).T + M[:, 2]
    error = float(np.max(np.hypot(*(llevado - px_ref).T)))
    comprobar(error < 0.5, f"las estrellas de después del volteo caen en su sitio (error máximo {error:.2f} px)")


if __name__ == "__main__":
    prueba_decision()
    prueba_volteo()
    prueba_bucle()
    prueba_recentrado_pendiente()
    prueba_signos()
    prueba_alineado_180()
    print()
    if FALLOS:
        print(f"❌ {len(FALLOS)} fallo(s)")
        sys.exit(1)
    print("✅ Todo bien")
