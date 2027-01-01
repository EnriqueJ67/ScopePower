# herramientas/probar_fin_noche.py
#
# Prueba de «Acabar la noche solo» (fin_noche.py), sin equipo y sin ASTAP:
#
#   1. Las decisiones, con un reloj y un equipo inventados: altura mínima, amanecer, averías que nadie
#      atiende, plan y mosaico en pausa, meridiano sin voltear, y que no haga nada si para el usuario.
#   2. La app de verdad con una montura falsa: un apilado en marcha cuyo objeto baja acaba con la foto
#      en la galería y el seguimiento parado, y con «home» la montura aparcada.
#
#   python herramientas\probar_fin_noche.py
#
# Sale con código 0 si todo pasa y 1 si no. Tarda menos de un minuto.

import os
import sys
import tempfile
from types import SimpleNamespace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


class Banco:
    """Vigilante con todo inventado. correr(min) deja pasar el tiempo."""

    def __init__(self, **conf):
        import fin_noche
        self.t = 1.8e9
        self.s = {"bucle": False, "pausado": False, "motivo_pausa": "", "mensaje": "", "errores": False, "plan": False,
                  "plan_pausado": False, "plan_fase": "", "plan_resultado": "", "plan_mensaje": "", "mosaico": False,
                  "mosaico_pausado": False, "mosaico_resultado": "", "mosaico_mensaje": "", "atendido": False,
                  "ocupado": False, "sin_espacio": False, "turno": 1, "archivo": ""}
        self.m = {"ra": 5.0, "dec": 10.0, "alt": 50.0, "siguiendo": True, "tras_volteo_min": None}
        self.dia = False
        self.hechos = []
        self.para = True                # la montura obedece
        self.conf = dict({"activado": True, "altura_minima": 25.0, "montura": "detener", "minutos_sin_atender": 10.0}, **conf)
        ruta = os.path.join(tempfile.mkdtemp(), "fin.json")
        deps = SimpleNamespace(
            situacion=lambda: dict(self.s), leer_montura=lambda: dict(self.m) if self.m else None,
            detener_todo=self._detener, parar_montura=self._parar, home=self._home,
            guardar=lambda antes, mosaico: self.hechos.append("guardar") or {"ok": True, "texto": "guardada"},
            sol=lambda: None, es_de_dia=lambda: self.dia, altura_general=lambda: 5.0, montura_conectada=lambda: bool(self.m),
            seguir_plan=lambda motivo: self.hechos.append("seguir_plan"), decir=lambda t: None)
        self.v = fin_noche.Vigilante(deps, reloj=lambda: self.t, dormir=self._dormir, ruta=ruta, config=lambda: self.conf)

    def _dormir(self, s):
        self.t += s

    def _detener(self, motivo):
        self.hechos.append("fotos")
        self.s.update(bucle=False, plan=False, mosaico=False)

    def _parar(self, reconectar=False):
        self.hechos.append("parar")
        if self.para:
            self.m["siguiendo"] = False
        return self.para

    def _home(self):
        self.hechos.append("home")
        return {"en_cero": True, "avisos": []}

    def correr(self, minutos):
        fin = self.t + minutos * 60
        while self.t < fin:
            self.v.vuelta()
            self.t += 5
        return self

    def motivo(self):
        r = self.v.resumen
        return r["motivo"] if r else ""


