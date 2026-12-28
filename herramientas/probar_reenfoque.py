# herramientas/probar_reenfoque.py
#
# Prueba sintética del reenfoque a media noche (reenfoque.py), sin equipo:
#
#   - VigilanteFoco con la serie real de anchuras de la noche del 7 al 8-dic-2026 (log del equipo de
#     campo: mosaico de seis teselas y luego M 42, enfocado con la Bahtinov a las 18:56 y sin volver
#     a enfocar): no avisa mientras el foco está bien (de 3,5 a 4,1 px según tesela) y avisa al
#     empezar a engordar, hacia las 23:33, aunque cada tesela empiece la cuenta de cero. Después
#     no repite el aviso en cada foto, solo si sigue empeorando.
#   - El bucle de captura de verdad con una captura falsa: el vigilante, enganchado como foco()
#     del bucle, lanza el reenfoque automático, que pausa sin exponer más.
#   - Modo "auto" (enfocador): espera a la foto en curso, enciende el vivo, autoenfoque falso,
#     apaga el vivo y reanuda sin mover la montura.
#   - Modo "bahtinov": va a la estrella brillante más cercana que esté alta, espera a «Enfocado»,
#     vuelve al sitio, recentra y reanuda. Cancelar en la estrella también vuelve.
#   - Si el apilado se detiene a medias no se vuelve ni se reanuda nada.
#   - Con un mosaico apilando una tesela, el mosaico no reanuda la pausa del reenfoque: espera, y la
#     tesela sigue sumando fotos al volver.
#
#   python herramientas\probar_reenfoque.py
#
# Sale con código 0 si todo pasa y 1 si no.

import os
import sys
import threading
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)

import mosaico                                          # noqa: E402
import reenfoque                                        # noqa: E402
from bucle_captura import BucleCaptura                  # noqa: E402
from reenfoque import PausaEnfoque, VigilanteFoco       # noqa: E402

FALLOS = []

