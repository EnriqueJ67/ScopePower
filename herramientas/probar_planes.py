# herramientas/probar_planes.py
#
# Prueba sin red ni equipo de los planes con nombre (plan_sesion.py):
#
#   - Poner nombre al plan activo guarda su copia en datos/planes, y cada cambio la mantiene al día.
#   - Un plan nuevo empieza vacío; abrir otro trae sus objetos y sus ajustes.
#   - Un plan sin nombre con objetos no se pierde: cambiar de plan pide nombrarlo antes.
#   - Renombrar mueve la copia; no se repiten nombres; borrar el activo lo deja sin nombre.
#   - Objetos que son un mosaico: rejilla válida, el planificador les reserva lo que duran y el
#     hilo del plan lanza el mosaico (falso) y espera: hecho, a medias, en pausa o detenido.
#   - Objetos desactivados: siguen en el plan, pero ni el planificador ni «Empezar plan» los cuentan.
#   - Añadir a un plan guardado que no es el activo (el menú «¿A qué plan?»).
#
#   python herramientas\probar_planes.py
#
# Sale con código 0 si todo pasa y 1 si no.

import os
import sys
import shutil
import tempfile

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import time             # noqa: E402
import threading        # noqa: E402
from types import SimpleNamespace   # noqa: E402

import plan_sesion       # noqa: E402

fallos = []


def comprobar(texto, bien, detalle=""):
    print(f"  {'✅' if bien else '❌'} {texto}" + (f" ({detalle})" if not bien and detalle != "" else ""))
    if not bien:
        fallos.append(texto)


def nombres(plan=None):
    return [o["nombre"] for o in (plan or plan_sesion.leer())["objetos"]]


def probar():
    print("Planes con nombre:")
    plan_sesion.anadir("M 31", 0.712, 41.27, "Galaxia")
    try:
        plan_sesion.nuevo("Cisne")
        comprobar("sin nombre y con objetos no se cambia de plan", False)
    except PermissionError:
        comprobar("sin nombre y con objetos no se cambia de plan", True)
    plan_sesion.nombrar("Otoño")
    comprobar("nombrar guarda la copia", os.path.exists(os.path.join("datos", "planes", "otono.json")))
    plan_sesion.anadir("M 33", 1.564, 30.66, "Galaxia")
    plan_sesion.guardar_ajustes({"altura_minima": 35})
    plan_sesion.nuevo("Burbuja y M52")
    comprobar("el plan nuevo empieza vacío", nombres() == [] and plan_sesion.leer()["nombre"] == "Burbuja y M52")
    o, __ = plan_sesion.anadir("Burbuja y M52", 23.298, 60.52, giro=-178)
    plan_sesion.guardar_ajustes({"altura_minima": 20})
    lista = plan_sesion.planes()
    comprobar("dos planes guardados, el activo primero", [p["nombre"] for p in lista] == ["Burbuja y M52", "Otoño"] and lista[0]["activo"], lista)
    comprobar("cuenta los objetos de cada uno", [p["total"] for p in lista] == [1, 2], lista)
    plan_sesion.abrir("otoño")
    plan = plan_sesion.leer()
    comprobar("abrir trae sus objetos (al día: M 33 se añadió después de nombrarlo)", nombres(plan) == ["M 31", "M 33"], nombres(plan))
    comprobar("y sus ajustes", plan["ajustes"]["altura_minima"] == 35, plan["ajustes"])
    plan_sesion.abrir("Burbuja y M52")
    plan = plan_sesion.leer()
    comprobar("volver al otro: su objeto con el giro y sus ajustes",
              nombres(plan) == ["Burbuja y M52"] and plan["objetos"][0]["giro"] == 182.0 and plan["ajustes"]["altura_minima"] == 20.0,
              plan["objetos"])
    try:
        plan_sesion.nombrar("OTOÑO")
        comprobar("no se repiten nombres", False)
    except ValueError:
        comprobar("no se repiten nombres", True)
    plan_sesion.nombrar("Cefeo")
    comprobar("renombrar mueve la copia", sorted(os.listdir(os.path.join("datos", "planes"))) == ["cefeo.json", "otono.json"],
              os.listdir(os.path.join("datos", "planes")))
    plan_sesion.borrar_plan("Cefeo")
    plan = plan_sesion.leer()
    comprobar("borrar el activo lo deja sin nombre y con sus objetos", plan["nombre"] == "" and nombres(plan) == ["Burbuja y M52"])
    comprobar("y sin su copia", [p["nombre"] for p in plan_sesion.planes()] == ["Otoño"])
    plan_sesion.abrir("Otoño", descartar=True)
    comprobar("descartar el sin nombre a propósito", nombres() == ["M 31", "M 33"])
    try:
        plan_sesion.abrir("No existe")
        comprobar("abrir uno que no existe da error", False)
    except ValueError:
        comprobar("abrir uno que no existe da error", True)


