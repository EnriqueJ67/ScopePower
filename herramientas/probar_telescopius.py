# herramientas/probar_telescopius.py
#
# Prueba sin red de la importación de Telescopius al plan de la noche (telescopius.py):
#
#   - El CSV exportado de una lista, con sus rarezas reales (filas copiadas de una exportación:
#     comilla de los segundos sin escapar, º en vez de °, notas con saltos de línea, campos
#     vacíos, saltos de línea mezclados) y otra real con las cabeceras en español, también con «;» como separador.
#   - Lo que no es un CSV de Telescopius da un error claro.
#   - Las listas por la API, con una sesión falsa: clave en la cabecera, coordenadas en horas
#     y grados, clave mala y sin red.
#   - Los cúmulos con nebulosa entran como nebulosa; cometas, asteroides, planetas y la Luna, con
#     sus efemérides (y si no se pueden calcular, no entran); el Sol, nunca.
#   - El plan apunta a donde está el cometa ahora, y si no puede saberlo no mueve el telescopio.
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
import cuerpos_menores   # noqa: E402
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


# Exportación real del 28-dic-2026 con la web en español (cabeceras traducidas, tipos en inglés)
CSV_REAL = """Entrada de catálogo,Nombre común,Entradas alternativas,Tipo,Constelación,Ascensión recta (j2000),Declinación (j2000),Magnitud,Tamaño,Brillo superficial (mag/arcsec2),Sale por encima de 30º,Hora de tránsito,Se oculta por debajo de 30º,Altitud máxima,Ángulo de Rotación (Este),Próxima oposición,Notas,Ascensión recta (jNow),Declinación (jNow),Etiqueta
NGC 2239,Satellite Cluster,"NGC 2244,OCL 515,OCL 515.0,C 50,CL MELOTTE 47",Herbig Haro Object,Monoceros,"6h 32' 11\"\"\","4º 54' 50\"\"\",4.80,28' x 28',20.30,21:27 hr,01:05 hr,04:43 hr,55.4364º,,Diciembre 29,,"6h 33' 37\"\"\","4º 53' 33\"\"\",Satellite Cluster
Ceres,Ceres,"1 Ceres,(1) Ceres,1",Dwarf Planet,Gemini,"7h 27' 30\"\"\","28º 56' 19\"\"\",6.90,"0.8\"\"\",6.11,21:07 hr,02:00 hr,06:53 hr,79.4697º,,,,"7h 29' 11\"\"\","28º 52' 55\"\"\",Ceres
Jupiter,,,Planet,Leo,"9h 55' 14\"\"\","13º 37' 34\"\"\",-2.39,"41\"\"\",5.44,00:20 hr,04:28 hr,08:35 hr,64.0501º,,,,"9h 56' 42\"\"\","13º 29' 50\"\"\",Jupiter
Moon,,,Moon,Sextans,"10h 37' 20\"\"\","6º 08' 13\"\"\",-11.15,32',4.99,02:06 hr,05:42 hr,09:10 hr,52.6791º,,,,"10h 38' 44\"\"\","5º 59' 47\"\"\",Moon
29P/Schwassmann-Wachmann,29P/Schwassmann-Wachmann,29P,Comet,Corvus,"12h 52' 50\"\"\","-13º 58' 32\"\"\",16.05,,,05:29 hr,07:25 hr,09:21 hr,36.3938º,,,,"12h 54' 15\"\"\","-14º 07' 19\"\"\",29P/Schwassmann-Wachmann
C/2025 Y1 (ATLAS),C/2025 Y1 (ATLAS),K25Y010,Comet,Libra,"15h 18' 59\"\"\","-7º 53' 57\"\"\",15.53,,,07:12 hr,09:51 hr,12:33 hr,42.5262º,,,,"15h 20' 26\"\"\","-7º 59' 46\"\"\",C/2025 Y1 (ATLAS)
M 16,Eagle Nebula,"NGC 6611,IC 4703,LBN 67",HII Region,Serpens,"18h 18' 45\"\"\","-13º 47' 31\"\"\",6.00,7',18.90,10:51 hr,12:54 hr,14:53 hr,36.7758º,90,Junio 26,,"18h 20' 17\"\"\","-13º 46' 45\"\"\",Eagle Nebula
Sun,,,Sun,Sagittarius,"18h 28' 05\"\"\","-23º 16' 51\"\"\",-26.74,33',-10.55,08:21 hr,13:03 hr,17:45 hr,27.2992º,,,,"18h 29' 44\"\"\","-23º 15' 43\"\"\",Sun
161P/Hartley-IRAS,161P/Hartley-IRAS,161P,Comet,Vulpecula,"19h 05' 58\"\"\","25º 09' 29\"\"\",11.62,,,08:54 hr,13:41 hr,18:23 hr,75.7278º,,,,"19h 07' 05\"\"\","25º 12' 04\"\"\",161P/Hartley-IRAS
Pluto,Pluto,"134340 Pluto,(134340) Pluto,134340",Dwarf Planet,Capricornus,"20h 29' 07\"\"\","-23º 24' 58\"\"\",14.60,"0.1\"\"\",9.11,,15:04 hr,,27.2404º,,,,"20h 30' 42\"\"\","-23º 19' 29\"\"\",Pluto
NGC 7380,,"OCL 244,OCL 244.0",Open Cluster with Nebula,Cepheus,"22h 47' 16\"\"\","58º 07' 30\"\"\",7.20,11' x 11',22.30,10:55 hr,17:21 hr,23:43 hr,71.2055º,,Septiembre 3,,"22h 48' 21\"\"\","58º 16' 04\"\"\",NGC 7380
M 31,Andromeda Galaxy,"NGC 224,MCG +07-02-016",Spiral Galaxy,Andromeda,"0h 42' 44\"\"\","41º 16' 08\"\"\",3.40,3.2º x 1º,22.40,13:49 hr,19:17 hr,00:45 hr,88.0518º,35,Octubre 5,,"0h 44' 13\"\"\","41º 24' 59\"\"\",Andromeda Galaxy
"""