def decisiones():
    print("Apilado sin plan")
    b = Banco()
    b.s["bucle"] = True
    b.correr(60)
    comprobar(not b.hechos, "con el objeto alto sigue apilando")
    b.m["alt"] = 24.0
    b.correr(3)
    comprobar(b.hechos[:3] == ["fotos", "parar", "guardar"] and "home" not in b.hechos and not b.m["siguiendo"],
              f"por debajo de 25°: para, detiene la montura y guarda ({b.hechos})")
    comprobar(b.v.estado()["resumen"]["montura"] == "detenida" and b.v.resumen["bien"], "el resumen dice que está detenida")
    n = len(b.hechos)
    b.correr(120)
    comprobar(len(b.hechos) == n, "y después no toca nada más")
    b.v.visto()
    comprobar(b.v.estado()["resumen"] is None, "«Entendido» quita el resumen")

    b = Banco(montura="home")
    b.s["bucle"] = True
    b.correr(2)
    b.m["alt"] = 24.0
    b.correr(3)
    comprobar(b.hechos[:5] == ["fotos", "parar", "guardar", "home", "parar"] and b.v.resumen["montura"] == "home",
              f"con home: se mueve con la foto ya guardada, y se comprueba que queda detenida ({b.hechos})")

    b = Banco()
    b.s["bucle"] = True
    b.m["alt"] = 15.0
    b.correr(30)
    comprobar(not b.hechos, "un objeto que empieza a 15° no se para al empezar")
    b.m["alt"] = 4.0
    b.correr(3)
    comprobar("parar" in b.hechos, "y acaba al bajar de la altura mínima general (5°)")

    b = Banco()
    b.s["bucle"] = True
    b.correr(2)
    b.m["alt"] = 3.0
    b.v.vuelta()
    b.m["alt"] = 50.0
    b.correr(2)
    comprobar(not b.hechos, "una lectura suelta mala no acaba la noche")

    b = Banco()
    b.s["bucle"] = b.dia = True
    b.correr(10)
    comprobar(not b.hechos, "empezado de día no se para")
    b.dia = False
    b.correr(10)
    b.dia = True
    b.correr(1)
    comprobar(b.hechos[:1] == ["fotos"], "al amanecer acaba")

    b = Banco()
    b.s["bucle"] = True
    b.correr(2)
    b.s["bucle"] = False
    b.correr(60)
    comprobar(not b.hechos, "si lo detiene el usuario, la montura sigue como estaba")

    b = Banco(activado=False)
    b.s["bucle"] = True
    b.m["alt"] = 1.0
    b.correr(60)
    comprobar(not b.hechos, "desactivado no hace nada")

    print("Averías que nadie atiende")
    b = Banco()
    b.s.update(bucle=True, pausado=True, motivo_pausa="Volteo de meridiano fallido")
    b.correr(9)
    comprobar(not b.hechos, "a los 9 min del fallo aún espera")
    b.correr(2)
    comprobar(b.hechos[:3] == ["fotos", "parar", "guardar"] and "Volteo" in b.motivo(), f"a los 10 acaba ({b.motivo()})")

    b = Banco()
    b.s.update(bucle=True, pausado=True, motivo_pausa="En pausa para hacer darks", atendido=True)
    b.correr(60)
    comprobar(not b.hechos, "la pausa de los darks o del reenfoque no es una avería")
    b.m["tras_volteo_min"] = 31.0
    b.correr(2)
    comprobar("parar" in b.hechos, "pero en pausa y pasado el meridiano sin voltear, la montura se detiene")

    b = Banco()
    b.s["bucle"] = True
    b.correr(2)
    b.s.update(bucle=False, errores=True, mensaje="Bucle detenido tras 3 errores seguidos")
    b.correr(11)
    comprobar("guardar" in b.hechos, "parado por errores de la cámara: a los 10 min guarda y detiene")

    b = Banco()
    b.s["bucle"] = True
    b.correr(2)
    b.s.update(bucle=False, errores=True, mensaje="errores")
    b.correr(2)
    b.s["turno"] = 2
    b.correr(60)
    comprobar(not b.hechos, "si entretanto hay un GoTo, es que el usuario está delante")

    b = Banco()
    b.para = False
    b.s["bucle"] = True
    b.correr(2)
    b.m["alt"] = 20.0
    b.correr(3)
    comprobar(b.hechos.count("parar") > 9 and b.v.resumen["montura"] == "error" and not b.v.resumen["bien"],
              f"si la montura no obedece, insiste y lo dice ({b.hechos.count('parar')} intentos)")

    print("Plan y mosaico")
    b = Banco()
    b.s.update(plan=True, bucle=True, plan_fase="apilando")
    b.correr(2)
    b.m["alt"] = 10.0
    b.correr(30)
    comprobar(not b.hechos, "con el plan en marcha, la altura la lleva el plan")
    b.s.update(pausado=True, motivo_pausa="Volteo de meridiano fallido")
    b.correr(11)
    comprobar(b.hechos == ["seguir_plan"], "una avería no acaba el plan: pasa al objeto siguiente")
    b.s.update(pausado=False, motivo_pausa="", bucle=False, plan_fase="esperando")
    b.correr(3)
    comprobar(b.hechos == ["seguir_plan", "parar"], f"mientras espera al siguiente, el anterior ya bajo: se detiene la montura ({b.hechos})")
    b.s.update(plan=False, plan_resultado="terminado", plan_mensaje="Amanece")
    b.correr(1)
    comprobar("guardar" in b.hechos and b.motivo() == "Amanece", "al terminar el plan, la montura queda detenida")

    b = Banco()
    b.s.update(plan=True, bucle=True, plan_fase="apilando", plan_pausado=True, pausado=True, motivo_pausa="Disco casi lleno",
               sin_espacio=True)
    b.correr(11)
    comprobar(b.hechos[:1] == ["fotos"], "con el disco lleno el plan sí acaba")

    b = Banco()
    b.s.update(plan=True, plan_fase="apilando")
    b.correr(1)
    b.s.update(plan=False, plan_resultado="detenido")
    b.correr(30)
    comprobar(not b.hechos, "plan detenido por el usuario: no se toca la montura")

    b = Banco()
    b.s.update(mosaico=True, bucle=True)
    b.correr(2)
    b.m["alt"] = 20.0
    b.correr(3)
    comprobar(b.hechos[:3] == ["fotos", "parar", "guardar"], "un mosaico suelto también acaba por la altura")

    print("El Sol y el tubo quieto")
    import fin_noche
    from datetime import datetime, timezone
    import astropy.units as u
    from astropy.coordinates import AltAz, EarthLocation, get_sun
    from astropy.time import Time
    medianoche = datetime(2027, 1, 2, 0, 0, tzinfo=timezone.utc).timestamp()
    t = Time(medianoche + 10 * 3600, format="unix")
    sol = get_sun(t).transform_to(AltAz(obstime=t, location=EarthLocation(lat=40 * u.deg, lon=-3 * u.deg)))
    p = fin_noche.paso_del_sol(float(sol.alt.deg), float(sol.az.deg), 40, -3, medianoche)
    comprobar(p is not None and p["grados"] < 1 and 8.5 < (p["t"] - medianoche) / 3600 < 10, f"donde estará el Sol a las 10: avisa ({p})")
    comprobar(fin_noche.paso_del_sol(40.0, 0.0, 40, -3, medianoche) is None, "apuntando al polo no")


