# herramientas/probar_editor_vista.py
#
# Prueba sin equipo de la vista previa guardada del editor de la galería (editor_fotos.py):
# al abrir una foto ya editada, el editor enseña la última versión guardada y no vuelve a
# procesar si la base de la vista previa de la última vez sigue valiendo. Sobre una galería
# de mentira en una carpeta temporal, con un apilado sintético y sus capas de estrellas.
#
#   python herramientas/probar_editor_vista.py
#
# Comprueba:
#   1. la segunda vista previa con los mismos ajustes sale del disco, idéntica a la primera;
#   2. los ajustes que aplica el navegador (CLAVES_NAVEGADOR) y el nombre del objeto no la
#      invalidan, y los que procesa el servidor sí;
#   3. la base no depende de ninguno de los ajustes del navegador (si dependiera, la vista
#      guardada enseñaría una foto que no es), con y sin las estrellas aparte;
#   4. cambiar el FITS, las capas de estrellas o el código la invalida;
#   5. la vista guardada sigue a la foto al renombrarla y se borra con ella, y solo se
#      conservan las últimas VISTAS_GUARDADAS;
#   6. un fichero roto o cortado no rompe nada: se procesa de nuevo;
#   7. la foto guardada que se enseña al abrir llega reducida;
#   8. los ajustes rápidos de la pantalla (CLAVES_RAPIDAS de la plantilla) están todos entre
#      los del navegador: mover uno y guardar no debe costar un procesado al volver a abrir;
#   9. al guardar la foto, su vista previa se aparta: probar otros ajustes y salir sin guardar
#      no cuesta un procesado la próxima vez;
#  10. «Descargar TIFF de 16 bits» da la misma foto que se guardaría, sin firma ni pasar por
#      8 bits, con y sin las estrellas aparte, y no toca la galería.

import os
import re
import sys
import time
import shutil
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import datos_iers                # noqa: E402
datos_iers.configurar()
import cv2                       # noqa: E402
from astropy.io import fits      # noqa: E402
import editor_fotos              # noqa: E402
import estrellas_aparte          # noqa: E402
from probar_estrellas_aparte import cielo_sintetico      # noqa: E402

FALLOS = []
RAIZ = tempfile.mkdtemp(prefix="scopepower_editor_vista_")
FOTOS = os.path.join(RAIZ, "fotos")
os.makedirs(FOTOS)
# La galería de mentira: los módulos miran estas carpetas
editor_fotos.CARPETA_FOTOS = FOTOS
editor_fotos.CARPETA_ORIGINALES = os.path.join(FOTOS, "originales")
estrellas_aparte.CARPETA_CAPAS = os.path.join(FOTOS, "capas")
os.makedirs(estrellas_aparte.CARPETA_CAPAS)

NOMBRE = "Objeto_de_prueba_20261201_210000.jpg"
LADO = 480


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def escribir_capas(ruta_fits, objeto, U):
    r_obj, r_est = estrellas_aparte.rutas_capas(ruta_fits)
    hdr = fits.Header()
    hdr["SRCMTIME"] = float(os.path.getmtime(ruta_fits))
    fits.writeto(r_obj, objeto, hdr, overwrite=True)
    fits.writeto(r_est, np.clip(U * 65535.0 + 0.5, 0, 65535).astype(np.uint16), hdr, overwrite=True)


def galeria_de_mentira():
    original, objeto, U, __ = cielo_sintetico(LADO, LADO)
    ruta_fits = os.path.join(FOTOS, os.path.splitext(NOMBRE)[0] + ".fits")
    hdr = fits.Header()
    hdr["NSTACK"], hdr["EXPTOT"] = 20, 1200.0
    fits.writeto(ruta_fits, original, hdr)
    cv2.imwrite(os.path.join(FOTOS, NOMBRE), np.full((LADO, LADO, 3), 90, np.uint8))
    escribir_capas(ruta_fits, objeto, U)
    return ruta_fits, objeto, U


def ruta_vista(nombre=NOMBRE, guardada=False):
    return editor_fotos._ruta_vista(editor_fotos.rutas(nombre)[0], guardada)


def guardar_y_esperar(ajustes):
    editor_fotos.guardar(NOMBRE, ajustes)
    limite = time.time() + 120
    while editor_fotos.EDICION["en_curso"] and time.time() < limite:
        time.sleep(0.1)
    return editor_fotos.EDICION["ok"] is True and editor_fotos.EDICION["nombre_nuevo"] == NOMBRE


