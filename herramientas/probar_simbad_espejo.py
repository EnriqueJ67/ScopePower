# herramientas/probar_simbad_espejo.py
#
# Prueba, sin red, del cambio de servidor de SIMBAD en anotaciones.objetos_simbad:
#   - si el CDS (Estrasburgo) falla, se usa el espejo de Harvard y se recuerda,
#     y la siguiente consulta va directa a Harvard,
#   - si fallan todos, devuelve None (no []), para que la galería lo reintente,
#   - sin red, también None,
#   - si SIMBAD responde sin objetos, [] (no se reintenta).
# Se sustituyen la consulta y la comprobación de red: no hace falta Internet.
#
# Uso:
#   python herramientas\probar_simbad_espejo.py

import os
import sys

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import anotaciones                       # noqa: E402

CDS, HARVARD = "simbad.cds.unistra.fr", "simbad.harvard.edu"


def main():
    from astroquery.simbad import Simbad
    llamadas = []
    caidos = set()
    respuesta = [{"nombre": "IC 1848", "ra": 42.8, "dec": 60.4}]

    def consulta(ruta_ini, ruta_fits, mag_max=12.0):
        llamadas.append(Simbad.server)
        if Simbad.server in caidos:
            raise RuntimeError("No working capabilities endpoint provided")
        return [dict(o) for o in respuesta] if respuesta else None

    anotaciones.obtener_objetos_simbad = consulta
    anotaciones.hay_internet = lambda *a, **k: True
    fallos = []

    def comprobar(nombre, resultado, esperado, servidores, servidor_final):
        ok = (resultado == esperado if esperado is None or esperado == [] else
              resultado is not None and [o["nombre"] for o in resultado] == [o["nombre"] for o in esperado]
              and all(o.get("fuente") == "simbad" for o in resultado))
        ok = ok and llamadas == servidores and anotaciones._servidor_simbad == servidor_final
        print(f"{'✅' if ok else '❌'} {nombre}: servidores {llamadas}, ahora {anotaciones._servidor_simbad}, "
              f"resultado {None if resultado is None else len(resultado)}")
        if not ok:
            fallos.append(nombre)
        llamadas.clear()

    anotaciones._servidor_simbad = CDS
    comprobar("CDS bien", anotaciones.objetos_simbad("x.ini", "x.fits"), respuesta, [CDS], CDS)
    caidos.add(CDS)
    comprobar("CDS caído → Harvard", anotaciones.objetos_simbad("x.ini", "x.fits"), respuesta, [CDS, HARVARD], HARVARD)
    comprobar("después, directo a Harvard", anotaciones.objetos_simbad("x.ini", "x.fits"), respuesta, [HARVARD], HARVARD)
    caidos.add(HARVARD)
    comprobar("todos caídos → None", anotaciones.objetos_simbad("x.ini", "x.fits"), None, [HARVARD, CDS], HARVARD)
    caidos.clear()
    respuesta = []
    comprobar("SIMBAD sin objetos → []", anotaciones.objetos_simbad("x.ini", "x.fits"), [], [HARVARD], HARVARD)
    anotaciones.hay_internet = lambda *a, **k: False
    comprobar("sin red → None", anotaciones.objetos_simbad("x.ini", "x.fits"), None, [], HARVARD)

    if fallos:
        print("❌ FALLOS: " + "; ".join(fallos))
        sys.exit(1)
    print("✅ SIMBAD cambia de servidor bien")


if __name__ == "__main__":
    main()