# Anchura (FWHM, px) de cada foto, del log del equipo de campo, del 7-dic 18:50 al 8-dic 00:36.
# R = apilado reiniciado (tesela u objeto nuevo), N = foco aprendido con la Bahtinov.
SERIE_7_DIC = """
    18:57=N 19:06=R 19:10=3.8 19:11=3.7 19:12=3.7 19:13=3.6 19:14=3.7 19:15=3.5 19:16=3.6 19:17=3.6
    19:18=3.6 19:19=3.7 19:20=3.8 19:21=3.6 19:23=3.6 19:24=3.6 19:25=3.6 19:26=3.7 19:27=3.7 19:28=3.6
    19:29=3.7 19:30=3.6 19:31=3.7 19:32=3.6 19:33=3.6 19:34=3.6 19:35=3.6 19:36=3.9 19:37=3.8 19:38=3.6
    19:39=3.7 19:40=3.7 19:42=3.7 19:43=3.5 19:44=3.6 19:45=3.5 19:46=3.5 19:47=3.6 19:48=3.6 19:49=3.6
    19:49=R 19:51=3.5 19:52=3.6 19:53=3.6 19:54=3.6 19:55=3.6 19:56=3.6 19:57=3.6 19:58=3.5 19:59=3.6
    20:00=3.6 20:01=3.6 20:02=3.6 20:03=3.6 20:04=3.6 20:05=3.6 20:06=3.7 20:08=3.6 20:09=3.8 20:10=3.8
    20:11=3.7 20:12=3.6 20:13=3.6 20:14=3.6 20:15=3.6 20:16=3.5 20:17=3.6 20:18=3.6 20:19=3.7 20:20=3.7
    20:21=3.6 20:22=3.7 20:23=3.6 20:25=3.6 20:25=R 20:26=3.6 20:27=3.6 20:28=3.5 20:29=3.5 20:31=3.6
    20:32=3.6 20:33=3.6 20:34=3.7 20:35=4.0 20:36=3.6 20:37=4.0 20:38=4.0 20:39=3.6 20:40=3.7 20:41=3.5
    20:42=3.7 20:43=3.6 20:44=3.6 20:45=3.6 20:46=3.7 20:48=3.7 20:49=3.6 20:50=3.6 20:51=3.5 20:52=3.6
    20:53=3.5 20:54=3.5 20:55=3.5 20:56=3.5 20:57=3.5 20:58=3.6 20:58=R 21:00=3.6 21:01=3.5 21:02=3.5
    21:03=3.5 21:04=3.5 21:05=3.6 21:06=3.6 21:07=3.7 21:09=3.7 21:10=3.7 21:11=3.7 21:12=3.8 21:13=3.7
    21:14=3.8 21:15=3.8 21:17=3.7 21:18=3.8 21:19=3.8 21:25=3.9 21:26=3.8 21:27=3.8 21:29=3.8 21:30=3.7
    21:31=3.8 21:32=4.1 21:33=3.8 21:34=4.1 21:35=3.8 21:36=3.6 21:37=3.7 21:37=R 21:39=3.6 21:40=3.7
    21:41=3.6 21:42=3.7 21:43=3.7 21:44=3.9 21:45=4.0 21:46=3.9 21:47=3.7 21:48=3.7 21:49=3.8 21:50=3.7
    21:51=3.7 21:52=3.7 21:54=3.7 21:55=3.8 21:56=3.8 21:57=3.8 21:58=3.8 21:59=3.7 22:00=3.7 22:01=3.7
    22:02=3.7 22:03=3.7 22:04=3.8 22:05=3.7 22:06=3.7 22:07=3.7 22:08=3.7 22:09=3.8 22:10=R 22:11=3.7
    22:12=3.9 22:13=3.8 22:14=3.8 22:15=3.7 22:16=3.7 22:17=3.8 22:18=3.8 22:19=3.8 22:20=3.9 22:22=3.8
    22:23=4.0 22:24=3.7 22:25=3.6 22:26=3.7 22:27=3.8 22:28=3.6 22:29=3.6 22:30=3.6 22:31=3.6 22:32=3.7
    22:33=3.6 22:34=3.6 22:35=3.5 22:36=3.6 22:37=3.9 22:38=3.9 22:40=3.8 22:41=3.7 22:42=3.8 22:42=R
    22:50=3.8 22:51=3.8 22:52=4.0 22:54=3.8 22:55=3.8 22:56=3.9 22:57=4.1 22:58=3.9 22:59=4.0 23:00=3.8
    23:00=R 23:02=4.0 23:03=3.8 23:04=3.9 23:05=3.8 23:06=4.0 23:07=3.9 23:08=3.8 23:09=3.9 23:10=4.1
    23:11=4.0 23:12=R 23:13=4.0 23:14=3.8 23:15=3.9 23:16=3.9 23:17=3.9 23:18=3.9 23:19=3.9 23:20=4.1
    23:21=4.2 23:22=4.0 23:23=R 23:24=4.1 23:25=4.1 23:26=4.3 23:27=4.4 23:28=4.4 23:29=4.4 23:31=4.5
    23:32=5.0 23:33=5.0 23:34=4.9 23:35=4.9 23:36=5.1 23:37=5.1 23:38=5.2 23:39=5.3 23:40=5.2 23:41=5.3
    23:42=5.4 23:43=5.5 23:44=5.5 23:45=5.5 23:47=5.5 23:48=5.6 23:49=5.6 23:50=5.6 23:51=5.6 23:52=5.8
    23:53=5.7 23:54=5.7 23:55=5.7 23:56=5.8 23:57=5.9 23:58=R 23:59=5.8 00:00=5.8 00:01=5.8 00:02=6.0
    00:03=5.8 00:04=5.9 00:05=6.0 00:07=6.0 00:08=6.1 00:09=6.1 00:10=6.0 00:11=6.1 00:11=R 00:13=6.1
    00:14=6.1 00:15=6.2 00:16=6.3 00:17=6.3 00:18=6.2 00:19=6.2 00:20=6.2 00:21=6.2 00:22=6.2 00:22=R
    00:26=6.3 00:27=6.3 00:27=6.3 00:27=6.3 00:28=6.3 00:28=6.3 00:29=6.4 00:29=6.4 00:29=6.4 00:30=6.4
    00:30=6.4 00:31=6.4 00:31=6.4 00:31=6.4 00:32=6.4 00:32=6.4 00:33=6.4 00:33=6.4 00:33=6.5 00:34=6.5
    00:34=6.5 00:35=6.5 00:35=6.5 00:35=6.5
"""