class MosaicoFalso:
    """Lo justo de mosaico.TrabajoMosaico: hace sus teselas en un hilo (una cada 0,3 s)."""
    def __init__(self, fallan=0):
        self.en_curso = False
        self.teselas = []
        self.resultado = ""
        self.archivo_galeria = ""
        self.mensaje = ""
        self.fallan = fallan
        self._parar = threading.Event()
        self._pausa = threading.Event()
        self.llamada = None

    @property
    def pausado(self):
        return self._pausa.is_set()

    def pausar(self):
        self._pausa.set()

    def reanudar(self):
        self._pausa.clear()

    def detener(self):
        self._parar.set()

    def iniciar(self, nombre, ra, dec, filas, columnas, solape, fotos, **kw):
        self.llamada = dict(nombre=nombre, ra=ra, dec=dec, filas=filas, columnas=columnas, solape=solape, fotos=fotos, **kw)
        self.teselas = [{"i": i, "estado": "prevista"} for i in range(filas * columnas)]
        self.en_curso = True
        self._parar.clear()

        def hilo():
            self.resultado = "terminado"
            for t in self.teselas:
                while self._pausa.is_set() and not self._parar.is_set():
                    time.sleep(0.05)
                if self._parar.is_set():
                    self.resultado = "detenido"
                    break
                time.sleep(0.3)
                t["estado"] = "fallida" if t["i"] < self.fallan else "hecha"
            if self.resultado == "terminado":
                self.archivo_galeria = "Mosaico_prueba.jpg"
            self.en_curso = False
        threading.Thread(target=hilo, daemon=True).start()


def probar_mosaico():
    print("Objetos que son un mosaico:")
    comprobar("rejilla válida", plan_sesion._mosaico({"filas": "2", "columnas": 3, "solape_pct": 90}) == {"filas": 2, "columnas": 3, "solape_pct": 60.0})
    comprobar("1×1 o 7×1 no son mosaicos", plan_sesion._mosaico({"filas": 1, "columnas": 1}) is None and plan_sesion._mosaico({"filas": 7, "columnas": 1}) is None)
    plan_sesion.abrir("Otoño", descartar=True)
    plan_sesion.nuevo("Mosaicos", descartar=True)
    o, dup = plan_sesion.anadir("Burbuja y pinzas", 23.3, 60.5, fotos=10)
    o, dup = plan_sesion.anadir("Burbuja y pinzas", 23.35, 60.6, fotos=12, mosaico={"filas": 2, "columnas": 2, "solape_pct": 20})
    comprobar("añadir el mosaico a una entrada que ya estaba la cambia", dup == "actualizado" and o["mosaico"]["filas"] == 2
              and o["fotos"] == 12 and abs(o["ra_h"] - 23.35) < 1e-9, o)
    comprobar("4 teselas", plan_sesion.teselas(o) == 4)
    tpf = plan_sesion.tiempo_por_foto_objeto(o, 10.0)
    dur = o["fotos"] * tpf + plan_sesion.FIJO_POR_OBJETO_S
    comprobar("el planificador le reserva lo que dura", abs(dur - 4 * (12 * 10.0 + plan_sesion.FIJO_POR_OBJETO_S)) < 1e-6, dur)

    def ejecutar(falso, accion=None):
        t = plan_sesion.TrabajoPlan()
        t.deps = SimpleNamespace(iniciar_mosaico=falso.iniciar, trabajo_mosaico=falso, decir=lambda x: None)
        plan_sesion.cambiar_estado(o["id"], "pendiente")
        plan = plan_sesion.leer()
        obj = next(x for x in plan["objetos"] if x["id"] == o["id"])
        if accion:
            threading.Timer(0.5, accion, args=(t,)).start()
        detenido = False
        try:
            t._fotografiar_mosaico(plan, obj, obj["ra_h"], obj["dec_deg"])
        except plan_sesion.PlanDetenido:
            detenido = True
        return t, detenido, next(x for x in plan_sesion.leer()["objetos"] if x["id"] == o["id"])

    falso = MosaicoFalso()
    t, detenido, final = ejecutar(falso)
    comprobar("lanza el mosaico con su rejilla y sus fotos por tesela",
              falso.llamada and falso.llamada["filas"] == 2 and falso.llamada["fotos"] == 12 and falso.llamada["centrar"] is True, falso.llamada)
    comprobar("todas las teselas: hecho", final["estado"] == "hecho" and final["resultado"]["teselas"] == "4/4"
              and final["resultado"]["archivo"] == "Mosaico_prueba.jpg" and t.hechos_noche == 1, final)
    t, detenido, final = ejecutar(MosaicoFalso(fallan=1))
    comprobar("una tesela fallida: pendiente con lo hecho", final["estado"] == "pendiente" and final["resultado"]["teselas"] == "3/4"
              and final["intentos"] == 1, final)
    pausado = {}

    def pausar_y_seguir(t):
        t._pausa.set()
        time.sleep(0.6)
        pausado["mosaico"] = t.deps.trabajo_mosaico.pausado
        t._pausa.clear()
    falso = MosaicoFalso()
    t, detenido, final = ejecutar(falso, pausar_y_seguir)
    comprobar("la pausa del plan pausa el mosaico y reanudar lo sigue", pausado.get("mosaico") is True and final["estado"] == "hecho", (pausado, final))
    t, detenido, final = ejecutar(MosaicoFalso(), lambda t: t._cancelar.set())
    comprobar("detener el plan detiene el mosaico", detenido and final["estado"] == "pendiente" and final["motivo"] == "detenido", final)


