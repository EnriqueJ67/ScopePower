# herramientas/probar_planes.py
#
# Prueba sin red ni equipo de los planes con nombre (plan_sesion.py):
#
#   - Poner nombre al plan activo guarda su copia en datos/planes, y cada cambio la mantiene al día.
#   - Un plan nuevo empieza vacío; abrir otro trae sus objetos y sus ajustes.
#   - Un plan sin nombre con objetos no se pierde: cambiar de plan pide nombrarlo antes.
#   - Renombrar mueve la copia; no se repiten nombres; borrar el activo lo deja sin nombre.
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


def main():
    carpeta = tempfile.mkdtemp(prefix="planes_")
    os.chdir(carpeta)
    try:
        probar()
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