def comprobar(condicion, texto):
    print(("  ok   " if condicion else "  FALLO ") + texto)
    if not condicion:
        FALLOS.append(texto)


def esperar(condicion, tope=10.0):
    fin = time.monotonic() + tope
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return condicion()


# ─── El vigilante con la noche real ──────────────────────────────────────────

def prueba_vigilante_noche_real():
    print("Vigilante con la noche del 7 al 8-dic")
    reloj = [0.0]
    v = VigilanteFoco(umbral=reenfoque.UMBRAL_POR_DEFECTO, reloj=lambda: reloj[0])
    avisos = []
    dia = 0
    previo = None
    for tok in SERIE_7_DIC.split():
        hora, valor = tok.split("=")
        h, m = (int(x) for x in hora.split(":"))
        if previo is not None and h < previo:
            dia = 1
        previo = h
        reloj[0] = (dia * 24 + h) * 3600.0 + m * 60.0
        if valor == "R":
            v.reiniciar("apilado reiniciado")
        elif valor == "N":
            v.reiniciar("foco aprendido", noche=True)
        else:
            v.anotar(float(valor))
            if v.toca_avisar():
                avisos.append((hora, v.estado()))
    for hora, e in avisos:
        print(f"         aviso a las {hora}: {e['actual']} px (objeto {e['mejor']}, noche {e['mejor_noche']})")
    comprobar(bool(avisos), "avisa de que el foco se ha ido")
    if avisos:
        primero = avisos[0][0]
        comprobar("23:28" <= primero <= "23:40", f"el primer aviso llega al empezar a engordar ({primero})")
    comprobar(all(h >= "23:" or h < "12:" for h, _ in avisos), "ningún aviso con el foco bien (antes de las 23:00)")
    comprobar(len(avisos) <= 3, f"no repite el aviso en cada foto ni en cada tesela ({len(avisos)} avisos)")

    # Sin la referencia de la noche, reiniciar en cada tesela escondería la deriva lenta
    v2 = VigilanteFoco(umbral=reenfoque.UMBRAL_POR_DEFECTO)
    for x in [3.6, 3.6, 3.7, 3.6, 3.7, 3.6]:
        v2.anotar(x)
    v2.reiniciar("tesela nueva")
    for x in [5.0, 5.0, 5.1, 5.0, 5.1]:
        v2.anotar(x)
    e = v2.estado()
    comprobar(e["perdido"] and e["por_noche"], "una tesela que empieza ya desenfocada se detecta por la mejor de la noche")
    v2.reiniciar("reenfocado", noche=True)
    for x in [3.6, 3.7, 3.6, 3.6]:
        v2.anotar(x)
    comprobar(not v2.estado()["perdido"] and not v2.toca_avisar(), "tras reenfocar se mide de nuevo y no avisa")

    # Una foto suelta con mal seeing no basta (mediana de 3)
    v3 = VigilanteFoco()
    for x in [3.6, 3.6, 3.6, 3.6, 6.0, 3.6, 3.7]:
        v3.anotar(x)
    comprobar(not v3.estado()["perdido"], "una foto suelta más ancha no da el foco por perdido")


def prueba_estrella_cercana():
    print("Estrella para enfocar")
    estrellas = [("Betelgeuse", 5.919, 7.407, 0.4), ("Rigel", 5.242, -8.202, 0.1),
                 ("Sirio", 6.752, -16.716, -1.4), ("Polar", 2.53, 89.26, 2.0), ("Débil", 5.6, -5.4, 3.5)]
    alturas = {"Rigel": 18.0}
    altura = lambda ra, dec: next((a for n, r, d, m in estrellas for k, a in alturas.items() if n == k and r == ra), 40.0)
    e = reenfoque.estrella_cercana(estrellas, 5.588, -5.39, altura)       # M 42
    comprobar(e is not None and e["nombre"] == "Betelgeuse",
              f"desde M 42 elige la brillante más cercana que está alta, no Rigel a 18° ({e and e['nombre']})")
    e = reenfoque.estrella_cercana(estrellas, 5.588, -5.39, lambda ra, dec: 10.0)
    comprobar(e is None, "si ninguna está alta no hay estrella")