AJUSTES = {"estilo": "seestar", "estirado": "multiescala", "zoom": 0, "ruido": 0.5, "gradiente": True,
           "brillo": 0.0, "saturacion": 1.2, "firma": True, "objeto": "Objeto de prueba"}
# Un valor distinto del de serie para cada ajuste que aplica el navegador
OTROS_NAVEGADOR = {
    "brillo": 0.3, "temperatura": 0.4, "saturacion": 1.8, "saturacion_estrellas": 0.3, "scnr": 0.9,
    "scnr_estrellas": True, "freno_saturacion": False, "tamano_estrellas": 30.0, "halo_estrellas": 0.8, "firma": False, "realce": 0.5,
    "curvas": {"rgb": [[0, 0], [0.4, 0.6], [1, 1]]}, "curvas_estrellas": {"r": [[0, 0], [0.5, 0.3], [1, 1]]},
    "colores": [{"tono": 20.0, "croma": 0.3, "anchura": 40.0, "saturacion": 2.0}],
}


def prueba_guardada():
    print("1. La segunda vista previa con los mismos ajustes sale del disco")
    t0 = time.time()
    primera = editor_fotos.vista_previa(NOMBRE, AJUSTES)
    t_procesar = time.time() - t0
    comprobar(primera["guardada"] is False and os.path.isfile(ruta_vista()), "la primera se procesa y queda guardada en fotos/vistas")
    t0 = time.time()
    segunda = editor_fotos.vista_previa(NOMBRE, AJUSTES)
    t_guardada = time.time() - t0
    comprobar(segunda["guardada"] is True, "la segunda es la guardada")
    iguales = all(primera[k] == segunda[k] for k in ("base", "mascaras", "estrellas", "catalogo", "realce", "fondo", "ancho", "alto"))
    comprobar(iguales and len(segunda["firma"]) > 0, "con la misma base, las mismas máscaras y su firma")
    comprobar(t_guardada < t_procesar, f"y tarda menos ({t_guardada:.2f} s frente a {t_procesar:.2f} s)")
    return primera


def prueba_que_la_invalida():
    print("2. Lo que aplica el navegador no la invalida; lo que procesa el servidor, sí")
    faltan = set(editor_fotos.CLAVES_NAVEGADOR) - set(OTROS_NAVEGADOR)
    comprobar(not faltan, f"la prueba cubre todos los ajustes del navegador (faltan: {sorted(faltan) or 'ninguno'})")
    siguen = [k for k, v in OTROS_NAVEGADOR.items() if not editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, **{k: v}))["guardada"]]
    comprobar(not siguen, f"cambiar un ajuste del navegador sigue usando la guardada (fallan: {siguen or 'ninguno'})")
    comprobar(editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, objeto="Otro nombre"))["guardada"], "cambiar el nombre del objeto, también (solo cambia la firma)")
    for clave, valor in (("ruido", 0.9), ("zoom", 25), ("gradiente", False), ("estilo", "natural"), ("giro", 12.0)):
        otra = editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, **{clave: valor}))
        comprobar(otra["guardada"] is False, f"cambiar «{clave}» procesa de nuevo")
    comprobar(editor_fotos.vista_previa(NOMBRE, AJUSTES)["guardada"] is False, "volver a los ajustes de antes procesa (solo se guarda la última)")
    comprobar(editor_fotos.vista_previa(NOMBRE, AJUSTES)["guardada"] is True, "y la siguiente ya es la guardada")


def prueba_base_independiente():
    print("3. La base no depende de los ajustes que aplica el navegador")
    for aparte in (False, True):
        ajustes = dict(AJUSTES, estrellas_aparte=aparte)
        patron = editor_fotos.procesar_foto(NOMBRE, ajustes, solo_base=True)
        distintos = []
        for k, v in OTROS_NAVEGADOR.items():
            otra = editor_fotos.procesar_foto(NOMBRE, dict(ajustes, **{k: v}), solo_base=True)
            for a, b in zip((patron[0], patron[1], patron[2], patron[4]), (otra[0], otra[1], otra[2], otra[4])):
                if (a is None) != (b is None) or (a is not None and not np.array_equal(a, b)):
                    distintos.append(k)
                    break
        comprobar(not distintos, f"{'con' if aparte else 'sin'} las estrellas aparte: base, máscaras y capa idénticas (cambian con: {distintos or 'ninguno'})")


