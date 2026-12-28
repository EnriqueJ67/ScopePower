# herramientas/probar_cruces_montura.py
#
# Prueba de lo que mueve la montura cuando dos cosas coinciden, con la app de verdad, una montura y
# una cámara falsas y sin ASTAP. Las colas y los hilos son los de verdad. Casos:
#
#   - Volteo de meridiano o reenfoque después de afinar el encuadre con «Apunta aquí» y con la
#     montura unos minutos de arco desviada: se vuelve al encuadre de las fotos, no al del GoTo.
#   - Un GoTo durante el volteo de meridiano: el recentrado no devuelve el telescopio.
#   - Un GoTo mientras el plan espera a que se asiente la montura: su centrado ya no arranca.
#   - Aparcar justo al llegar de un GoTo: el centrado pendiente no saca la montura del aparcado.
#   - El recuerdo de «ya volteado» (drivers sin SideOfPier) no vale para la noche siguiente.
#
#   python herramientas\probar_cruces_montura.py
#
# Sale con código 0 si todo pasa y 1 si no. Tarda alrededor de un minuto.

import os
import sys
import time
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from probar_servidor import preparar_copia              # noqa: E402
from probar_goto_seguidos import MonturaFalsa, M31, M33, cerca, esperar      # noqa: E402

FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def main():
    copia = preparar_copia()
    os.chdir(copia)
    sys.path.insert(0, copia)
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    import ScopePower as sp
    import centrado
    import coordenadas

    coordenadas._sistema = "J2000"
    trabajo = centrado.trabajo_centrado
    tel = MonturaFalsa()
    sp.montura._dispositivo = tel
    sp.camara._dispositivo = object()
    sp.es_de_dia = lambda *a, **k: False
    sp.calcular_altitud = lambda *a, **k: 60.0
    sp.asentamiento_montura = lambda *a, **k: 2.0
    sp.voz.decir = sp.humor.decir = lambda *a, **k: None
    trabajo._guardar_fits = trabajo._guardar_preview = lambda *a, **k: None
    conf = centrado.leer_config()
    conf.update(exposicion=0.2, asentamiento_s=0.2, centrar_tras_goto=True)
    centrado.leer_config = lambda: dict(conf)
    centrado.capturar_frame_con_pixel = lambda *a, **k: (None, 3.76, 3.76)
    # Apunta 6′ al sur de lo que cree: el centrado tiene algo que corregir y, si arranca, mueve la montura
    centrado.resolver_con_astap = lambda *a, **k: (tel.RightAscension * 15.0, tel.Declination - 0.1)

    def cielo(p):
        return SkyCoord(ra=p[0] * u.hourangle, dec=p[1] * u.deg)

    def poner_goto(nombre, p):
        sp.ULTIMO_GOTO.clear()
        sp.ULTIMO_GOTO.update(ra=p[0], dec=p[1], objeto=nombre)

    def foto_resuelta(centro):
        cab = {k: v[0] for k, v in sp.deriva.estado.cabecera(10).items()}
        sp.deriva.estado.medir(cab, centro)

    print("Adónde se vuelve tras el volteo o el reenfoque")
    poner_goto("M31", M31)
    encuadre = cielo((M31[0], M31[1] + 0.5))                    # el usuario lo movió 30′ con «Apunta aquí»
    tel.RightAscension, tel.Declination = M31[0], M31[1] + 0.6  # y la montura cree estar 6′ más allá
    sp.deriva.estado.reiniciar()
    sp.deriva.estado.comprobar_apuntado(cielo((tel.RightAscension, tel.Declination)))
    foto_resuelta(encuadre)
    donde, nombre = sp._objetivo_volteo(cielo((tel.RightAscension, tel.Declination)))
    comprobar(float(donde.separation(encuadre).arcsec) < 1 and nombre == "M31", "volteo: al encuadre de las fotos")
    vuelta = cielo(sp.pausa_enfoque._posicion_actual())
    comprobar(float(vuelta.separation(encuadre).arcsec) < 1,
              f"reenfoque: al encuadre de las fotos (a {float(vuelta.separation(encuadre).arcmin):.1f}′)")
    tel.Declination = M31[1]                                    # otro GoTo desde la última foto
    donde, __ = sp._objetivo_volteo(cielo((tel.RightAscension, tel.Declination)))
    comprobar(float(donde.separation(cielo(M31)).arcsec) < 1, "si la montura se ha movido desde la última foto, manda el GoTo")

    print("Un GoTo durante el volteo de meridiano")
    sp.deriva.estado.reiniciar()
    poner_goto("M31", M31)
    tel.RightAscension, tel.Declination = M31
    sp._montura_info["modo"] = "ecuatorial_alemana"
    ha = [0.5]
    sp.meridiano.angulo_horario_h = lambda *a, **k: ha[0]
    tel.destinos.clear()
    resultado = {}
    hilo = threading.Thread(target=lambda: resultado.update(sp.vigilar_meridiano()))
    hilo.start()
    comprobar(esperar(lambda: tel.destinos, 10), "la montura está volteando")
    r = {}
    otro = threading.Thread(target=lambda: r.update(sp.goto_sincrono("M33", *M33, "prueba", centrar=False)))
    otro.start()
    hilo.join(60)
    otro.join(60)
    time.sleep(2)
    comprobar(r.get("ok") and cerca(tel.destinos[-1], M33) and not trabajo.en_curso,
              f"el telescopio se queda en M33 ({resultado.get('mensaje')})")

    print("«Ya volteado» sin SideOfPier")
    tel.RightAscension, tel.Declination = M31
    sp._volteo_meridiano["hecho_en"] = cielo(M31)
    comprobar(sp.vigilar_meridiano()["accion"] == "nada", "pasado el meridiano y ya volteado: no se repite")
    ha[0] = -3.0
    sp.vigilar_meridiano()
    comprobar(sp._volteo_meridiano["hecho_en"] is None, "antes del meridiano de la noche siguiente se olvida")
    sp._montura_info["modo"] = "altacimutal"

    print("Un GoTo mientras el del plan se asienta")
    tel.destinos.clear()
    r = {}
    hilo = threading.Thread(target=lambda: r.update(sp.goto_sincrono("M31", *M31, "Plan de la noche")))
    hilo.start()
    comprobar(esperar(lambda: tel.destinos and not tel.Slewing, 15), "M31: ha llegado y se asienta")
    time.sleep(0.7)
    sp.goto_sincrono("M33", *M33, "prueba", centrar=False)
    hilo.join(60)
    time.sleep(2)
    comprobar(r.get("centrado") == "error" and cerca(tel.destinos[-1], M33), f"el telescopio se queda en M33 ({r})")

    print("Aparcar al llegar de un GoTo")
    aparcados = []
    sp._aparcar = lambda t: aparcados.append(len(tel.destinos)) or {"en_cero": True}
    cliente = sp.app.test_client()
    with cliente.session_transaction() as sesion:
        sesion["usuario"] = "prueba"
    tel.destinos.clear()
    cliente.post("/goto", data={"objeto": "M31", "ra": M31[0], "dec": M31[1]})
    comprobar(esperar(lambda: trabajo.previo and trabajo.previo["hasta"], 15), "M31 está en la espera previa al centrado")
    d = cliente.post("/montura/aparcar").get_json()
    comprobar(d["ok"] and esperar(lambda: aparcados, 10), "la montura se aparca")
    time.sleep(5)
    comprobar(len(tel.destinos) == aparcados[0], "nada la mueve después")

    print()
    print(f"❌ {len(FALLOS)} comprobaciones fallidas" if FALLOS else "✅ Todo bien")
    sys.stdout.flush()
    os._exit(1 if FALLOS else 0)       # los hilos de ScopePower siguen vivos


if __name__ == "__main__":
    main()
