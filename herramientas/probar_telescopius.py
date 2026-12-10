# herramientas/probar_telescopius.py
#
# Prueba sin red de la importación de Telescopius al plan de la noche (telescopius.py):
#
#   - El CSV exportado de una lista, con sus rarezas reales (filas copiadas de una exportación:
#     comilla de los segundos sin escapar, º en vez de °, notas con saltos de línea, campos
#     vacíos, saltos de línea mezclados), también con «;» como separador.
#   - Lo que no es un CSV de Telescopius da un error claro.
#   - Las listas por la API, con una sesión falsa: clave en la cabecera, coordenadas en horas
#     y grados, clave mala y sin red.
#   - Al importar al plan, cada objeto lleva su giro y conserva las coordenadas del encuadre.
#
#   python herramientas\probar_telescopius.py
#
# Sale con código 0 si todo pasa y 1 si no.

import os
import sys
import shutil
import tempfile

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import requests          # noqa: E402
import telescopius       # noqa: E402

fallos = []


def comprobar(nombre, bien, detalle=""):
    print(f"  {'✅' if bien else '❌'} {nombre}" + (f" ({detalle})" if detalle and not bien else ""))
    if not bien:
        fallos.append(nombre)


def cerca(a, b, tol=1e-4):
    return a is not None and abs(a - b) < tol


CABECERA = ("Catalogue Entry,Familiar Name,Alternative Entries,Type,Constellation,"
            "Right Ascension (j2000),Declination (j2000),Magnitude,Size,"
            "Surface Brightness (mag/arcsec2),Rises over 30º,Transit Time,Sets below 30º,"
            "Maximum Altitude,Position Angle (East),Next Opposition,Notes,"
            "Right Ascension (jNow),Declination (jNow),Label")
# Filas como las de una exportación real (de las pruebas de Touch-N-Stars)
FILA_IC1396 = ('IC 1396,Elephant Trunk,"CL COLLINDER 439,CL TRUMPLER 37,CTB 105,OCL 222,OCL 222.0",'
               "Emission Nebula,Cepheus,21h 38' 59\"\",57º 30' 50\"\",,2.4º,,18:09 hr,01:25 hr,08:53 hr,"
               "80.5617º,,August 16,,21h 39' 48\"\",57º 38' 06\"\",Elephant Trunk")
FILA_M33 = ('M 33,Triangulum Galaxy,"NGC 598,MCG +05-04-069,PGC 5818,UGC 1117",Spiral Galaxy,Triangulum,'
            "01h 33' 51\"\",30º 39' 37\"\",5.70,1º,22.70,00:11 hr,05:19 hr,10:32 hr,72.5755º,35.5º,October 18,"
            "\"Focal length 750mm\nBarlow/reducer: 0.75x\",01h 35' 21\"\",30º 47' 45\"\",Triangulum Galaxy")
FILA_SUR = ("NGC 253,Sculptor Galaxy,,Barred Spiral Galaxy,Sculptor,00h 47' 33\"\",-25º 17' 18\"\",7.1,27',,,,,,52,,,,,")
FILA_MALA = "Roto,,,,,xx,yy,,,,,,,,,,,,,"


def probar_csv():
    print("CSV exportado:")
    texto = "﻿" + CABECERA + "\r\n" + "\n".join([FILA_IC1396, FILA_M33, FILA_SUR, FILA_MALA]) + "\n\n"
    objetos, malas = telescopius.leer_csv(texto)
    comprobar("3 objetos y 1 fila sin coordenadas", len(objetos) == 3 and malas == ["Roto"], f"{len(objetos)} {malas}")
    ic, m33, sur = objetos
    comprobar("IC 1396: RA 21h 38m 59s", cerca(ic["ra_h"], 21 + 38 / 60 + 59 / 3600), ic["ra_h"])
    comprobar("IC 1396: Dec +57° 30′ 50″", cerca(ic["dec_deg"], 57 + 30 / 60 + 50 / 3600), ic["dec_deg"])
    comprobar("IC 1396: tipo nebulosa y 2,4° = 144′, sin giro", ic["tipo"] == "Nebulosa" and cerca(ic["tamano_arcmin"], 144)
              and "giro" not in ic, ic)
    comprobar("M 33: galaxia con giro 35,5° y notas de dos líneas", m33["tipo"] == "Galaxia" and cerca(m33.get("giro"), 35.5)
              and "\n" in m33.get("notas", ""), m33)
    comprobar("M 33: nombre de catálogo y nombre común", m33["nombre"] == "M 33" and m33.get("nombre_comun") == "Triangulum Galaxy")
    comprobar("NGC 253: declinación negativa y 27′", cerca(sur["dec_deg"], -(25 + 17 / 60 + 18 / 3600)) and cerca(sur["tamano_arcmin"], 27), sur)
    comprobar("NGC 253: giro sin º", cerca(sur.get("giro"), 52))

    texto = ("Catalogue Entry;Familiar Name;Right Ascension (j2000);Declination (j2000);Position Angle (East)\r\n"
             "M 33;Triangulum Galaxy;01h 33' 51\";30º 39' 37\";\"33,25\"\n")
    objetos, _ = telescopius.leer_csv(texto)
    comprobar("separador «;» y decimal con coma", len(objetos) == 1 and cerca(objetos[0].get("giro"), 33.25), objetos)

    for nombre, texto in [("vacío", ""), ("sin columnas de coordenadas", "Catalogue Entry,Type\nM 33,Galaxy\n"),
                          ("sin filas válidas", CABECERA + "\n" + FILA_MALA + "\n")]:
        try:
            telescopius.leer_csv(texto)
            comprobar(f"{nombre}: error claro", False, "no falló")
        except telescopius.ErrorTelescopius as e:
            comprobar(f"{nombre}: error claro", bool(str(e)))