def con_la_app():
    from probar_servidor import preparar_copia
    from probar_goto_seguidos import MonturaFalsa, M31, cerca, esperar
    copia = preparar_copia()
    os.chdir(copia)
    sys.path.insert(0, copia)
    import numpy as np
    import ScopePower as sp
    import fin_noche
    import time

    class Alemana(MonturaFalsa):
        AlignmentMode, CanPark, SideOfPier = 2, True, 1
        Altitude, Azimuth = 40.0, 0.0

        _siguiendo = True
        aparcados = 0

        @property
        def Tracking(self):
            return self._siguiendo

        @Tracking.setter
        def Tracking(self, valor):
            if self.AtPark:
                raise RuntimeError("la montura está aparcada")     # como los drivers de verdad
            self._siguiendo = valor

        def SlewToCoordinatesAsync(self, ra, dec):
            if self.AtPark:
                raise RuntimeError("la montura está aparcada")
            MonturaFalsa.SlewToCoordinatesAsync(self, ra, dec)

        def Park(self):
            self.aparcados += 1
            self.Tracking = False
            self.AtPark = True

        def Unpark(self):
            self.AtPark = False
            self.Tracking = True        # hay drivers que reanudan el seguimiento al desaparcar

    print("La app con una montura falsa")
    tel = Alemana()
    tel.RightAscension, tel.Declination = M31
    sp.montura._dispositivo = tel
    sp.camara._dispositivo = object()
    sp.voz.decir = sp.humor.decir = lambda *a, **k: None
    sp.es_de_dia = lambda *a, **k: False
    altura = [60.0]
    sp.calcular_altitud = lambda *a, **k: altura[0]
    fin_noche.INTERVALO_MONTURA_S = 0.0
    from astropy.io import fits
    ruta_fits = "static/resultado_apilado.fits"

    def foto(usar_dark):
        sp.vigilante_seguimiento.vigilante.asegurar(sp.montura)      # como capturar_y_guardar
        time.sleep(0.2)
        return {"ok": True, "mensaje": "foto"}
    sp.bucle._capturar = foto
    sp.bucle._deriva = sp.bucle._foco = None
    sp.bucle._meridiano = lambda: {"accion": "nada"}
    estado = {"total": 12, "procesando": False}
    sp.apilado.obtener_estado_apilado = lambda: dict(estado)
    v = sp.vigilante_fin_noche
    cliente = sp.app.test_client()
    with cliente.session_transaction() as sesion:
        sesion["usuario"] = "prueba"

    def noche():
        cab = fits.Header()
        cab["NSTACK"], cab["EXPTOT"] = 12, 120.0
        fits.PrimaryHDU(np.random.default_rng(1).normal(1000, 20, (3, 120, 160)).astype(np.float32), cab).writeto(ruta_fits, overwrite=True)
        altura[0] = 60.0
        tel.Tracking = True
        sp.bucle.iniciar()
        for _i in range(4):
            v.vuelta()
            time.sleep(0.1)
        seguia = sp.bucle.activo and tel.Tracking
        altura[0] = 20.0
        fin = time.time() + 40
        while v.estado()["resumen"] is None and time.time() < fin:
            v.vuelta()
        return seguia, v.estado()["resumen"] or {}

    seguia, r = noche()
    comprobar(seguia, "apila y sigue al objeto mientras está alto")
    comprobar(not sp.bucle.activo and not tel.Tracking and r.get("montura") == "detenida", f"acaba con la montura detenida: {r}")
    archivo = sp.GUARDADO["archivo"]
    comprobar(r.get("bien") and os.path.getsize(os.path.join("static", "fotos", archivo)) > 0, f"y la foto en la galería: {archivo}")
    comprobar(not tel.destinos, "sin mover el tubo")
    time.sleep(2)
    comprobar(not tel.Tracking, "y así se queda")
    d = cliente.get("/fin-noche").get_json()
    comprobar(d["resumen"]["motivo"] == r.get("motivo"), "el resumen llega a la web")
    comprobar('id="fin-noche"' in cliente.get("/").get_data(as_text=True)
              and 'id="fin-montura"' in cliente.get("/apilado").get_data(as_text=True), "Inicio y Apilado lo pintan")
    comprobar('id="fin-montura"' in cliente.get("/configuracion").get_data(as_text=True), "y Configuración tiene el ajuste")
    d = cliente.post("/fin-noche", json={"montura": "home", "altura_minima": 30}).get_json()
    comprobar(d["montura"] == "home" and d["altura_minima"] == 30, "ajustes guardados")
    cliente.post("/fin-noche/visto")
    time.sleep(1.1)
    __, r = noche()
    comprobar(tel.aparcados == 1 and not tel.AtPark and not tel.Tracking and r.get("montura") == "home" and r.get("bien"),
              f"con home llega, queda detenida y sin aparcar: {r}")
    sp.mover_montura_y_esperar(*M31)
    comprobar(cerca(tel.destinos[-1], M31) and tel.Tracking, "y el GoTo siguiente funciona y reactiva el seguimiento")
    tel.Park()
    sp.mover_montura_y_esperar(*M31)
    comprobar(not tel.AtPark and tel.Tracking, "el GoTo de un plan desaparca una montura aparcada a mano")
    tel.destinos.clear()

    print("La montura que no obedece al principio")
    cliente.post("/fin-noche", json={"montura": "detener"})
    cliente.post("/fin-noche/visto")
    tel.AtPark = False
    v._dormir = lambda s: None
    sp.montura.reconectar = lambda timeout=30: None
    original, fallos = sp.montura.ejecutar, [3]

    def a_ratos(fn, timeout=30, conectar=True):
        if fn.__name__ == "_parar" and fallos[0]:
            fallos[0] -= 1
            raise sp.ErrorHardware("sin respuesta")
        return original(fn, timeout=timeout, conectar=conectar)
    sp.montura.ejecutar = a_ratos
    time.sleep(1.1)
    __, r = noche()
    comprobar(not tel.Tracking and r.get("montura") == "detenida", f"se insiste hasta detenerla: {r}")

    plan_con_averia(sp, esperar)