def prueba_ficheros(ruta_fits, objeto, U):
    print("4. Cambiar el FITS, las capas o el código la invalida")
    aparte = dict(AJUSTES, estrellas_aparte=True)
    primera = editor_fotos.vista_previa(NOMBRE, aparte)
    comprobar(primera["guardada"] is False and len(primera["estrellas"]) > 0 and len(primera["catalogo"]) > 0,
              "con las estrellas aparte se procesa (otra base) y el paquete lleva la capa y el catálogo")
    segunda = editor_fotos.vista_previa(NOMBRE, aparte)
    comprobar(segunda["guardada"] and segunda["estrellas"] == primera["estrellas"] and segunda["catalogo"] == primera["catalogo"],
              "la guardada trae la misma capa de estrellas y el mismo catálogo")
    # Otras capas (una separación nueva): mismo FITS, ficheros de capas distintos
    time.sleep(0.05)
    escribir_capas(ruta_fits, objeto * 1.01, U)
    comprobar(editor_fotos.vista_previa(NOMBRE, aparte)["guardada"] is False, "unas capas de estrellas nuevas procesan de nuevo")
    comprobar(editor_fotos.vista_previa(NOMBRE, aparte)["guardada"] is True, "y vuelve a valer la guardada")
    sello = editor_fotos._SELLO_CODIGO
    editor_fotos._SELLO_CODIGO = "otro código"
    try:
        comprobar(editor_fotos.vista_previa(NOMBRE, aparte)["guardada"] is False, "con otro código (app actualizada) se procesa de nuevo")
    finally:
        editor_fotos._SELLO_CODIGO = sello
    editor_fotos.vista_previa(NOMBRE, AJUSTES)
    # Un FITS nuevo (se volvió a apilar): otra fecha
    e = os.stat(ruta_fits)
    os.utime(ruta_fits, ns=(e.st_atime_ns, e.st_mtime_ns + 5_000_000_000))
    comprobar(editor_fotos.vista_previa(NOMBRE, AJUSTES)["guardada"] is False, "un FITS con otra fecha procesa de nuevo")
    comprobar(editor_fotos.vista_previa(NOMBRE, AJUSTES)["guardada"] is True, "y vuelve a valer la guardada")


def prueba_al_guardar():
    print("9. Al guardar la foto, su vista previa se aparta")
    editor_fotos.vista_previa(NOMBRE, AJUSTES)
    # Se guarda con un ajuste del navegador cambiado después de la vista previa: lo normal
    comprobar(guardar_y_esperar(dict(AJUSTES, brillo=0.2)) and os.path.isfile(ruta_vista(guardada=True)),
              "guardar la foto aparta la vista previa de esos ajustes")
    comprobar(editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, ruido=0.9))["guardada"] is False, "probar otro ajuste procesa")
    comprobar(editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, brillo=0.2))["guardada"] is True,
              "y volver a abrir con los ajustes guardados no procesa, aunque la última vista previa fuera otra")
    # Tras actualizar la app las dos caducan: abrir la foto la procesa una vez y la vuelve a apartar
    os.remove(ruta_vista())
    os.remove(ruta_vista(guardada=True))
    comprobar(editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, brillo=0.2))["guardada"] is False and os.path.isfile(ruta_vista(guardada=True)),
              "sin vistas guardadas, abrir la foto la procesa y aparta la vista previa de la foto guardada")
    editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, ruido=0.9))
    comprobar(editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, brillo=0.2))["guardada"] is True, "y vuelve a valer aunque se pruebe otra cosa después")
    # Guardar antes de que llegue la vista previa de esos ajustes: la apartada ya no es la de la foto
    comprobar(guardar_y_esperar(dict(AJUSTES, ruido=0.3)) and not os.path.isfile(ruta_vista(guardada=True)),
              "guardar con unos ajustes sin vista previa quita la apartada de antes")
    os.remove(ruta_vista())