# ─── El flujo con el bucle de verdad ─────────────────────────────────────────

class TrabajadorFalso:
    def __init__(self):
        self.ocupado = False


class Escenario:
    """Bucle de verdad, captura falsa de 0,3 s, montura, vivo y autoenfoque falsos."""

    OBJETO = (5.588, -5.39)
    ESTRELLA = {"nombre": "Betelgeuse", "ra_h": 5.919, "dec_deg": 7.407, "mag": 0.4,
                "separacion": 13.2, "altura": 45.0}

    def __init__(self, foco=None, fallar_vuelta=False):
        self.camara = TrabajadorFalso()
        self.fotos = []
        self.exponiendo = False
        self.apilado_pausado = False
        self.voz = []
        self.posicion = list(self.OBJETO)
        self.movimientos = []
        self.centrados = []
        self.vivo = False
        self.vivo_veces = 0
        self.af = {"en_curso": False, "fase": "", "mensaje": "", "error": ""}
        self.af_lanzados = 0
        self.reenfocados = []
        self.bucle = BucleCaptura(capturar=self._capturar, camara=self.camara, foco=foco)
        self.pausa = PausaEnfoque(
            bucle=self.bucle, camara=self.camara,
            pausar_apilado=lambda: setattr(self, "apilado_pausado", True),
            reanudar_apilado=lambda: setattr(self, "apilado_pausado", False),
            captura_en_curso=lambda: self.exponiendo,
            posicion_actual=lambda: tuple(self.posicion),
            estrella_cercana=lambda ra, dec: dict(self.ESTRELLA),
            mover=self._mover, centrar=self._centrar,
            vivo_iniciar=self._vivo_iniciar, vivo_parar=self._vivo_parar,
            autoenfoque_iniciar=self._af_iniciar, autoenfoque_estado=lambda: dict(self.af),
            autoenfoque_parar=self._af_parar,
            al_terminar=self.reenfocados.append, decir=self.voz.append, intervalo=0.02)

    def _capturar(self, usar_dark):
        self.exponiendo = True
        self.camara.ocupado = True
        try:
            time.sleep(0.3)
        finally:
            self.camara.ocupado = False
            self.exponiendo = False
        self.fotos.append((time.monotonic(), tuple(self.posicion), self.vivo))
        return {"ok": True, "mensaje": "foto"}

    def _mover(self, ra, dec, cancelar):
        if self.camara.ocupado or self.exponiendo:
            raise AssertionError("la montura se mueve con una foto exponiendo")
        time.sleep(0.1)
        self.movimientos.append((ra, dec))
        self.posicion = [ra, dec]

    def _centrar(self, ra, dec, nombre, cancelar):
        self.centrados.append((ra, dec, nombre))
        return "a 0,4' en 1 vuelta"

    def _vivo_iniciar(self):
        if self.exponiendo:
            raise AssertionError("el vivo arranca con una foto exponiendo")
        self.vivo = True
        self.vivo_veces += 1

    def _vivo_parar(self):
        self.vivo = False

    def _af_iniciar(self):
        self.af_lanzados += 1
        self.af.update(en_curso=True, fase="curva", mensaje="midiendo la curva", error="")

        def terminar():
            time.sleep(0.4)
            if self.af["en_curso"]:
                self.af.update(en_curso=False, fase="terminado", mensaje="foco en 12345 (FWHM 2,6 px)")
        threading.Thread(target=terminar, daemon=True).start()

    def _af_parar(self):
        self.af.update(en_curso=False, fase="cancelado", mensaje="cancelado")

    def fin(self):
        self.bucle.detener()
        self.bucle.esperar_fin(5)


