# herramientas/probar_sincronizar_movil.py
#
# Prueba de la sincronización automática de la ubicación y la hora con el móvil (/sincronizar-movil),
# sin equipo y sin tocar el reloj de verdad. Casos:
#
#   - Recién arrancada, la posición y la hora que manda el móvil se guardan.
#   - Con el apilado en marcha la ubicación sí se cambia (el GPS sin Internet tarda) y la hora no.
#   - Con la montura alineada, o tras un GoTo, la hora no se cambia.
#   - Con un trabajo de centrado, ninguna de las dos.
#   - Una ubicación escrita a mano se respeta; el reloj solo se corrige una vez; sin permiso de
#     Windows no se insiste; y con el interruptor apagado no se cambia nada.
#   - Con dos móviles que no coinciden se queda la más precisa o la primera, sin ir y venir.
#   - Al editar una foto del campo desde casa, conserva el lugar donde se hizo.
#
#   python herramientas\probar_sincronizar_movil.py
#
# Sale con código 0 si todo pasa y 1 si no.

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from probar_servidor import preparar_copia              # noqa: E402

CASA, CAMPO, OTRO = (40.0, -3.0), (41.5, -1.2), (37.2, -5.9)
FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def main():
    copia = preparar_copia()
    os.chdir(copia)
    sys.path.insert(0, copia)
    import ScopePower as sp
    import editor_dia
    import editor_fotos
    import firma
    import guia
    import hora_sistema

    puestas = []
    hora_sistema.poner_en_hora = lambda ms: puestas.append(ms) or hora_sistema.desfase_s(ms)
    cliente = sp.app.test_client()
    with cliente.session_transaction() as sesion:
        sesion["usuario"] = "prueba"

    def mandar(lugar=None, desfase_s=None):
        datos = {}
        if lugar:
            datos.update(latitud=lugar[0], longitud=lugar[1], altitud=900, precision_m=30)
        if desfase_s is not None:
            datos["hora_utc_ms"] = (time.time() + desfase_s) * 1000
        return cliente.post("/sincronizar-movil", json=datos).get_json()

    def limpiar():
        sp._sinc_movil.update(ubicacion_a_mano=False, hora_cambiada=False, error_hora="", gps=None)
        puestas.clear()

    def lugar():
        obs = firma.datos_observatorio()
        return obs["latitud"], obs["longitud"]

    def estado():
        return cliente.get("/estado-conexion").get_json()["sincronizar_movil"]

    print("Recién arrancada:")
    comprobar(estado() == {"activado": True, "espera_hora": "", "espera_ubicacion": ""}, f"nada lo impide: {estado()}")
    r = mandar(CAMPO, 600)
    comprobar(r["ubicacion"] and r["hora"] and lugar() == CAMPO and len(puestas) == 1, "se guardan la ubicación y la hora")
    r = mandar(None, -600)
    comprobar(not r["hora"] and len(puestas) == 1, "el reloj no se corrige dos veces (dos móviles con horas distintas)")
    limpiar()
    comprobar(not mandar(None, 20)["hora"], "20 s de desfase no se tocan")
    comprobar(not cliente.post("/sincronizar-movil", json={"hora_utc_ms": 1e12}).get_json()["hora"],
              "un móvil con la fecha de 2001 no cambia el reloj")

    print("Con el apilado en marcha:")
    sp.bucle.activo = True
    r = mandar(CASA, 600)
    comprobar(r["ubicacion"] and lugar() == CASA, "la ubicación que llega tarde se guarda")
    comprobar(not r["hora"] and not puestas and estado()["espera_hora"], f"la hora no: {estado()['espera_hora']}")
    sp.bucle.activo = False

    print("Con la montura alineada o tras un GoTo:")
    sp.ULTIMO_GOTO.update(ra=1.0, dec=30.0, objeto="M 33")
    comprobar(not mandar(None, 600)["hora"], "tras un GoTo la hora no se cambia")
    sp.ULTIMO_GOTO.clear()
    guia.marcar("alineacion")
    r = mandar(CAMPO, 600)
    comprobar(not r["hora"] and r["ubicacion"], "con la alineación hecha, la ubicación sí y la hora no")
    guia._mem["hechos"]["alineacion"] = time.time() + 3 * 86400
    comprobar(mandar(None, 600)["hora"], "una alineación con fecha futura (el reloj se atrasó) no lo impide")
    guia._mem["hechos"].clear()
    limpiar()

    print("Con un trabajo en marcha:")
    sp.centrado.trabajo_centrado.en_curso = True
    r = mandar(CASA, 600)
    comprobar(not r["hora"] and not r["ubicacion"] and lugar() == CAMPO, f"nada cambia: {estado()['espera_ubicacion']}")
    sp.centrado.trabajo_centrado.en_curso = False

    print("Dos móviles a la vez:")

    def movil(equipo, donde, precision):
        r = cliente.post("/sincronizar-movil", json={"latitud": donde[0], "longitud": donde[1], "precision_m": precision,
                                                     "equipo": equipo}).get_json()
        return r["ubicacion"], bool(r["rechazo_ubicacion"])
    limpiar()
    comprobar(movil("tablet", CAMPO, 20) == (True, False), "la tablet da la suya")
    comprobar(movil("otro", CASA, 1500) == (False, True) and movil("otro", CASA, 20) == (False, True) and lugar() == CAMPO,
              "otro móvil menos preciso o igual no la cambia")
    comprobar(movil("tablet", OTRO, 50) == (True, False), "la misma tablet sí, si se mueve")
    comprobar(movil("otro", CASA, 10) == (True, False) and movil("tablet", OTRO, 50) == (False, True) and lugar() == CASA,
              "otro más preciso la cambia una vez y no vuelve atrás")
    cliente.post("/observatorio", json={"latitud": CAMPO[0], "longitud": CAMPO[1], "origen": "gps", "equipo": "tablet"})
    comprobar(movil("otro", CASA, 1) == (False, True) and lugar() == CAMPO, "la pedida con el botón manda sobre la automática de otro")
    sp._sinc_movil["gps"]["t"] -= sp.GPS_DE_OTRO_S + 1
    comprobar(movil("otro", CASA, 30) == (True, False), "la de otro móvil de hace más de 12 h ya no cuenta")
    limpiar()
    mandar(CAMPO)

    print("A mano, sin permiso y apagada:")
    cliente.post("/observatorio", json={"latitud": OTRO[0], "longitud": OTRO[1], "altitud": 10, "origen": "manual"})
    comprobar(not mandar(CAMPO)["ubicacion"] and lugar() == OTRO, "la ubicación escrita a mano se respeta")
    cliente.post("/observatorio", json={"latitud": CASA[0], "longitud": CASA[1], "altitud": 10, "origen": "gps"})
    comprobar(mandar(CAMPO)["ubicacion"], "al usar otra vez la del móvil vuelve a ir sola")

    intentos = []

    def sin_permiso(ms):
        intentos.append(ms)
        raise hora_sistema.SinPermisoHora("sin permiso")
    hora_sistema.poner_en_hora = sin_permiso
    mandar(None, 600)
    mandar(None, 600)
    comprobar(len(intentos) == 1 and estado()["espera_hora"] == "sin permiso", "sin permiso de Windows no se insiste y se dice")
    limpiar()
    cliente.post("/sincronizar-movil", json={"activado": False})
    r = mandar(CASA, 600)
    comprobar(not r["ubicacion"] and not r["hora"] and lugar() == CAMPO and len(intentos) == 1 and not estado()["activado"],
              "apagada, no cambia nada")

    print("Lugar de las fotos ya hechas (config en el campo, foto hecha en casa):")
    os.makedirs("static/fotos", exist_ok=True)
    ruta = "static/fotos/M_33_20261113_210840.jpg"
    with open(ruta[:-4] + ".json", "w", encoding="utf-8") as f:
        json.dump({"objeto": "M 33", "tipo": "Galaxia", "autor": "", "latitud": CASA[0], "longitud": CASA[1],
                   "fecha": "13/11/2026 21:08"}, f)
    meta = editor_fotos._meta_firma(ruta, ruta[:-4] + ".fits", "M 33", 10, 20)
    comprobar((meta["latitud"], meta["longitud"]) == CASA, "el editor de fotos conserva el lugar")
    meta, __ = editor_dia._meta_para_guardar(ruta, {})
    comprobar((meta["latitud"], meta["longitud"]) == CASA, "el editor de día también")
    meta = firma.completar_observatorio({"objeto": "M 33"})
    comprobar((meta["latitud"], meta["longitud"]) == CAMPO, "una foto sin lugar toma el de config.ini")

    print("TODO CORRECTO" if not FALLOS else f"{len(FALLOS)} FALLOS")
    return 1 if FALLOS else 0


if __name__ == "__main__":
    codigo = main()
    sys.stdout.flush()
    os._exit(codigo)      # los hilos de la app no deben retener la prueba