def plan_con_averia(sp, esperar):
    """El plan de verdad: el apilado se para por errores; no se tira lo apilado y sigue con el otro."""
    import plan_sesion
    print("El plan de la noche con una avería")
    t = plan_sesion.TrabajoPlan()
    guardados = []
    bucle = SimpleNamespace(activo=False, pausado=False, motivo_pausa="", ultimo_mensaje="3 errores de la cámara",
                            pausar=lambda *a: None, reanudar=lambda: None)
    t.deps = SimpleNamespace(
        estado_apilado=lambda: {"total": 7}, exposicion_config=lambda: 10.0, bucle=bucle, decir=lambda x: None,
        es_de_dia=lambda: False, calcular_altitud=lambda *a: 50.0)
    objeto = {"id": "a", "nombre": "M 31", "fotos": 50, "exposicion": 10, "zoom": 0}
    plan_sesion.leer = lambda *a, **k: {"objetos": [dict(objeto)]}
    plan_sesion.guardar_medido = lambda *a, **k: None
    import threading
    t.en_curso = True
    hilo = threading.Thread(target=lambda: guardados.append(
        t._vigilar_apilado({"ajustes": {"minutos_sin_fotos": 15}}, dict(objeto), 25.0, 0.7, 41.0)), daemon=True)
    hilo.start()
    comprobar(esperar(lambda: t.pausado, 5), "el plan se queda en pausa")
    t.seguir_con_otro("3 errores de la cámara")
    hilo.join(5)
    comprobar(guardados == ["3 errores de la cámara"], f"al seguir, guarda lo apilado con su motivo ({guardados})")


if __name__ == "__main__":
    decisiones()
    con_la_app()
    print()
    print(f"❌ {len(FALLOS)} comprobaciones fallidas" if FALLOS else "✅ Todo bien")
    sys.stdout.flush()
    os._exit(1 if FALLOS else 0)