def probar_csv_real():
    print("CSV real de la web en español:")
    objetos, malas = telescopius.leer_csv(CSV_REAL.replace("\n", "\r\n"))
    por = {o["nombre"]: o for o in objetos}
    comprobar("los 12 objetos", len(objetos) == 12 and not malas, f"{len(objetos)} {malas}")
    comprobar("nebulosas: Herbig Haro, región HII y cúmulo con nebulosa", all(por[n]["tipo"] == "Nebulosa" for n in ("NGC 2239", "M 16", "NGC 7380")),
              {n: por[n]["tipo"] for n in ("NGC 2239", "M 16", "NGC 7380")})
    m31 = por["M 31"]
    comprobar("M 31: coordenadas, giro 35 y 3,2° × 1° = 192′", cerca(m31["ra_h"], 42 / 60 + 44 / 3600) and cerca(m31["dec_deg"], 41 + 16 / 60 + 8 / 3600)
              and m31.get("giro") == 35 and cerca(m31.get("tamano_arcmin"), 192), m31)
    comprobar("el Sol, la Luna y Júpiter se reconocen", [por[n].get("cuerpo") for n in ("Sun", "Moon", "Jupiter")] == ["sol", "luna", "jupiter"])
    comprobar("Ceres se busca también como «1 Ceres»", "1 Ceres" in por["Ceres"]["cuerpo"], por["Ceres"])
    comprobar("los tres cometas, por su nombre", all(por[n]["cuerpo"][0] == n for n in ("29P/Schwassmann-Wachmann", "C/2025 Y1 (ATLAS)", "161P/Hartley-IRAS")))
    comprobar("los de cielo profundo no se mueven", not any(por[n].get("cuerpo") for n in ("NGC 2239", "M 16", "NGC 7380", "M 31")))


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


# Elementos en formato xephem, como los que publica el MPC (dos «ATLAS» a propósito)
MPC_COMETAS = """# prueba
C/2023 A3 (Tsuchinshan-ATLAS),h,09/27.7405/2024,139.1109,21.5596,308.4925,1.000093,0.391423,2000,8.0,3.2
12P/Pons-Brooks,e,74.1914,255.8559,198.9890,17.2060,0.0138,0.954600,0.0000,04/21.1400/2024,2000,g 5.0,6.0
C/2024 G3 (ATLAS),e,116.8529,220.3373,108.1254,1000,0.0000312,0.99990630,0.0000,01/13.4270/2025,2000,g 6.0,4.0
C/2019 Y4 (ATLAS),e,45.3807,120.5716,177.4112,400,0.000123,0.99936,0.0000,05/31.0/2020,2000,g 7.0,4.0
"""
MPC_ASTEROIDES = """4 Vesta,e,7.1422,103.8027,151.5371,2.361593,0.2715887,0.09016760,169.4022,11/05.0/2025,2000,H 3.25,0.32
52 Europa,e,7.4782,128.5780,342.9640,3.0950,0.1810,0.11140,100.0,11/05.0/2025,2000,H 6.48,0.18
"""