class Respuesta:
    def __init__(self, codigo, datos):
        self.status_code, self._datos = codigo, datos

    def json(self):
        return self._datos


class SesionFalsa:
    def __init__(self, respuestas, fallar=False):
        self.respuestas, self.fallar, self.pedidas = respuestas, fallar, []

    def get(self, url, headers=None, timeout=None):
        self.pedidas.append((url, headers))
        if self.fallar:
            raise requests.ConnectionError("sin red")
        if headers.get("Authorization") != "Key buena1234":
            return Respuesta(401, {"error": "Invalid API Key"})
        ruta = url.replace(telescopius.URL_API, "")
        return Respuesta(200, self.respuestas[ruta]) if ruta in self.respuestas else Respuesta(404, {})


def probar_api():
    print("API:")
    sesion = SesionFalsa({
        "/targets/lists": [{"id": 123, "name": "Otoño", "count": 2}, {"id": "abc", "name": "Mosaicos"}],
        "/targets/lists/123": {"id": 123, "name": "Otoño", "objects": [
            {"name": "M 31", "coordinates": {"ra": 0.712, "dec": 41.27}, "types": ["Spiral Galaxy"], "position_angle": 35},
            {"main_name": "NGC 7000", "coordinates": {"ra": 20.98, "dec": 44.33}, "type": "Emission Nebula"},
            {"name": "sin coordenadas"}]},
    })
    l = telescopius.listas("buena1234", sesion)
    comprobar("listas con su nombre y número", l == [{"id": "123", "nombre": "Otoño", "n": 2}, {"id": "abc", "nombre": "Mosaicos", "n": None}], l)
    comprobar("la clave va en Authorization: Key", sesion.pedidas[0][1]["Authorization"] == "Key buena1234")
    objetos, malas = telescopius.objetos_lista("buena1234", "123", sesion)
    comprobar("objetos de la lista con coordenadas", [o["nombre"] for o in objetos] == ["M 31", "NGC 7000"] and malas == ["sin coordenadas"],
              f"{objetos} {malas}")
    comprobar("M 31: RA en horas, giro 35 y galaxia", cerca(objetos[0]["ra_h"], 0.712) and objetos[0].get("giro") == 35
              and objetos[0]["tipo"] == "Galaxia", objetos[0])
    for nombre, fn in [("clave mala", lambda: telescopius.listas("mala12345", sesion)),
                       ("sin clave", lambda: telescopius.listas("", sesion)),
                       ("sin red", lambda: telescopius.listas("buena1234", SesionFalsa({}, fallar=True))),
                       ("lista que ya no está", lambda: telescopius.objetos_lista("buena1234", "999", sesion)),
                       ("id de lista raro", lambda: telescopius.objetos_lista("buena1234", "../x", sesion))]:
        try:
            fn()
            comprobar(f"{nombre}: error claro", False, "no falló")
        except telescopius.ErrorTelescopius as e:
            comprobar(f"{nombre}: error claro", bool(str(e)), str(e))


def probar_plan():
    print("Al plan de la noche:")
    import plan_sesion
    objetos, malas = telescopius.leer_csv(CABECERA + "\n" + FILA_M33 + "\n" + FILA_SUR + "\n")
    r = plan_sesion.importar({"objetos": objetos}, lambda nombre: None)
    plan = plan_sesion.leer()
    m33 = next(o for o in plan["objetos"] if o["nombre"] == "M 33")
    comprobar("importados los dos", r["anadidos"] == 2 and not r["no_encontrados"], r)
    comprobar("M 33 con su giro y las coordenadas del encuadre", m33["giro"] == 35.5 and cerca(m33["ra_h"], 1 + 33 / 60 + 51 / 3600), m33)
    comprobar("NGC 253 con giro 52", next(o for o in plan["objetos"] if o["nombre"] == "NGC 253")["giro"] == 52.0)
    plan_sesion.editar(m33["id"], giro=None)
    comprobar("el giro se puede quitar", plan_sesion.leer()["objetos"][0]["giro"] is None)
    r = plan_sesion.importar({"objetos": objetos}, lambda nombre: None)
    comprobar("reimportar: duplicados, y el giro vuelve si faltaba", r["duplicados"] == 2 and plan_sesion.leer()["objetos"][0]["giro"] == 35.5, r)
    o, dup = plan_sesion.anadir("M 42", 5.588, -5.39, "Nebulosa")
    comprobar("un objeto añadido a mano no tiene giro", not dup and o["giro"] is None)


def main():
    carpeta = tempfile.mkdtemp(prefix="scopepower_telescopius_")
    os.chdir(carpeta)
    try:
        probar_csv()
        probar_api()
        probar_plan()
    finally:
        os.chdir(RAIZ)
        shutil.rmtree(carpeta, ignore_errors=True)
    print()
    if fallos:
        print(f"❌ {len(fallos)} comprobaciones fallidas: {', '.join(fallos)}")
        return 1
    print("✅ Telescopius correcto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