def prueba_auto_desde_el_bucle():
    print()
    print("Reenfoque automático lanzado por el vigilante desde el bucle")
    v = VigilanteFoco()
    lanzado = []
    e = None

    def vigilar():
        if e.pausa.activo or not v.estado()["perdido"] or not v.toca_avisar():
            return False
        e.pausa.iniciar("auto", automatico=True)
        lanzado.append(len(e.fotos))
        return True

    e = Escenario(foco=vigilar)
    e.bucle.iniciar()
    anchuras = iter([3.6, 3.6, 3.7, 3.6, 4.4, 5.0, 5.1, 5.2, 5.3, 5.3, 5.3, 5.3])
    # Cada foto alimenta al vigilante, como apilado.py
    original = e._capturar

    def capturar_y_medir(usar_dark):
        r = original(usar_dark)
        v.anotar(next(anchuras, 3.6))
        return r
    e.bucle._capturar = capturar_y_medir
    comprobar(esperar(lambda: bool(lanzado)), "al engordar las estrellas el bucle lanza el reenfoque")
    comprobar(e.pausa.automatico and e.pausa.modo == "auto", "es el automático, con el enfocador")
    comprobar(e.bucle.pausado and e.apilado_pausado, "el apilado y el bucle quedan en pausa")
    n = len(e.fotos)
    comprobar(esperar(lambda: e.af_lanzados == 1), "se lanza el autoenfoque")
    comprobar(e.vivo, "con el vivo encendido")
    comprobar(len(e.fotos) == n, "no se apila ninguna foto mientras se enfoca")
    comprobar(esperar(lambda: e.pausa.reanudado and not e.pausa.activo), "al terminar se reanuda")
    comprobar(not e.vivo, "el vivo se apaga antes de seguir")
    comprobar(not e.movimientos and not e.centrados, "la montura no se mueve")
    comprobar(e.reenfocados == [True], "al_terminar avisa de que se ha reenfocado (el vigilante empieza de cero)")
    comprobar("Reenfocado" in e.pausa.mensaje and "12345" in e.pausa.mensaje,
              f"el mensaje dice cómo ha quedado ({e.pausa.mensaje})")
    comprobar(esperar(lambda: len(e.fotos) > n), "el bucle vuelve a hacer fotos")
    comprobar(not any(f[2] for f in e.fotos), "ninguna foto del apilado se hace con el vivo encendido")
    comprobar(not e.pausa.puede_automatico(20), "no se repite el automático hasta pasados 20 min")
    e.fin()


def prueba_auto_cancelado_y_fallido():
    print("Autoenfoque cancelado y autoenfoque fallido")
    e = Escenario()
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    e.pausa.iniciar("auto")
    esperar(lambda: e.af_lanzados == 1)
    e.pausa.cancelar()
    comprobar(esperar(lambda: e.pausa.reanudado), "cancelado: se reanuda")
    comprobar(e.af["fase"] == "cancelado" and not e.reenfocados, "se para el autoenfoque y no se da por enfocado")
    comprobar("cancelado" in e.pausa.mensaje.lower(), "el mensaje lo dice")
    n = len(e.fotos)
    comprobar(esperar(lambda: len(e.fotos) > n), "sigue apilando")

    def af_fallido():
        e.af_lanzados += 1
        e.af.update(en_curso=False, fase="error", mensaje="", error="no hay estrellas")
    e.pausa._af_iniciar = af_fallido
    e.pausa.iniciar("auto")
    comprobar(esperar(lambda: e.pausa.reanudado and not e.pausa.activo), "si el autoenfoque falla, sigue el apilado")
    comprobar("no hay estrellas" in e.pausa.mensaje, f"y dice por qué ({e.pausa.mensaje})")
    comprobar(not e.bucle.pausado and not e.vivo, "bucle reanudado y vivo apagado")
    e.fin()