def fila(nombre, comun, tipo, ra="01h 00' 00\"\"", dec="10º 00' 00\"\""):
    return f"{nombre},{comun},,{tipo},,{ra},{dec},,,,,,,,,,,,,"


def resolver_prueba(cuerpo):
    """Como el de ScopePower, sin Flask."""
    if isinstance(cuerpo, str):
        return {"nombre": cuerpo.capitalize(), "ra_h": 5.0, "dec_deg": 20.0, "tipo": "Planeta", "dinamico": "mars"}
    e = next((e for e in map(cuerpos_menores.buscar_seguro, cuerpo) if e), None)
    if e is None:
        return None
    ra, dec, info = cuerpos_menores.coordenadas(e["nombre"], 40.0, -3.0)
    return {"nombre": info["nombre"], "ra_h": ra, "dec_deg": dec, "tipo": "Cometa", "dinamico": "mpc:" + info["nombre"]}


def probar_tipos():
    print("Tipos:")
    for tipo, nuestro in [("Open Cluster with Nebulosity", "Nebulosa"), ("Open cluster + nebula", "Nebulosa"),
                          ("Cúmulo abierto con nebulosa", "Nebulosa"), ("Open Cluster", "Cúmulo abierto"),
                          ("Globular Cluster", "Cúmulo globular"), ("Planetary Nebula", "Nebulosa planetaria")]:
        comprobar(f"{tipo} → {nuestro}", telescopius.tipo_scopepower(tipo) == nuestro, telescopius.tipo_scopepower(tipo))
    for nombres, tipo, espera in [
            (["Moon"], "", "luna"), (["Júpiter"], "Planet", "jupiter"), (["Sun"], "Star", "sol"), (["The Sun"], "Sun", "sol"),
            (["C/2023 A3"], "", ["C/2023 A3"]), (["Pluto"], "Dwarf Planet", ["Pluto"]), (["Europa"], "Moon", [""]),
            ([], "Comet", [""]),
            (["NGC 7009", "Saturn Nebula"], "Planetary Nebula", None), (["CG 4"], "Cometary Globule", None),
            (["47 Tucanae"], "", None), (["C 14"], "", None), (["M 31"], "", None)]:
        r = telescopius.cuerpo_movil(nombres, tipo)
        comprobar(f"{nombres} «{tipo}» → {espera}", r == espera, r)


