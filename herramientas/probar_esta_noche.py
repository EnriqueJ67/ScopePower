# herramientas/probar_esta_noche.py
#
# Prueba de «Esta noche» con objetos sin posición (NaN), como la lista que el 31-dic-2026 no se pudo
# pintar en el campo: el navegador rechaza un JSON con NaN y se quedaba vacía. Sin red ni equipo.
#
#   - Un cometa sin AR/Dec se quita de la lista y los demás salen, con JSON válido.
#   - Sin ninguna altura válida se da un error que se entiende, no una lista vacía.
#   - Un cuerpo del MPC sin posición no llega a la lista ni al GoTo.
#
#   python herramientas\probar_esta_noche.py
#
# Sale con código 0 si todo pasa y 1 si no.

import json
import os
import sys
import types

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import datos_iers                     # noqa: E402
import cuerpos_menores                # noqa: E402
import esta_noche                     # noqa: E402
from astropy.time import Time         # noqa: E402

NAN = float("nan")
LUGAR = (40.0, -3.0, 600)
AHORA = Time("2026-12-31T18:15:00")
FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def cometa(nombre, ra_h, dec_deg):
    return {"id": nombre, "nombre": nombre, "nombre_alt": "", "tipo": "Cometa", "ra_h": ra_h, "dec_deg": dec_deg, "mag": 8.0,
            "tamano_arcmin": None, "constelacion": "", "popularidad": 4, "descripcion": ""}


def main():
    datos_iers.configurar()
    brillantes = cuerpos_menores.brillantes

    print("Un cometa sin posición entre los demás objetos:")
    cuerpos_menores.brillantes = lambda *a, **k: [cometa("Malo", NAN, NAN), cometa("Bueno", 5.0, 30.0)]
    datos = esta_noche.calcular(*LUGAR, ahora=AHORA)
    ids = [o["id"] for o in datos["objetos"]]
    comprobar("Malo" not in ids and "Bueno" in ids and "M42" in [i.replace(" ", "") for i in ids],
              f"se quita solo el malo ({len(ids)} objetos)")
    try:
        json.dumps(datos, allow_nan=False)
        comprobar(True, "el JSON es válido para el navegador")
    except ValueError as e:
        comprobar(False, f"el JSON lleva NaN: {e}")

    print("Ninguna altura válida:")
    cuerpos_menores.brillantes = lambda *a, **k: []
    try:
        esta_noche.calcular(LUGAR[0], LUGAR[1], NAN, ahora=AHORA)
        comprobar(False, "no ha avisado")
    except ValueError as e:
        comprobar("ubicación" in str(e), f"avisa: {e}")

    print("Cuerpo del MPC sin posición:")
    cuerpos_menores.brillantes = brillantes
    entrada = {"nombre": "C/2026 X1 (Prueba)", "tipo": "cometa", "linea": "prueba"}
    cuerpo = types.SimpleNamespace(compute=lambda obs: None, mag=8.0, a_ra=NAN, a_dec=NAN, earth_distance=1.0, alt=NAN)
    import ephem
    leer, cargar, buscar = ephem.readdb, cuerpos_menores.cargar, cuerpos_menores.buscar
    ephem.readdb = lambda linea: cuerpo
    cuerpos_menores.cargar, cuerpos_menores.buscar = (lambda: [entrada]), (lambda nombre: entrada)
    try:
        comprobar(cuerpos_menores.brillantes(*LUGAR) == [], "no entra en la lista")
        comprobar(cuerpos_menores.coordenadas(entrada["nombre"], *LUGAR) is None, "el GoTo no recibe coordenadas")
    finally:
        ephem.readdb, cuerpos_menores.cargar, cuerpos_menores.buscar = leer, cargar, buscar

    print("TODO CORRECTO" if not FALLOS else f"{len(FALLOS)} FALLOS")
    return 1 if FALLOS else 0


if __name__ == "__main__":
    sys.exit(main())