def prueba_bahtinov():
    print()
    print("Reenfoque a mano con la Bahtinov")
    e = Escenario()
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 2)
    esperar(lambda: e.exponiendo)
    e.pausa.iniciar("bahtinov")
    comprobar(e.pausa.fase == "esperando_foto", "con una foto exponiendo, primero se espera a que acabe")
    try:
        e.pausa.enfocado()
        comprobar(False, "no se puede volver antes de llegar a la estrella")
    except RuntimeError:
        comprobar(True, "no se puede volver antes de llegar a la estrella")
    comprobar(esperar(lambda: e.pausa.fase == "enfocando"), "llega a la estrella y espera al usuario")
    comprobar(e.movimientos == [(5.919, 7.407)], "la montura va a Betelgeuse")
    comprobar(e.vivo, "con el vivo encendido para enfocar")
    comprobar(any("Betelgeuse" in t for t in e.voz), "la voz dice adónde va")
    n = len(e.fotos)
    time.sleep(0.5)
    comprobar(len(e.fotos) == n, "mientras se enfoca no se apila nada")
    try:
        e.pausa.iniciar("auto")
        comprobar(False, "no se puede empezar otro reenfoque a la vez")
    except RuntimeError:
        comprobar(True, "no se puede empezar otro reenfoque a la vez")
    e.pausa.enfocado()
    comprobar(esperar(lambda: e.pausa.reanudado and not e.pausa.activo), "al pulsar «Enfocado» vuelve y reanuda")
    comprobar(e.movimientos[-1] == Escenario.OBJETO, "vuelve al objeto")
    comprobar(len(e.centrados) == 1 and e.centrados[0][:2] == Escenario.OBJETO, "y recentra en el objeto")
    comprobar(not e.vivo, "vivo apagado")
    comprobar(e.reenfocados == [True], "se da por reenfocado")
    comprobar("recentrado" in e.pausa.mensaje, f"el mensaje lo cuenta ({e.pausa.mensaje})")
    comprobar(esperar(lambda: len(e.fotos) > n), "el apilado sigue")
    comprobar(e.fotos[-1][1] == Escenario.OBJETO, "las fotos nuevas son del objeto, no de la estrella")
    e.fin()

    print("Cancelar en la estrella")
    e = Escenario()
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    e.pausa.iniciar("bahtinov")
    esperar(lambda: e.pausa.fase == "enfocando")
    e.pausa.cancelar()
    comprobar(esperar(lambda: e.pausa.reanudado), "cancelar también reanuda")
    comprobar(e.movimientos[-1] == Escenario.OBJETO and e.centrados, "pero antes vuelve al objeto y recentra")
    comprobar(not e.reenfocados, "sin darlo por reenfocado")
    e.fin()

    print("Sin estrella alta")
    e = Escenario()
    e.pausa._estrella_cercana = lambda ra, dec: None
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    e.pausa.iniciar("bahtinov")
    comprobar(esperar(lambda: e.pausa.reanudado), "sin estrella brillante alta se sigue apilando")
    comprobar(not e.movimientos, "sin mover la montura")
    comprobar("estrella" in e.pausa.mensaje, f"y dice por qué ({e.pausa.mensaje})")
    e.fin()


def prueba_apilado_detenido():
    print("Apilado detenido a medias")
    e = Escenario()
    try:
        e.pausa.iniciar("bahtinov")
        comprobar(False, "sin apilado en marcha no se puede reenfocar")
    except RuntimeError:
        comprobar(True, "sin apilado en marcha no se puede reenfocar")
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    e.pausa.iniciar("bahtinov")
    esperar(lambda: e.pausa.fase == "enfocando")
    e.bucle.detener()
    comprobar(esperar(lambda: not e.pausa.activo), "si el apilado se detiene, el flujo termina")
    comprobar(not e.pausa.reanudado and not e.bucle.activo, "y no se reanuda nada")
    comprobar(e.movimientos == [(5.919, 7.407)], "ni se vuelve al objeto")
    e.fin()


