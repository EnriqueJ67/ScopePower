# herramientas/probar_teselas_dss.py
#
# Prueba sin red del «Cielo real» del planetario (teselas_dss.py):
#
#   - Solo se aceptan rutas de teselas HiPS de imagen (NorderK/DirD/NpixN.jpg con D y N
#     coherentes, y Norder3/Allsky.jpg); nada de ../, otras extensiones ni órdenes > 9.
#   - La primera vez la tesela se descarga y se guarda; la segunda sale del disco sin red.
#   - Sin conexión, lo guardado se sigue sirviendo y lo que no está devuelve None, sin
#     volver a intentar la descarga en cada petición.
#   - Al pasar del tope de [Planetario] dss_cache_mb se borran las menos usadas, nunca el Allsky.
#
#   python herramientas\probar_teselas_dss.py
#
# Sale con código 0 si todo pasa y 1 si no.

import os
import sys
import time
import shutil
import tempfile

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import requests        # noqa: E402
import teselas_dss     # noqa: E402

fallos = []


def comprobar(nombre, bien, detalle=""):
    print(f"  {'✅' if bien else '❌'} {nombre}" + (f" ({detalle})" if detalle and not bien else ""))
    if not bien:
        fallos.append(nombre)


def main():
    carpeta = tempfile.mkdtemp(prefix="scopepower_dss_")
    os.chdir(carpeta)
    try:
        print("Rutas admitidas:")
        for ruta, esperado in [("Norder3/Allsky.jpg", True), ("Norder5/Dir0/Npix1234.jpg", True),
                               ("Norder9/Dir120000/Npix123456.jpg", True), ("Norder5/Allsky.jpg", False),
                               ("Norder5/Dir10000/Npix1234.jpg", False), ("Norder2/Dir0/Npix999.jpg", False),
                               ("Norder3/../../config.ini", False), ("Norder5/Dir0/Npix1234.png", False),
                               ("../secretos.ini", False), ("", False)]:
            comprobar(f"{ruta or '(vacía)'} → {'sí' if esperado else 'no'}", teselas_dss.ruta_valida(ruta) == esperado)

        print("Descarga y caché:")
        jpg = b"\xff\xd8" + b"x" * 1000
        pedidas = []

        def descargar(url):
            pedidas.append(url)
            return jpg

        datos = teselas_dss.obtener("Norder5/Dir0/Npix1234.jpg", descargar)
        comprobar("primera vez: descargada del DSS", datos == jpg and len(pedidas) == 1
                  and pedidas[0] == teselas_dss.URL_BASE + "/Norder5/Dir0/Npix1234.jpg", str(pedidas))
        comprobar("guardada en datos/dss", os.path.exists(os.path.join("datos", "dss", "Norder5", "Dir0", "Npix1234.jpg")))
        datos = teselas_dss.obtener("Norder5/Dir0/Npix1234.jpg", descargar)
        comprobar("segunda vez: del disco, sin descargar", datos == jpg and len(pedidas) == 1)
        comprobar("ruta mala: None sin descargar", teselas_dss.obtener("../config.ini", descargar) is None and len(pedidas) == 1)

        print("Sin red:")
        intentos = []

        def sin_red(url):
            intentos.append(url)
            raise requests.ConnectionError("sin red")

        comprobar("lo guardado se sigue viendo", teselas_dss.obtener("Norder5/Dir0/Npix1234.jpg", sin_red) == jpg and not intentos)
        comprobar("lo que no está: None", teselas_dss.obtener("Norder5/Dir0/Npix1235.jpg", sin_red) is None and len(intentos) == 1)
        comprobar("no se reintenta enseguida", teselas_dss.obtener("Norder5/Dir0/Npix1236.jpg", sin_red) is None and len(intentos) == 1)
        comprobar("el estado avisa de que no hay red", teselas_dss.estado()["sin_red"] is True)
        teselas_dss._sin_red_hasta = 0.0

        print("Tope de la caché:")
        with open("config.ini", "w", encoding="utf-8") as f:
            f.write("[Planetario]\ndss_cache_mb = 0.01\n")       # 10 KB: caben unas 9 teselas de 1 KB
        teselas_dss._bytes_cache = None
        teselas_dss.obtener("Norder3/Allsky.jpg", descargar)
        os.utime(os.path.join("datos", "dss", "Norder3", "Allsky.jpg"), (time.time() - 9999, time.time() - 9999))
        for n in range(2000, 2020):
            teselas_dss.obtener(f"Norder5/Dir0/Npix{n}.jpg", descargar)
        est = teselas_dss.estado()
        comprobar("no pasa del tope", est["mb"] * 1e6 <= 10_000 + 1002, str(est))
        comprobar("el Allsky no se borra aunque sea el más viejo", os.path.exists(os.path.join("datos", "dss", "Norder3", "Allsky.jpg")))
        comprobar("la última descargada sigue", os.path.exists(os.path.join("datos", "dss", "Norder5", "Dir0", "Npix2019.jpg")))
        with open("config.ini", "w", encoding="utf-8") as f:
            f.write("[Planetario]\ndss_cache_mb = 0\n")
        antes = len(pedidas)
        comprobar("tope 0: se sirve pero no se guarda", teselas_dss.obtener("Norder5/Dir0/Npix3000.jpg", descargar) == jpg
                  and len(pedidas) == antes + 1 and not os.path.exists(os.path.join("datos", "dss", "Norder5", "Dir0", "Npix3000.jpg")))
    finally:
        os.chdir(RAIZ)
        shutil.rmtree(carpeta, ignore_errors=True)

    print()
    if fallos:
        print(f"❌ {len(fallos)} comprobaciones fallidas: {', '.join(fallos)}")
        return 1
    print("✅ Cielo real correcto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