def prueba_renombrar_y_borrar():
    print("5. La vista guardada sigue a la foto y no se acumulan")
    carpeta = os.path.dirname(ruta_vista())
    # Tres vistas viejas de otras fotos: con sitio para dos, al guardar una nueva sobran dos
    for i in range(3):
        ruta = os.path.join(carpeta, f"Vieja_{i}.vista")
        with open(ruta, "wb") as f:
            f.write(b"{}\n")
        os.utime(ruta, (1_600_000_000 + i, 1_600_000_000 + i))
    tope = editor_fotos.VISTAS_GUARDADAS
    editor_fotos.VISTAS_GUARDADAS = 2
    try:
        editor_fotos.vista_previa(NOMBRE, dict(AJUSTES, ruido=0.7))
    finally:
        editor_fotos.VISTAS_GUARDADAS = tope
    quedan = sorted(os.listdir(carpeta))
    comprobar(quedan == sorted(["Vieja_2.vista", os.path.basename(ruta_vista())]), f"solo quedan las últimas ({quedan})")
    editor_fotos._fijar_vista_guardada(NOMBRE, editor_fotos._clave_de_fichero(ruta_vista()))
    nuevo = editor_fotos._renombrar(editor_fotos.rutas(NOMBRE)[0], "Otro objeto")
    comprobar(nuevo != NOMBRE and os.path.isfile(ruta_vista(nuevo)) and os.path.isfile(ruta_vista(nuevo, True))
              and not os.path.isfile(ruta_vista()) and not os.path.isfile(ruta_vista(guardada=True)),
              f"al renombrar la foto ({nuevo}) sus dos vistas la siguen")
    comprobar(editor_fotos.vista_previa(nuevo, dict(AJUSTES, ruido=0.7))["guardada"] is True, "y sigue valiendo con el nombre nuevo")
    return nuevo