def prueba_no_puede_volver():
    print()
    print("La montura no puede volver de la estrella al objeto")
    e = Escenario()
    ir = e._mover

    def mover(ra, dec, cancelar):
        if (ra, dec) == Escenario.OBJETO:
            raise RuntimeError("la montura no responde")
        ir(ra, dec, cancelar)
    e.pausa._mover = mover
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    e.pausa.iniciar("bahtinov")
    esperar(lambda: e.pausa.fase == "enfocando")
    n = len(e.fotos)
    e.pausa.enfocado()
    comprobar(esperar(lambda: not e.pausa.activo), "el flujo termina")
    time.sleep(1.0)
    comprobar(len(e.fotos) == n, "no se apila ninguna foto de la estrella")
    comprobar(e.bucle.activo and e.bucle.pausado and "no responde" in e.bucle.motivo_pausa,
              f"el apilado queda en pausa y dice por qué ({e.bucle.motivo_pausa})")
    comprobar(not e.apilado_pausado, "al pulsar Reanudar solo hay que soltar el bucle")
    e.fin()


def prueba_plan_pasa_al_siguiente():
    print()
    print("El plan pasa al objeto siguiente mientras el telescopio vuelve de la estrella")
    e = Escenario()
    ir = e._mover
    volviendo = threading.Event()

    def mover(ra, dec, cancelar):
        ir(ra, dec, cancelar)
        if (ra, dec) == Escenario.OBJETO:
            # Lo que hace el plan con el objeto completo: para este apilado y arranca otro
            e.bucle.detener("siguiente objeto")
            e.bucle.esperar_fin(5)
            e.bucle.iniciar()
            volviendo.set()
    e.pausa._mover = mover
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    e.pausa.iniciar("bahtinov")
    esperar(lambda: e.pausa.fase == "enfocando")
    e.pausa.enfocado()
    comprobar(volviendo.wait(10) and esperar(lambda: not e.pausa.activo), "el flujo termina")
    comprobar(not e.centrados, "no se recentra en el objeto anterior")
    comprobar(not e.pausa.reanudado and e.bucle.activo and not e.bucle.pausado, "el apilado nuevo sigue a lo suyo")
    e.fin()


def prueba_mosaico_apilando():
    print()
    print("Reenfoque a mitad de una tesela del mosaico")
    e = Escenario()
    m = mosaico.TrabajoMosaico()
    m.deps = type("Deps", (), {})()
    m.deps.bucle = e.bucle
    m.deps.estado_apilado = lambda: {"total": len(e.fotos)}
    m.deps.decir = e.voz.append
    m.conf = {"minutos_sin_fotos": 10}
    m.teselas = [{}]
    resultado = {}
    e.bucle.iniciar()
    esperar(lambda: len(e.fotos) >= 1)
    m.fotos_por_tesela = len(e.fotos) + 4
    hilo = threading.Thread(target=lambda: resultado.setdefault("motivo", m._vigilar_apilado(0)), daemon=True)
    hilo.start()
    e.pausa.iniciar("bahtinov")
    comprobar(esperar(lambda: e.pausa.fase == "enfocando"), "con el mosaico apilando, la montura va a la estrella")
    n_fotos = len(e.fotos)
    time.sleep(4.5)           # el bucle del mosaico mira la pausa cada 2 s: dos vueltas
    comprobar(e.bucle.pausado and len(e.fotos) == n_fotos, "el mosaico no reanuda la pausa del reenfoque")
    comprobar(m.fase == "pausado" and hilo.is_alive(), "la tesela espera en pausa")
    e.pausa.enfocado()
    hilo.join(15)
    comprobar(resultado.get("motivo") == "completa", f"al volver la tesela sigue y se completa ({resultado.get('motivo')})")
    comprobar(e.fotos[-1][1] == Escenario.OBJETO, "las fotos de la tesela son del sitio de la tesela")
    e.fin()


def main():
    prueba_vigilante_noche_real()
    prueba_estrella_cercana()
    prueba_auto_desde_el_bucle()
    prueba_auto_cancelado_y_fallido()
    prueba_bahtinov()
    prueba_apilado_detenido()
    prueba_no_puede_volver()
    prueba_plan_pasa_al_siguiente()
    prueba_mosaico_apilando()
    print()
    if FALLOS:
        print(f"{len(FALLOS)} comprobaciones fallidas")
        return 1
    print("Todo bien")
    return 0


if __name__ == "__main__":
    sys.exit(main())
