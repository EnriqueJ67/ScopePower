# herramientas/probar_esta_noche.py
#
# Prueba de «Esta noche» con objetos sin posición (NaN), como la lista que el 31-dic-2026 no se pudo
# pintar en el campo: el navegador rechaza un JSON con NaN y se quedaba vacía. Sin red ni equipo.
#
#   - Un cometa sin AR/Dec se quita de la lista y los demás salen, con JSON válido.
#   - Sin ninguna altura válida se da un error que se entiende, no una lista vacía.
#   - Un cuerpo del MPC sin posición no llega a la lista ni al GoTo.
#   - La línea vacía que traía de verdad el fichero del MPC del 28-dic-2026 se ignora al cargar.
#
#   python herramientas\probar_esta_noche.py
#
# Sale con código 0 si todo pasa y 1 si no.

import json
import os
import sys
import tempfile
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

    print("Línea vacía real del MPC (28-dic-2026):")
    vacia = ",e,0,0,0,0.00,Inf,0.0000,NaN,01/01.5/****,2000,g  9.0,4.0"
    buena = "1P/Halley,e,162.1951,59.0747,112.2128,17.9286,0.0129,0.9679,40.0000,07/28.0/2061,2000,g  4.0,4.0"
    carpeta = cuerpos_menores.CARPETA
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "cometas.txt"), "w", encoding="latin-1") as f:
            f.write(f"# prueba\n{vacia}\n{buena}\n")
        cuerpos_menores.CARPETA = tmp
        try:
            nombres = [c["nombre"] for c in cuerpos_menores.cargar(forzar=True)]
            comprobar(nombres == ["1P/Halley"], f"se ignora y queda el cometa bueno: {nombres}")
            lista = cuerpos_menores.brillantes(*LUGAR, cuando=AHORA.to_datetime(), mag_max=99)
            comprobar([o["nombre"] for o in lista] == ["1P/Halley"], "«Esta noche» recibe solo el bueno")
        finally:
            cuerpos_menores.CARPETA = carpeta
            cuerpos_menores.cargar(forzar=True)

    print("TODO CORRECTO" if not FALLOS else f"{len(FALLOS)} FALLOS")
    return 1 if FALLOS else 0


if __name__ == "__main__":
    sys.exit(main())