def prueba_fichero_roto(nombre):
    print("6. Un fichero roto no rompe nada")
    ajustes = dict(AJUSTES, ruido=0.7)
    ruta = ruta_vista(nombre)
    os.remove(ruta_vista(nombre, True))      # sin la apartada, que serviría la misma base
    entero = open(ruta, "rb").read()
    with open(ruta, "wb") as f:
        f.write(entero[:len(entero) // 2])
    comprobar(editor_fotos.vista_previa(nombre, ajustes)["guardada"] is False, "cortado por la mitad: se procesa de nuevo")
    with open(ruta, "wb") as f:
        f.write(b"esto no es una vista\n")
    comprobar(editor_fotos.vista_previa(nombre, ajustes)["guardada"] is False, "con basura dentro: se procesa de nuevo")
    comprobar(editor_fotos.vista_previa(nombre, ajustes)["guardada"] is True, "y queda bien guardada otra vez")
    editor_fotos._fijar_vista_guardada(nombre, editor_fotos._clave_de_fichero(ruta))
    editor_fotos.borrar_original(editor_fotos.rutas(nombre)[0])
    comprobar(not os.path.isfile(ruta) and not os.path.isfile(ruta_vista(nombre, True)), "al borrar la foto se borran sus vistas")


def prueba_jpg_guardado(nombre):
    print("7. La foto guardada que se enseña al abrir llega reducida")
    # El JPG de la galería, más grande que la vista previa
    lado_jpg = editor_fotos.ANCHO_PREVIEW + 400
    cv2.imwrite(os.path.join(FOTOS, nombre), np.full((lado_jpg // 2, lado_jpg, 3), 90, np.uint8))
    jpg = editor_fotos.jpg_guardado(nombre)
    imagen = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    comprobar(imagen is not None and max(imagen.shape[:2]) == editor_fotos.ANCHO_PREVIEW and imagen.shape[0] * 2 == imagen.shape[1],
              f"un JPEG de {editor_fotos.ANCHO_PREVIEW} px de lado mayor con la misma proporción")
    try:
        editor_fotos.jpg_guardado("No_existe_20261201_210000.jpg")
        comprobar(False, "una foto que no existe da ErrorEditor")
    except editor_fotos.ErrorEditor:
        comprobar(True, "una foto que no existe da ErrorEditor")


def tiff_y_esperar(ajustes, nombre=NOMBRE):
    editor_fotos.exportar_tiff(nombre, ajustes)
    limite = time.time() + 120
    while editor_fotos.TIFF["en_curso"] and time.time() < limite:
        time.sleep(0.1)
    return editor_fotos.tiff_exportado(editor_fotos.TIFF["id"]) if editor_fotos.TIFF["ok"] else None


def prueba_tiff(nombre, ruta_fits, objeto, U):
    print("10. «Descargar TIFF de 16 bits»")
    escribir_capas(ruta_fits, objeto, U)        # al día con el FITS, que la prueba 4 cambió de fecha
    ruta_jpg = os.path.join(FOTOS, nombre)
    antes = (os.path.getmtime(ruta_jpg), os.path.getsize(ruta_jpg))
    for aparte in (False, True):
        ajustes = dict(AJUSTES, estrellas_aparte=aparte, curvas={"rgb": [[0, 0], [0.3, 0.4], [1, 1]]})
        res = tiff_y_esperar(ajustes, nombre)
        texto = "con las estrellas aparte" if aparte else "sin las estrellas aparte"
        comprobar(res is not None, f"{texto}: se procesa ({editor_fotos.TIFF['mensaje']})")
        if res is None:
            continue
        datos, nombre_tiff = res
        comprobar(nombre_tiff == os.path.splitext(nombre)[0] + ".tif", f"se descarga con el nombre de la foto ({nombre_tiff})")
        img16 = cv2.imdecode(np.frombuffer(datos, np.uint8), cv2.IMREAD_UNCHANGED)
        comprobar(img16 is not None and img16.dtype == np.uint16 and img16.ndim == 3 and img16.shape[2] == 3,
                  "es un TIFF RGB de 16 bits por canal")
        if img16 is None:
            continue
        # La misma foto que «Guardar», sin firma: redondeada a 8 bits, igual píxel a píxel (±1)
        img8, __ = editor_fotos.procesar_foto(nombre, dict(ajustes, firma=False), completa=True)
        comprobar(img16.shape == img8.shape, f"a resolución completa, como al guardar ({img16.shape[1]}×{img16.shape[0]})")
        if img16.shape == img8.shape:
            dif = np.abs(np.round(img16 / 257.0) - img8.astype(np.float64)).max()
            comprobar(dif <= 1, f"y con los mismos colores que la foto guardada sin firma (diferencia máxima {dif:.0f} de 255)")
        # Sin pasar por 8 bits: en el cielo, entre dos niveles de 8 bits hay valores intermedios
        intermedios = np.mean(img16 % 257 != 0)
        comprobar(intermedios > 0.5, f"sin pasar por 8 bits ({intermedios:.0%} de los valores caen entre dos niveles de 8 bits)")
    comprobar((os.path.getmtime(ruta_jpg), os.path.getsize(ruta_jpg)) == antes, "la foto de la galería no cambia")
    comprobar(not any(f.endswith(".tif") for f in os.listdir(FOTOS)), "y no deja ningún TIFF en la galería")


def prueba_plantilla():
    print("8. Los ajustes rápidos de la pantalla están entre los del navegador")
    html = open(os.path.join("templates", "editar_foto.html"), encoding="utf-8").read()
    m = re.search(r"const CLAVES_RAPIDAS = \[([^\]]*)\]", html)
    rapidas = set(re.findall(r'"([a-z_]+)"', m.group(1))) if m else set()
    comprobar(bool(rapidas) and rapidas <= set(editor_fotos.CLAVES_NAVEGADOR),
              f"CLAVES_RAPIDAS de la plantilla ⊆ CLAVES_NAVEGADOR (sobran: {sorted(rapidas - set(editor_fotos.CLAVES_NAVEGADOR)) or 'ninguno'})")
    comprobar("'guardada' if info.hay_original" in html and "cab.guardada" in html, "la plantilla abre con la foto guardada y distingue la vista previa guardada")


if __name__ == "__main__":
    try:
        ruta_fits, objeto, U = galeria_de_mentira()
        prueba_guardada()
        prueba_que_la_invalida()
        prueba_base_independiente()
        prueba_ficheros(ruta_fits, objeto, U)
        prueba_al_guardar()
        prueba_tiff(NOMBRE, ruta_fits, objeto, U)
        nombre = prueba_renombrar_y_borrar()
        prueba_fichero_roto(nombre)
        prueba_jpg_guardado(nombre)
        prueba_plantilla()
    finally:
        shutil.rmtree(RAIZ, ignore_errors=True)
    print("\n" + ("❌ Fallos: %d" % len(FALLOS) if FALLOS else "✅ Todo en orden"))
    sys.exit(1 if FALLOS else 0)