def probar_moviles():
    print("Lo que se mueve:")
    import plan_sesion
    from types import SimpleNamespace
    from astropy.time import Time
    cuerpos_menores.CARPETA = os.path.join(os.getcwd(), "mpc")
    os.makedirs(cuerpos_menores.CARPETA, exist_ok=True)
    for nf, texto in (("cometas.txt", MPC_COMETAS), ("asteroides.txt", MPC_ASTEROIDES)):
        with open(os.path.join(cuerpos_menores.CARPETA, nf), "w", encoding="latin-1") as f:
            f.write(texto)
    for nombre, espera in [("C/2023 A3", "C/2023 A3 (Tsuchinshan-ATLAS)"), ("C/2023 A3 Tsuchinshan-ATLAS", "C/2023 A3 (Tsuchinshan-ATLAS)"),
                           ("12P/Pons-Brooks", "12P/Pons-Brooks"), ("(4) Vesta", "4 Vesta"), ("Vesta", "4 Vesta"),
                           ("ATLAS", None), ("C/2023 A", None), ("Pluto", None), ("", None)]:
        e = cuerpos_menores.buscar_seguro(nombre)
        comprobar(f"buscar «{nombre}» → {espera}", (e and e["nombre"]) == espera, e)

    texto = "\n".join([CABECERA, FILA_M33, fila("C/2023 A3", "Tsuchinshan-ATLAS", "Comet", "", ""), fila("Mars", "", "Planet"),
                       fila("Sun", "", "Star"), fila("Pluto", "", "Dwarf Planet"), fila("ATLAS", "", "Comet")]) + "\n"
    objetos, malas = telescopius.leer_csv(texto)
    comprobar("un cometa sin coordenadas en el CSV no se pierde", len(objetos) == 6 and not malas, f"{len(objetos)} {malas}")
    objetos, omitidos = telescopius.situar_cuerpos(objetos, resolver_prueba)
    comprobar("entran M 33, el cometa y Marte", [o["nombre"] for o in objetos] == ["M 33", "C/2023 A3 (Tsuchinshan-ATLAS)", "Marte"], objetos)
    comprobar("no entran el Sol, Plutón ni un «ATLAS» a secas", [o["nombre"] for o in omitidos] == ["Sun", "Pluto", "ATLAS"]
              and all(o["motivo"] for o in omitidos), omitidos)
    sesion = SesionFalsa({"/targets/lists/7": {"objects": [
        {"name": "Moon", "type": "Moon"}, {"main_id": "C/2023 A3", "types": ["Comet"], "coordinates": None},
        {"name": "NGC 2244", "types": ["Open Cluster", "Open Cluster with Nebulosity"], "coordinates": {"ra": 6.53, "dec": 4.9}}]}})
    api, malas = telescopius.objetos_lista("buena1234", "7", sesion)
    comprobar("por la API, igual", [o.get("cuerpo") for o in api] == ["luna", ["C/2023 A3"], None] and api[2]["tipo"] == "Nebulosa"
              and not malas, f"{api} {malas}")

    plan_sesion.vaciar()
    plan_sesion.anadir("C/2023 A3 (Tsuchinshan-ATLAS)", 1.0, 10.0, "Cometa")      # importado con una versión anterior
    plan_sesion.importar({"objetos": objetos + [{"nombre": "Sol", "ra_h": 18.0, "dec_deg": -23.0}]}, lambda nombre: None)
    plan = plan_sesion.leer()
    comprobar("el Sol no entra ni en un plan importado", not any(plan_sesion.es_el_sol(o["nombre"]) for o in plan["objetos"]), plan["objetos"])
    try:
        plan_sesion.anadir("Sun", 18.0, -23.0)
        comprobar("ni añadido a mano", False)
    except ValueError:
        comprobar("ni añadido a mano", True)
    cometa = next(o for o in plan["objetos"] if o["nombre"].startswith("C/2023"))
    comprobar("el cometa que ya estaba fijo pasa a llevar efemérides", cometa["dinamico"] == "mpc:C/2023 A3 (Tsuchinshan-ATLAS)"
              and not cerca(cometa["ra_h"], 1.0), cometa)

    # Apuntar: a donde está ahora, no a lo guardado; y si no se sabe, no se mueve
    idas = []
    deps = SimpleNamespace(lugar=lambda: (40.0, -3.0, 600.0), decir=lambda t: None, altura_general=lambda: 20, exposicion_config=lambda: 10,
                           guardar_config=lambda s, v: None,
                           goto_sincrono=lambda nombre, ra, dec, *a, **k: idas.append((ra, dec)) or {"ok": False, "motivo": "prueba"})
    trabajo = plan_sesion.TrabajoPlan()
    trabajo.deps = deps
    trabajo._dormir = lambda s: None
    cometa["ra_h"], cometa["dec_deg"] = 1.0, 10.0
    bien = plan_sesion.efemerides(cometa, 40.0, -3.0, 600.0, Time.now())
    trabajo._fotografiar(plan, None, cometa, {})
    comprobar("el GoTo va a la posición de ahora", len(idas) == 1 and cerca(idas[0][0], bien[0], 1e-3) and cerca(idas[0][1], bien[1], 1e-2), idas)
    os.remove(os.path.join(cuerpos_menores.CARPETA, "cometas.txt"))
    intentos = plan_sesion.marcar(cometa["id"], "pendiente")["intentos"]
    trabajo._fotografiar(plan, None, cometa, {})
    o = next(o for o in plan_sesion.leer()["objetos"] if o["id"] == cometa["id"])
    comprobar("sin elementos orbitales no hay GoTo, y queda el motivo", len(idas) == 1 and o["estado"] == "pendiente" and o["motivo"]
              and o["intentos"] == intentos + 1, o)


def main():
    carpeta = tempfile.mkdtemp(prefix="scopepower_telescopius_")
    os.chdir(carpeta)
    try:
        probar_csv()
        probar_csv_real()
        probar_api()
        probar_plan()
        probar_tipos()
        probar_moviles()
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