def probar_desactivar():
    print("Objetos desactivados:")
    plan_sesion.nuevo("Desactivar", descartar=True)
    a, __ = plan_sesion.anadir("M 31", 0.712, 41.27)
    b, __ = plan_sesion.anadir("M 33", 1.564, 30.66)
    plan_sesion.editar(b["id"], activo=False)
    objetos = plan_sesion.leer()["objetos"]
    comprobar("se guarda desactivado y lo demás sigue activo", [o["activo"] for o in objetos] == [True, False], objetos)
    comprobar("al empezar la noche solo cuenta el activo", plan_sesion.preparar_noche() == 1)

    class VisFalsa:
        def __init__(self, objetos):
            from astropy.time import Time
            import astropy.units as u
            self.ahora = Time("2026-12-10T20:00:00")
            self.inicio, self.fin = self.ahora, self.ahora + 8 * u.hour
            self.por_id = {o["id"]: {"sube": True, "desde": self.inicio, "hasta": self.fin, "t_max": self.inicio + 4 * u.hour}
                           for o in objetos}

        def altura_en(self, id_, t):
            return 45.0
    prog = plan_sesion.simular(objetos, VisFalsa(objetos), lambda o: 10.0)
    ids = [t["id"] for t in prog["tramos"]] + [n["id"] for n in prog["no_programados"]]
    comprobar("el planificador se salta el desactivado", a["id"] in ids and b["id"] not in ids, ids)
    plan_sesion.editar(a["id"], activo=False)
    t = plan_sesion.TrabajoPlan()
    try:
        t.iniciar(SimpleNamespace(otro_trabajo_en_curso=lambda: None))
        comprobar("con todo desactivado no empieza y lo dice", False)
    except RuntimeError as e:
        comprobar("con todo desactivado no empieza y lo dice", "desactivad" in str(e), e)


def probar_a_otro_plan():
    print("Añadir a un plan guardado que no es el activo:")
    plan_sesion.nuevo("Primavera", descartar=True)
    plan_sesion.nuevo("Verano")
    o, dup = plan_sesion.anadir("M 13", 16.695, 36.46, en_plan="primavera")
    comprobar("va al fichero de ese plan", [p["total"] for p in plan_sesion.planes() if p["nombre"] == "Primavera"] == [1])
    comprobar("y el activo no cambia", plan_sesion.leer()["nombre"] == "Verano" and nombres() == [])
    o, dup = plan_sesion.anadir("M 13", 16.695, 36.46, en_plan="Primavera")
    comprobar("repetido en ese plan, no se duplica", dup is True)
    plan_sesion.abrir("Primavera")
    comprobar("al abrirlo está", nombres() == ["M 13"])
    try:
        plan_sesion.anadir("M 92", 17.28, 43.14, en_plan="No existe")
        comprobar("a un plan que no existe da error", False)
    except ValueError:
        comprobar("a un plan que no existe da error", True)


def main():
    carpeta = tempfile.mkdtemp(prefix="planes_")
    os.chdir(carpeta)
    try:
        probar()
        probar_mosaico()
        probar_desactivar()
        probar_a_otro_plan()
    finally:
        os.chdir(RAIZ)
        shutil.rmtree(carpeta, ignore_errors=True)
    print()
    if fallos:
        print(f"❌ {len(fallos)} comprobaciones fallidas: {', '.join(fallos)}")
        return 1
    print("✅ Planes correctos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
