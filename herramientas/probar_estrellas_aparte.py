# herramientas/probar_estrellas_aparte.py
#
# Pruebas sintéticas de las estrellas aparte (estrellas_aparte.py + la parte de
# procesado.py), SIN StarNet2: su licencia no permite usar sus salidas como datos
# de prueba y además no está en todos los PC. Aquí la «separación» es un cielo
# sintético: un fondo con gradiente, una nebulosa gaussiana y estrellas, de los
# que se conocen las dos capas por construcción.
#
#   python herramientas/probar_estrellas_aparte.py
#
# Comprueba:
#   1. la pantalla deshace la capa unscreen: objeto + U·(1 - objeto) == original;
#   2. procesar_capas devuelve una imagen del tamaño esperado, con las estrellas
#      donde estaban y el fondo más uniforme en color que procesar() sobre la foto
#      con estrellas; con tamano_estrellas = 0 las estrellas desaparecen;
#   3. ajustes_rapidos_capas y la pantalla del servidor coinciden con lo que hace
#      el navegador (la misma fórmula, en 8 bits, a ±1 nivel);
#   4. las capas guardadas: rutas, hay_capas (fecha del FITS), renombrar y borrar;
#   5. el lector de --machine-progress con las líneas reales de StarNet2 2.6.2;
#   6. los códigos de Windows de un programa que no arranca (falta el Visual C++)
#      se traducen a un aviso, y el modo sin diálogos se pone y se quita;
#   7. reducir las estrellas (catálogo + campanas de Gauss);
#   8. el estirado propio de las estrellas (intensidad, compresión de los núcleos).
#   9. el contraste local sin estrellas no levanta el ruido del cielo (borbotones).
#  10. el catálogo no convierte en estrellas grandes las débiles sobre el halo de una brillante;
#  11. al reducir, las brillantes conservan la cima blanca (sobreexposición y recorte), y
#      una cima con huecos sigue siendo una sola estrella;
#  12. el suavizado del fondo sin estrellas no deja un resplandor ni una sombra alrededor del objeto,
#      y rellena los huecos del moteado del cielo sin borrar una nebulosa oscura (con y sin estrellas);
#  13. el halo de las estrellas reducidas (perfil de Moffat): misma media altura, alas más largas;
#  14. la comprobación de la instalación de StarNet2 de la tarjeta de Configuración;
#  15. la cola de después de guardar (cola_estrellas.py) y un solo StarNet2 a la vez.
#  16. el color selectivo (el cuentagotas del editor): sin colores la foto sale idéntica, el
#      color tocado gana saturación y los demás no, el cielo no se tiñe, el rango cae sin
#      escalones y el servidor coincide con el navegador, con y sin las estrellas aparte.
#  17. el realce del objeto: el peso marca la nebulosa (bajando poco a poco hacia fuera, sin
#      escalón) y no el moteado del cielo ni el borde,
#      a 0 no cambia nada, a 1 sube lo débil más que lo brillante sin tocar el cielo, y el
#      ruido que fija el punto negro del estirado se mide igual a media resolución que a toda.
#  18. el halo de las estrellas saturadas en la capa sin estrellas: se resta el de la saturada
#      y la nebulosa de al lado se queda; sin saturadas no se toca nada.
#  19. quitar el gradiente: las muestras del fondo son de cielo de verdad. Una nebulosa grande
#      y débil no entra en el modelo (se conserva), el gradiente y el resplandor del borde de
#      la foto sí (se quitan) y una sombra de polvo también, con rejilla gruesa y fina.
#  22. la rejilla del gradiente como ajuste avanzado del editor: automática según lleve o no
#      las estrellas aparte, la que se pida si se pide, y «ver el fondo que se resta» solo
#      cambia la vista previa, nunca la foto que se guarda.
#  24. el campo lleno de nebulosa: se reconoce, el cielo del realce pasa a las nubes oscuras y
#      la nebulosa difusa sube; un cielo normal con su objeto sale igual que antes.
#  25. el modelo del gradiente «polinomio» (superficie suave de grado 4): quita un gradiente de grado 4,
#      deja una nebulosa difusa grande que la rejilla se lleva en parte, y el editor lo lee y lo guarda.
#  26. el modelo «automatico» (el de serie): polinomio en un campo lleno de nebulosa sin estrellas,
#      rejilla con un objeto con cielo alrededor, con un cielo vacío y con las estrellas en la foto.
#  27. el freno de la saturación: lo poco saturado sube igual, lo muy saturado no llega a 1, nunca
#      baja de lo que traía la foto y se puede quitar.
#  28. el modelo del gradiente «sin_muestras»: quita un gradiente, deja una nebulosa difusa grande
#      (más que la rejilla), no deja huecos oscuros a su alrededor y el editor lo lee y lo guarda.

import os
import sys
import tempfile

import cv2
import numpy as np
from astropy.io import fits

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import procesado                # noqa: E402
import estrellas_aparte          # noqa: E402

FALLOS = []


def comprobar(cond, texto):
    print(("  ✅ " if cond else "  ❌ ") + texto)
    if not cond:
        FALLOS.append(texto)


def cielo_sintetico(h=640, w=640, semilla=1):
    """(original, objeto, U) en ADU / fracción, (3, H, W): fondo + nebulosa + estrellas + ruido."""
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fondo = 400.0 + 40.0 * (xx / w) + 20.0 * (yy / h)
    nebulosa = 300.0 * np.exp(-(((xx - w * 0.55) ** 2 + (yy - h * 0.45) ** 2) / (2 * 60.0 ** 2)))
    objeto = np.stack([fondo + 0.6 * nebulosa, fondo + 0.4 * nebulosa, fondo + 0.9 * nebulosa])
    objeto += rng.normal(0, 12.0, objeto.shape).astype(np.float32)
    estrellas = np.zeros((3, h, w), dtype=np.float32)
    posiciones = []
    for __ in range(120):
        x, y = rng.uniform(10, w - 10), rng.uniform(10, h - 10)
        brillo = 10 ** rng.uniform(2.5, 4.6)
        color = rng.uniform(0.6, 1.4, 3)
        sig = rng.uniform(1.2, 2.2)
        g = np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sig ** 2))
        for c in range(3):
            estrellas[c] += brillo * color[c] * g
        posiciones.append((int(y), int(x)))
    # Capa unscreen: U tal que objeto + U·(65535 - objeto) = objeto + estrellas (sobre blanco 65535)
    U = np.clip(estrellas / np.maximum(65535.0 - objeto, 1.0), 0, 1).astype(np.float32)
    original = objeto + U * (65535.0 - objeto)
    return original.astype(np.float32), objeto.astype(np.float32), U, posiciones


def prueba_pantalla():
    print("1. Pantalla y capa unscreen")
    original, objeto, U, __ = cielo_sintetico()
    rec = objeto + U * (65535.0 - objeto)
    comprobar(np.abs(rec - original).max() < 0.01, "objeto + U·(blanco - objeto) devuelve el original")
    a = np.random.default_rng(2).uniform(0, 1, (8, 8, 3)).astype(np.float32)
    b = np.random.default_rng(3).uniform(0, 1, (8, 8, 3)).astype(np.float32)
    p = procesado.pantalla(a, b)
    comprobar(np.allclose(p, 1 - (1 - a) * (1 - b)) and p.min() >= max(a.min(), b.min()) - 1e-6,
              "pantalla: 1 - (1 - a)(1 - b), nunca más oscura que las dos capas")
    comprobar(np.allclose(procesado.pantalla(a, np.zeros_like(b)), a), "pantalla con estrellas a 0 = el objeto")


def prueba_procesado():
    print("2. procesar_capas frente a procesar")
    original, objeto, U, posiciones = cielo_sintetico()
    aj = dict(procesado.ESTILOS["seestar"], estirado="multiescala", curvas=None)
    balance = {"r": 1.1, "b": 1.3, "n": 50}
    normal = procesado.procesar(original, 1, aj, escala=1.0, balance=balance)
    capas = procesado.procesar_capas(objeto, U, 1, dict(aj, tamano_estrellas=100), escala=1.0, balance=balance)
    sin = procesado.procesar_capas(objeto, U, 1, dict(aj, tamano_estrellas=0), escala=1.0, balance=balance)
    comprobar(capas.shape == normal.shape == sin.shape and capas.dtype == np.uint8, f"misma forma y uint8 ({capas.shape})")
    # Las estrellas brillantes están donde estaban (y no en la imagen a 0 %)
    L_capas, L_sin = capas.mean(axis=2), sin.mean(axis=2)
    picos = [(L_capas[y, x], L_sin[y, x]) for y, x in posiciones]
    con = sum(1 for c, s in picos if c > s + 20)
    comprobar(con >= len(picos) * 0.5, f"{con} de {len(picos)} estrellas se ven con tamaño 100 % y no al 0 %")
    # Fondo más uniforme en color sin las estrellas (sigma a-b en LAB sobre el cielo). El cielo,
    # lejos de la nebulosa (a más de 4 sigmas de su centro): más cerca lo que se mide es el color
    # de su falda, que el gradiente ya no se lleva, y no el moteado del fondo
    import cv2
    alto, ancho = normal.shape[:2]
    yy, xx = np.mgrid[0:alto, 0:ancho]
    cielo = np.hypot(xx - ancho * 0.55, yy - alto * 0.45) > 240

    def moteado(img8):
        lab = cv2.cvtColor(img8, cv2.COLOR_RGB2LAB).astype(np.float32)
        return float(np.hypot(np.std(cv2.GaussianBlur(lab[..., 1], (0, 0), 8)[cielo]), np.std(cv2.GaussianBlur(lab[..., 2], (0, 0), 8)[cielo])))
    m_normal, m_capas = moteado(normal), moteado(sin)
    comprobar(m_capas <= m_normal * 0.5, f"color del fondo a 8 px, lejos de la nebulosa: {m_capas:.2f} con capas frente a {m_normal:.2f}")
    # Media resolución y solo_base
    base, capa, mascara, peso = procesado.procesar_capas(objeto, U, 1, aj, escala=0.5, balance=balance, solo_base=True)
    comprobar(base.shape == (320, 320, 3) and capa.shape == base.shape and mascara.shape == (320, 320) and peso.shape == (320, 320),
              "solo_base a media resolución: base, capa, máscara y peso del objeto del tamaño esperado")
    comprobar(0 <= capa.min() and capa.max() <= 1 and capa.max() > 0.3, f"la capa estirada llega a {capa.max():.2f}")
    return base, capa, aj


def prueba_paridad(base, capa, aj):
    print("3. Paridad servidor / navegador de los ajustes rápidos con capas")
    curvas_e = {"rgb": [[0.0, 0.0], [0.5, 0.35], [1.0, 1.0]]}
    ajustes = dict(aj, temperatura=0.3, brillo=0.2, scnr=0.8, scnr_estrellas=True, saturacion=1.7, saturacion_estrellas=1.2,
                   tamano_estrellas=60, curvas=None, curvas_estrellas=curvas_e, realce=0.6)
    # El peso del realce, como lo recibe el navegador: en 8 bits. Aquí se fuerza una rampa para
    # que haya de todo (la nebulosa de esta prueba es pequeña y el peso real casi no la marca)
    peso = np.clip(np.round(np.tile(np.linspace(0, 1, base.shape[1], dtype=np.float32), (base.shape[0], 1)) * 255), 0, 255) / 255.0
    servidor = np.clip(procesado.ajustes_rapidos_capas(base, capa, ajustes, fondo=procesado.fondo_cielo(base), peso=peso) * 255 + 0.5, 0, 255).astype(np.uint8)
    # Lo mismo en 8 bits, paso a paso como retoque.js (tablas de 256 + píxel a píxel)
    b8 = np.clip(base * 255 + 0.5, 0, 255).astype(np.uint8).astype(np.float32) / 255.0
    fondo = procesado.fondo_cielo(base)

    def previas(img, fondo, t, b):
        gan = np.array([1 + 0.3 * t, 1, 1 - 0.3 * t], dtype=np.float32)
        v = fondo + (img - fondo) * gan
        return np.power(np.clip(v, 0, 1), 2 ** (-b))

    def scnr(img, f):
        ref = (img[..., 0] + img[..., 2]) / 2
        exceso = np.clip(img[..., 1] - ref, 0, None)
        out = img.copy()
        out[..., 1] = np.clip(out[..., 1] - f * exceso, 0, None)
        return out

    def saturar(img, gan):
        V = img.max(axis=2); mn = img.min(axis=2)
        S = np.where(V > 0, (V - mn) / np.maximum(V, 1e-9), 0)
        S1 = frenar_js(np.minimum(gan * S, 1), S)
        g = (S1 / np.maximum(S, 1e-9))[..., None]
        return np.where((V > 0)[..., None] & (V > mn)[..., None], V[..., None] - g * (V[..., None] - img), img)
    def realzar(img, cantidad):          # retoque.js: entre el brillo y el SCNR
        cielo = previas(fondo.reshape(1, 1, 3), fondo, 0.3, 0.2)
        d = img - cielo
        D = np.clip(d.max(axis=2), 0, None) / 0.10
        g = 1 + cantidad * 3 * peso / (1 + D * D)
        return np.clip(cielo + d * g[..., None], 0, 1)
    o = saturar(scnr(realzar(previas(b8, fondo, 0.3, 0.2), 0.6), 0.8), 1.7)
    # El tamaño va antes que el color: la capa reducida (catálogo + gaussianas), cuantizada a 8 bits
    r8 = np.clip(np.round(procesado.reducir_estrellas(capa, 0.6) * 255), 0, 255).astype(np.float32) / 255.0
    e = saturar(scnr(previas(r8, np.zeros(3, np.float32), 0.3, 0.2), 0.8), 1.2)
    e = procesado.aplicar_curvas(np.clip(e, 0, 1).astype(np.float32), curvas_e)          # curvas propias de las estrellas
    nav = np.clip((1 - (1 - o) * (1 - e)) * 255 + 0.5, 0, 255).astype(np.uint8)
    dif = np.abs(servidor.astype(int) - nav.astype(int))
    comprobar(np.percentile(dif, 99.5) <= 2 and dif.max() <= 6, f"diferencia p99,5 = {np.percentile(dif, 99.5):.0f}, máx = {dif.max()} niveles")


def frenar_js(S1, S):
    """El freno de la saturación como en static/js/retoque.js (procesado.frenar_saturacion)."""
    R, T = procesado.SATURACION_RODILLA, procesado.SATURACION_TOPE
    frenada = np.where(S1 > R, R + (T - R) * np.tanh((S1 - R) / (T - R)), S1)
    return np.maximum(frenada, np.minimum(S, S1))


def prueba_encogido():
    print("7. Reducir las estrellas (catálogo + campanas de Gauss)")
    h, w = 240, 1200
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    capa = np.zeros((h, w, 3), np.float32)
    # Tres estrellas aisladas: pequeña débil, media y grande saturada con la cima plana (como
    # las deja el estirado), cada una con su color (x, y, pico, sigma, color)
    estrellas = ((200, 60, 0.4, 1.2, (1.0, 0.8, 0.6)), (600, 120, 0.8, 2.0, (0.7, 0.8, 1.0)), (1000, 180, 1.0, 3.0, (1.0, 1.0, 1.0)))
    for x0, y0, p, s, col in estrellas:
        g = np.minimum(1.4 * p * np.exp(-((xx - x0) ** 2 + (yy - y0) ** 2) / (2 * s * s)), p)    # cima plana en p
        capa = np.maximum(capa, g[..., None] * np.array(col, np.float32))
    cat = procesado.catalogo_estrellas(capa)
    comprobar(len(cat) == 3, f"catálogo: {len(cat)} estrellas (3 esperadas)")
    orden = np.argsort(cat[:, 0])
    cat_o = cat[orden]
    comprobar(all(abs(c[0] - e[0]) < 0.5 and abs(c[1] - e[1]) < 0.5 for c, e in zip(cat_o, estrellas)),
              "centros a menos de medio píxel")
    comprobar(cat_o[0, 2] < cat_o[1, 2] < cat_o[2, 2], f"sigmas en orden: {[round(float(v), 2) for v in cat_o[:, 2]]} px")
    comprobar(np.allclose(procesado.reducir_estrellas(capa, 1.0, cat), capa), "tamaño 100 %: la capa original intacta")

    def anchura(img, x0, y0):
        """Sigma (px) del perfil por el segundo momento a lo largo de la fila del centro."""
        fila = img[y0, x0 - 30:x0 + 31].max(axis=1).astype(np.float64)
        d = np.arange(-30, 31, dtype=np.float64)
        return float(np.sqrt(np.sum(d * d * fila) / max(np.sum(fila), 1e-9)))
    r50 = procesado.reducir_estrellas(capa, 0.5, cat, halo=0.0)          # campana de Gauss (la 13 prueba el halo)
    s_pintada = [float(c[2]) for c in cat_o]
    s_50 = [anchura(r50, x, y) for x, y, __, __, __ in estrellas]
    comprobar(s_50[0] < s_50[1] < s_50[2], f"al 50 % las brillantes siguen siendo mayores: {[round(v, 2) for v in s_50]} px")
    proporciones = [a / b for a, b in zip(s_50, s_pintada)]
    comprobar(all(0.45 <= q <= 0.75 for q in proporciones[1:]), f"y encogen en la misma proporción (≈ la mitad): {[round(q, 2) for q in proporciones]}")
    picos = [float(r50[y, x].max()) for x, y, __, __, __ in estrellas]
    comprobar(all(abs(a - e[2]) < 0.02 for a, e in zip(picos, estrellas)), f"conservan el pico: {[round(v, 2) for v in picos]}")
    color = r50[120, 600]
    comprobar(color[2] > color[0], f"y su color (la media, azulada: {np.round(color, 2).tolist()})")
    # La saturada conserva una cima, encogida en la misma proporción, y fuera de ella baja en campana
    fila = r50[180, 1000:1010].max(axis=1)
    cima_50 = int(np.sum(fila >= 0.99))
    cima_100 = int(np.sum(capa[180, 1000:1010].max(axis=1) >= 0.99))
    fuera = fila[cima_50:cima_50 + 4]
    comprobar(cima_100 >= 2 and 0.3 <= cima_50 / cima_100 <= 0.7 and all(a > b for a, b in zip(fuera, fuera[1:])),
              f"la saturada, con la cima encogida ({cima_100} → {cima_50} px) y en campana fuera: {np.round(fila, 2).tolist()}")
    r10 = procesado.reducir_estrellas(capa, 0.1, cat, halo=0.0)
    visibles = [float(r10[y, x].max()) for x, y, __, __, __ in estrellas]
    comprobar(all(v > 0.02 for v in visibles), f"al 10 % siguen todas, más tenues: {[round(v, 2) for v in visibles]}")
    comprobar(procesado.reducir_estrellas(capa, 0.0, cat).max() == 0.0, "tamaño 0 %: desaparecen todas")
    # Empaquetado para el navegador (10 bytes por estrella) y vuelta
    import editor_fotos
    vuelta = editor_fotos.desempaquetar_catalogo(editor_fotos.empaquetar_catalogo(cat))
    comprobar(len(editor_fotos.empaquetar_catalogo(cat)) == 10 * len(cat) and np.allclose(vuelta[:, :6], cat[:, :6], atol=[0.04, 0.04, 0.006, 0.003, 0.003, 0.003])
              and np.allclose(vuelta[:, 6], cat[:, 6], rtol=0.012),
              "catálogo empaquetado en 10 bytes por estrella y desempaquetado igual")


def prueba_estirado_estrellas():
    print("8. Estirado propio de las estrellas")
    original, objeto, U, __ = cielo_sintetico()
    aj = dict(procesado.ESTILOS["seestar"], estirado="multiescala", curvas=None)
    balance = {"r": 1.1, "b": 1.3, "n": 50}

    def capa(**extra):
        return procesado.procesar_capas(objeto, U, 1, dict(aj, **extra), escala=1.0, balance=balance, solo_base=True)[1]
    c0, c_comp, c_mas, c_menos = capa(), capa(compresion_estrellas=0.8), capa(intensidad_estrellas=0.5), capa(intensidad_estrellas=-0.5)
    meseta = lambda c: int((c.max(axis=2) >= c.max() - 0.01).sum())
    comprobar(meseta(c_comp) < meseta(c0), f"la compresión de los núcleos achica la cima plana: {meseta(c0)} → {meseta(c_comp)} px")
    comprobar(c_menos.sum() < c0.sum() < c_mas.sum(), "la intensidad sube y baja la luz de las estrellas")
    base0 = procesado.procesar_capas(objeto, U, 1, aj, escala=1.0, balance=balance, solo_base=True)[0]
    base1 = procesado.procesar_capas(objeto, U, 1, dict(aj, intensidad_estrellas=0.5, compresion_estrellas=0.8), escala=1.0, balance=balance, solo_base=True)[0]
    comprobar(np.array_equal(base0, base1), "y ninguna de las dos toca el objeto ni el fondo")
    comprobar(np.allclose(capa(intensidad_estrellas=0.0, compresion_estrellas=0.0), c0), "con las dos a 0, el estirado de la foto")


def prueba_capas_guardadas():
    print("4. Capas guardadas junto a la galería")
    carpeta_antes = estrellas_aparte.CARPETA_CAPAS
    with tempfile.TemporaryDirectory() as tmp:
        estrellas_aparte.CARPETA_CAPAS = os.path.join(tmp, "capas")
        try:
            ruta_fits = os.path.join(tmp, "Objeto_20261024_210000.fits")
            fits.writeto(ruta_fits, np.zeros((3, 16, 16), np.float32))
            comprobar(not estrellas_aparte.hay_capas(ruta_fits) and estrellas_aparte.cargar_capas(ruta_fits) is None, "sin capas: hay_capas False y cargar_capas None")
            os.makedirs(estrellas_aparte.CARPETA_CAPAS)
            r_obj, r_est = estrellas_aparte.rutas_capas(ruta_fits)
            hdr = fits.Header(); hdr["SRCMTIME"] = float(os.path.getmtime(ruta_fits))
            fits.writeto(r_obj, np.full((3, 16, 16), 100.0, np.float32), hdr)
            fits.writeto(r_est, np.full((3, 16, 16), 32768, np.uint16), hdr)
            comprobar(estrellas_aparte.hay_capas(ruta_fits), "con la pareja y la misma fecha: hay_capas True")
            objeto, U = estrellas_aparte.cargar_capas(ruta_fits)
            comprobar(objeto.shape == (3, 16, 16) and abs(float(U.mean()) - 0.5) < 1e-3, "cargar_capas: objeto en ADU y U en fracción (uint16 / 65535)")
            hdr["SRCMTIME"] = float(os.path.getmtime(ruta_fits)) - 100
            fits.writeto(r_obj, np.zeros((3, 16, 16), np.float32), hdr, overwrite=True)
            comprobar(not estrellas_aparte.hay_capas(ruta_fits), "un FITS más nuevo que sus capas invalida la pareja")
            base_nueva = os.path.join(tmp, "Pacman_20261024_210000")
            estrellas_aparte.renombrar_capas(os.path.splitext(ruta_fits)[0], base_nueva)
            comprobar(os.path.isfile(os.path.join(estrellas_aparte.CARPETA_CAPAS, "Pacman_20261024_210000" + estrellas_aparte.SUFIJO_OBJETO)), "renombrar_capas sigue a la foto")
            estrellas_aparte.borrar_capas(base_nueva)
            comprobar(not os.listdir(estrellas_aparte.CARPETA_CAPAS), "borrar_capas deja la carpeta vacía")
        finally:
            estrellas_aparte.CARPETA_CAPAS = carpeta_antes


def prueba_progreso():
    print("5. Lector de --machine-progress")
    f, e = estrellas_aparte._leer_progreso('{"schema":"starnetastro.cli.progress.v1","event":"progress","stage":"inference","current":9,"total":36,"percent":25.0}')
    comprobar(f == 0.25 and not e, "progress percent 25 → 0,25")
    f, e = estrellas_aparte._leer_progreso('{"schema":"starnetastro.cli.progress.v1","event":"error","stage":"processing","ok":false,"message":"Creating failed for FITS image\\nmas"}')
    comprobar(f is None and e == "Creating failed for FITS image", "error → mensaje de la primera línea")
    comprobar(estrellas_aparte._leer_progreso("Info [input_range]: scalar_samples=1") == (None, ""), "texto suelto → nada")
    comprobar(estrellas_aparte._leer_progreso('{"schema":"x","event":"finish"}')[0] == 1.0, "finish → 1,0")


def prueba_arranque_fallido():
    print("6. StarNet2 que no arranca: códigos de Windows y modo sin diálogos")
    for codigo in (0xC0000135, -1073741515, 0xC0000139, 0xC0000142):
        comprobar("Visual C++" in estrellas_aparte._explicar_codigo(codigo), f"código {codigo} → aviso del Visual C++")
    comprobar("procesador" in estrellas_aparte._explicar_codigo(0xC000001D), "instrucción ilegal → aviso del procesador")
    comprobar(estrellas_aparte._explicar_codigo(1) == "" and estrellas_aparte._explicar_codigo(None) == "",
              "un fallo normal (código 1) no se confunde con un arranque fallido")
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        antes = k32.GetErrorMode()
        with estrellas_aparte._sin_dialogos():
            dentro = k32.GetErrorMode()
        despues = k32.GetErrorMode()
        comprobar(dentro & estrellas_aparte.SIN_DIALOGOS == estrellas_aparte.SIN_DIALOGOS and despues == antes,
                  f"modo de errores: 0x{antes:X} → 0x{dentro:X} dentro → 0x{despues:X} al salir")

def prueba_contraste_sin_estrellas():
    print("9. Contraste local sin estrellas")
    rng = np.random.default_rng(3)
    n = 400
    # Cielo con ruido de escala media (el moteado que deja la reducción de ruido) y una nebulosa
    ruido = rng.normal(0, 1, (n, n)).astype(np.float32)
    import cv2
    ruido = cv2.GaussianBlur(ruido, (0, 0), 6.0)
    ruido *= 0.012 / ruido.std()
    yy, xx = np.mgrid[0:n, 0:n]
    nebulosa = 0.45 * np.exp(-((xx - 200) ** 2 + (yy - 200) ** 2) / (2 * 50.0 ** 2))
    detalle = 0.06 * np.sin(xx / 6.0) * np.exp(-((xx - 200) ** 2 + (yy - 200) ** 2) / (2 * 40.0 ** 2))
    L = np.clip(0.10 + ruido + nebulosa + detalle, 0, 1).astype(np.float32)
    rgb = np.repeat(L[..., None], 3, axis=2)
    normal = procesado.contraste_local(rgb, 0.7).mean(axis=2)
    protegido = procesado.contraste_local(rgb, 0.7, proteger_cielo=True).mean(axis=2)
    cielo = (np.hypot(xx - 200, yy - 200) > 170)
    centro = (np.hypot(xx - 200, yy - 200) < 30)
    def moteado(img):
        return float(img[cielo].std())
    m0, mn, mp = moteado(L), moteado(normal), moteado(protegido)
    print(f"     moteado del cielo: original {m0:.4f}, contraste {mn:.4f}, protegido {mp:.4f}")
    comprobar(mn > 1.3 * m0, "sin proteger, CLAHE agranda el moteado del cielo")
    comprobar(mp < 1.15 * m0, "protegido, el cielo queda como estaba")
    dif = float(np.abs(normal[centro] - protegido[centro]).max())
    comprobar(dif < 0.01, f"la nebulosa recibe el mismo contraste (diferencia {dif:.4f})")



def prueba_halo_brillante():
    print("10. Estrellas débiles sobre el halo de una brillante")
    n = 240
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    r2 = (xx - 120) ** 2 + (yy - 120) ** 2
    # Una brillante naranja con el núcleo cortado (cima plana) y un halo ancho
    perfil = np.clip(2.5 * np.exp(-r2 / (2 * 10.0 ** 2)) + 0.5 * np.exp(-r2 / (2 * 22.0 ** 2)), 0, 1)
    capa = perfil[..., None] * np.array([1.0, 0.7, 0.35], np.float32)
    # Seis débiles blancas a 32 px, encima del halo, y una aislada
    debiles = [(120 + 32 * np.cos(a), 120 + 32 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 6, endpoint=False)]
    for x, y in debiles + [(30.0, 30.0)]:
        g = 0.2 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2))
        capa = 1 - (1 - capa) * (1 - g[..., None])
    capa = capa.astype(np.float32)
    cat = procesado.catalogo_estrellas(capa)
    def cerca(x, y, r=3.0):
        d = np.hypot(cat[:, 0] - x, cat[:, 1] - y)
        return cat[d < r]
    halladas = [cerca(x, y) for x, y in debiles]
    comprobar(all(len(h) == 1 for h in halladas), "las seis débiles, una vez cada una")
    sig = [float(h[0, 2]) for h in halladas if len(h)]
    comprobar(sig and max(sig) < 2.6, f"con su anchura, no la del halo (sigma hasta {max(sig or [0]):.2f} px; reales 1,6)")
    color = [h[0, 3:6] / h[0, 3:6].max() for h in halladas if len(h)]
    comprobar(color and min(float(c[2]) for c in color) > 0.75, "con su color blanco, no el naranja de la brillante")
    sobran = [e for e in cat if np.hypot(e[0] - 120, e[1] - 120) < 28 and np.hypot(e[0] - 120, e[1] - 120) > 3]
    comprobar(not sobran, f"ninguna estrella inventada dentro del halo ({len(sobran)})")
    comprobar(len(cerca(120, 120)) == 1 and float(cerca(120, 120)[0, 2]) > 8, "la brillante sigue siendo una, y grande")
    aislada = cerca(30, 30)
    comprobar(len(aislada) == 1 and abs(float(aislada[0, 2]) - 1.6) < 0.4, "la aislada se mide igual")



def prueba_cima_blanca():
    print("11. La cima blanca de las brillantes al reducir")
    n = 120
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    # Como la deja el estirado: color naranja por una sobreexposición de 4, recortado canal a canal
    color = np.array([1.0, 0.7, 0.4], np.float32)
    G = np.exp(-((xx - 60) ** 2 + (yy - 60) ** 2) / (2 * 3.0 ** 2))
    capa = np.minimum(4.0 * G[..., None] * color, 1.0).astype(np.float32)
    cat = procesado.catalogo_estrellas(capa)
    comprobar(len(cat) == 1, f"una estrella ({len(cat)})")
    x, y, s, r, g, b, A = cat[0]
    comprobar(abs(A - 4.0) < 0.6, f"sobreexposición medida {A:.2f} (real 4)")
    comprobar(abs(s - 3.0) < 0.3, f"sigma de la gaussiana, no la de la cima plana: {s:.2f} px (real 3)")
    col = np.array([r, g, b]) / max(r, g, b)
    comprobar(np.allclose(col, color, atol=0.05), f"color de los píxeles sin cortar: {np.round(col, 2).tolist()}")
    pintada = procesado.pintar_estrellas(cat, capa.shape[:2], 1.0, halo=0.0)
    comprobar(np.abs(pintada - capa).max() < 0.08, f"pintada al 100 %, igual que la original (máx {np.abs(pintada - capa).max():.3f})")
    r50 = procesado.pintar_estrellas(cat, capa.shape[:2], 0.5, halo=0.0)
    comprobar(r50[60, 60].min() > 0.97, f"al 50 %, la cima sigue blanca: {np.round(r50[60, 60], 2).tolist()}")
    halo = r50[60, 60 + 4]
    comprobar(halo[2] < 0.6 * halo[0], f"y el halo sigue naranja: {np.round(halo, 2).tolist()}")
    def radio_cima(img):
        return int(np.sum(img[60, 60:90].min(axis=1) >= 0.97))
    comprobar(0.3 <= radio_cima(r50) / max(radio_cima(capa), 1) <= 0.7, f"cima blanca de {radio_cima(capa)} a {radio_cima(r50)} px")
    r10 = procesado.pintar_estrellas(cat, capa.shape[:2], 0.1, halo=0.0)
    comprobar(r10[60, 60].max() < 0.97 and r10[60, 60, 2] < 0.6 * r10[60, 60, 0],
              f"al 10 % se apaga, cima incluida, y queda de su color: {np.round(r10[60, 60], 2).tolist()}")
    # Cima con huecos (como la brillante de M 17 en la vista previa: 0,93 entre zonas de 0,99):
    # varios máximos locales en la misma cima, pero una sola estrella
    hueco = 1.0 - 0.07 * np.exp(-((xx - 60) ** 2 + (yy - 60) ** 2) / (2 * 1.5 ** 2))
    con_huecos = (capa * np.minimum(hueco, 1.0)[..., None] * (1.0 - 0.06 * (np.sin(xx) * np.sin(yy) > 0.7))[..., None]).astype(np.float32)
    cat_h = procesado.catalogo_estrellas(con_huecos)
    d = np.hypot(cat_h[:, 0] - 60, cat_h[:, 1] - 60)
    comprobar(int((d < 15).sum()) == 1, f"cima con huecos: una sola estrella ({int((d < 15).sum())})")



def prueba_sombra_objeto():
    print("12. Sin resplandor ni sombra alrededor del objeto")
    rng = np.random.default_rng(7)
    n = 800
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    r = np.hypot(xx - 400, yy - 400)
    # Cielo con ruido y una nebulosa azulada brillante de 60 px de radio (en ADU, lineal)
    cielo = 1000.0 + rng.normal(0, 20, (n, n)).astype(np.float32)
    nebulosa = 4000.0 * np.exp(-(r / 45.0) ** 4)
    rgb = np.stack([cielo + 0.6 * nebulosa, cielo + 0.9 * nebulosa, cielo + 1.3 * nebulosa], axis=2).astype(np.float32)
    out = procesado.suavizar_fondo_sin_estrellas(rgb, 0.65, sigma_px=128.0)
    L, L0 = out.mean(axis=2), rgb.mean(axis=2)
    def anillo(img, r0, r1):
        return float(np.median(img[(r >= r0) & (r < r1)]))
    lejos = anillo(L0, 330, 380)
    # Rellenar los huecos de un cielo con ruido lo sube un poco en TODAS partes (aquí un 0,6 %,
    # con el ruido sin reducir); el resplandor sería que subiera más cerca del objeto que lejos
    subida_lejos = (anillo(L, 330, 380) - lejos) / lejos * 100
    subida = [(anillo(L, a, a + 20) - anillo(L0, a, a + 20)) / lejos * 100 - subida_lejos for a in (120, 160, 200, 240)]
    comprobar(max(abs(v) for v in subida) < 0.1,
              f"el cielo alrededor no se levanta más que lejos: {[round(v, 2) for v in subida]} % (lejos {subida_lejos:.2f} %)")
    color = out[(r >= 120) & (r < 200)].mean(axis=0)
    comprobar(abs(color[2] / color[0] - 1.0) < 0.01, f"ni se tiñe del color de la nebulosa (B/R {color[2] / color[0]:.3f})")


def prueba_huecos_cielo():
    print("12b. Huecos del cielo: se rellena el moteado, no las nebulosas oscuras")
    import cv2
    rng = np.random.default_rng(11)
    n = 800
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    # Cielo ya sin grano fino (como tras reducir el ruido), con moteado de ~30 px y una
    # nebulosa oscura alargada diez veces más honda
    moteado = cv2.GaussianBlur(rng.normal(0, 1, (n, n)).astype(np.float32), (0, 0), 12)
    moteado *= 3.0 / moteado.std()
    elipse = ((xx - 200) / 60.0) ** 2 + ((yy - 600) / 18.0) ** 2
    L0 = (1000.0 + moteado - 40.0 * np.exp(-elipse) + rng.normal(0, 1.0, (n, n))).astype(np.float32)
    rgb = np.stack([L0, L0, L0], axis=2)
    lejos = np.hypot(xx - 200, yy - 600) > 200
    hueco0 = float(np.percentile(L0[lejos], 1) - np.median(L0[lejos]))
    oscura0 = float(np.median(L0[elipse < 0.3]) - np.median(L0[lejos]))
    for con_estrellas, queda_max in ((False, 0.25), (True, 0.5)):
        # Con fuerza 0,3, por encima de FUERZA_CIELO_PLENA: el cielo se limpia del todo
        L = procesado.suavizar_fondo_sin_estrellas(rgb, 0.3, sigma_px=128.0, con_estrellas=con_estrellas).mean(axis=2)
        hueco = float(np.percentile(L[lejos], 1) - np.median(L[lejos]))
        oscura = float(np.median(L[elipse < 0.3]) - np.median(L[lejos]))
        donde = "con estrellas" if con_estrellas else "sin estrellas"
        comprobar(hueco / hueco0 < queda_max, f"{donde}: los huecos del moteado se rellenan ({hueco0:.1f} -> {hueco:.1f} ADU)")
        comprobar(oscura / oscura0 > 0.9, f"{donde}: la nebulosa oscura se conserva ({oscura0:.1f} -> {oscura:.1f} ADU)")
    # Con fuerza 0 no se toca nada
    comprobar(procesado.suavizar_fondo_sin_estrellas(rgb, 0.0) is rgb, "con la reducción de ruido a 0 no se toca")



def prueba_halo_moffat():
    print("13. Halo de las estrellas (perfil de Moffat)")
    n = 160
    cat = np.array([[80.0, 80.0, 3.0, 0.6, 0.45, 0.3, 1.0]], np.float32)      # una estrella naranja sin cima
    comprobar(procesado.beta_halo(0.0) is None and abs(procesado.beta_halo(0.75) - 2.0) < 1e-6 and abs(procesado.beta_halo(1.0) - 1.5) < 1e-6,
              "halo 0 = campana de Gauss, 0,75 = beta 2, 1 = beta 1,5")
    def radio(img, f):
        fila = img[80, 80:160].max(axis=1)
        return float(np.interp(f * fila[0], fila[::-1], np.arange(len(fila))[::-1]))
    g = procesado.pintar_estrellas(cat, (n, n), 0.5, halo=0.0)
    m = procesado.pintar_estrellas(cat, (n, n), 0.5, halo=0.75)
    comprobar(abs(float(m[80, 80].max()) - 0.6) < 0.01 and abs(float(g[80, 80].max()) - 0.6) < 0.01, "el mismo pico")
    comprobar(abs(radio(m, 0.5) - radio(g, 0.5)) < 0.15, f"la misma media altura ({radio(g, 0.5):.2f} y {radio(m, 0.5):.2f} px)")
    alas_g, alas_m = radio(g, 0.05) / radio(g, 0.5), radio(m, 0.05) / radio(m, 0.5)
    comprobar(abs(alas_g - 2.08) < 0.1 and abs(alas_m - 2.89) < 0.15, f"alas más largas: al 5 % del pico, {alas_g:.2f} frente a {alas_m:.2f} medias alturas (teoría 2,08 y 2,89)")
    col = m[80, 86] / m[80, 86].max()
    comprobar(np.allclose(col, [1.0, 0.75, 0.5], atol=0.02), f"y el halo de su color: {np.round(col, 2).tolist()}")
    hasta = int(np.max(np.nonzero(m[80].max(axis=1) > 0)[0]))
    comprobar(m[80, hasta].max() * 255 < 1.0 and hasta - 80 < procesado.HALO_RADIO_PINTADO, f"hasta medio nivel de 8 bits ({hasta - 80} px)")
    # Por defecto, Moffat beta 2 en los ajustes rápidos
    comprobar(procesado.HALO_ESTRELLAS == 0.75, "por defecto halo 0,75 (beta 2)")



def prueba_comprobar_instalacion():
    print("14. Comprobar la instalación de StarNet2 (tarjeta de Configuración)")
    comprobar(estrellas_aparte._numero_version("starnet2.EXE version: 2.6.2\n") == "2.6.2", "versión leída de «starnet2.EXE version: 2.6.2»")
    vc = estrellas_aparte.visual_cpp_instalado()
    comprobar(vc in (True, False) if os.name == "nt" else vc is None, f"Visual C++ en System32: {vc}")
    antes = estrellas_aparte.ruta_starnet
    try:
        estrellas_aparte.ruta_starnet = lambda: ""
        i = estrellas_aparte.comprobar_instalacion()
        comprobar(not i["instalado"] and not i["funciona"] and "ruta_starnet" in i["aviso"] and i["url_descarga"].startswith("https://"),
                  "sin StarNet2: no instalado, aviso con dónde se busca y la página de descarga")
        estrellas_aparte.ruta_starnet = lambda: sys.executable
        i = estrellas_aparte.comprobar_instalacion()     # python --version contesta: «funciona» con su número
        comprobar(i["funciona"] and i["version"].count(".") >= 1 and not i["aviso"], f"un ejecutable que arranca: funciona, versión {i['version']}")
        estrellas_aparte.ruta_starnet = lambda: os.path.join(tempfile.gettempdir(), "no_existe_starnet2.exe")
        i = estrellas_aparte.comprobar_instalacion()
        comprobar(i["instalado"] and not i["funciona"] and i["aviso"], f"una ruta que no arranca: aviso «{i['aviso'][:60]}»")
    finally:
        estrellas_aparte.ruta_starnet = antes

def prueba_cola():
    print("15. Cola de estrellas aparte y un solo StarNet2 a la vez")
    import time
    import threading
    import cola_estrellas
    hechas, errores = [], []

    def trabajo(nombre, segundos, fallar=False):
        def t(progreso):
            progreso("trabajando en " + nombre)
            time.sleep(segundos)
            if fallar:
                raise RuntimeError("fallo a propósito")
            hechas.append(nombre)
            return "hecha " + nombre
        return t
    inicio = time.time()
    d1 = cola_estrellas.encolar("a.jpg", trabajo("a", 0.3))
    d2 = cola_estrellas.encolar("b.jpg", trabajo("b", 0.1, fallar=True))
    d3 = cola_estrellas.encolar("c.jpg", trabajo("c", 0.1))
    comprobar(time.time() - inicio < 0.1, "encolar vuelve al momento (el guardado no espera)")
    comprobar((d1, d2, d3) == (0, 1, 2), f"cuántas hay por delante: {(d1, d2, d3)}")
    time.sleep(0.1)
    e = cola_estrellas.estado()
    comprobar(e["archivo"] == "a.jpg" and e["pendientes"] == ["b.jpg", "c.jpg"] and "a" in e["mensaje"], f"estado para la web: {e['archivo']}, {e['pendientes']}")
    comprobar(cola_estrellas.esperar(5), "la cola se vacía")
    e = cola_estrellas.estado()
    comprobar(hechas == ["a", "c"], f"de una en una y por orden; un fallo no para las demás: {hechas}")
    comprobar(e["hechas"] >= 2 and e["ultima"] == "hecha c" and e["ultimo_ok"], f"la última: {e['ultima']}")

    # Un solo StarNet2 a la vez: dos separaciones del mismo FITS a la vez → una pasa StarNet2, la otra usa sus capas
    carpeta_antes, separar_antes = estrellas_aparte.CARPETA_CAPAS, estrellas_aparte.separar
    with tempfile.TemporaryDirectory() as tmp:
        estrellas_aparte.CARPETA_CAPAS = os.path.join(tmp, "capas")
        ruta_fits = os.path.join(tmp, "Objeto_20261025_210000.fits")
        fits.writeto(ruta_fits, np.full((3, 16, 16), 1000.0, np.float32))
        a_la_vez, maximo, llamadas, prioridades = [0], [0], [0], []
        def falso(cubo, progreso=None, cabecera=None, prioridad_baja=False):
            a_la_vez[0] += 1; llamadas[0] += 1; prioridades.append(prioridad_baja)
            maximo[0] = max(maximo[0], a_la_vez[0])
            time.sleep(0.3)
            a_la_vez[0] -= 1
            return cubo * 0.5, np.zeros_like(cubo)
        estrellas_aparte.separar = falso
        try:
            mensajes = []
            hilos = [threading.Thread(target=estrellas_aparte.separar_fits, args=(ruta_fits,),
                                      kwargs={"progreso": lambda f, t: mensajes.append(t), "prioridad_baja": i == 0}) for i in range(2)]
            for h in hilos:
                h.start(); time.sleep(0.05)
            for h in hilos:
                h.join()
        finally:
            estrellas_aparte.separar, estrellas_aparte.CARPETA_CAPAS = separar_antes, carpeta_antes
        comprobar(maximo[0] == 1 and llamadas[0] == 1, f"un solo StarNet2 a la vez y la segunda usa las capas de la primera ({llamadas[0]} llamada)")
        comprobar(any("Esperando" in (t or "") for t in mensajes), "la segunda dice que espera")
        comprobar(prioridades == [True], "la de la cola, con prioridad baja")


def prueba_color_selectivo(base, capa, aj):
    print("16. Color selectivo (el cuentagotas del editor)")
    # a) Lo que llega de la web o del JSON se limpia y se limita
    n = procesado.normalizar_colores([{"tono": 725.04, "croma": 0.2, "anchura": 200, "saturacion": 9}, {"tono": "x", "croma": 0.1}, "nada",
                                      {"tono": 10, "croma": 0.1}] + [{"tono": 1, "croma": 0.1}] * 6)
    comprobar(len(n) == procesado.MAX_COLORES and n[0] == {"tono": 5.0, "croma": 0.2, "anchura": 90.0, "saturacion": 3.0}
              and n[1] == {"tono": 10.0, "croma": 0.1, "anchura": procesado.ANCHURA_COLOR, "saturacion": 1.0},
              f"normalizar_colores limpia, recorta a sus límites y deja {procesado.MAX_COLORES} como mucho")
    comprobar(procesado.normalizar_colores(None) == [] and procesado.normalizar_colores({"tono": 1}) == [] and procesado.normalizar_colores([{"tono": 1}]) == [],
              "sin colores válidos, lista vacía")

    # La foto normal (con estrellas), a media resolución, y sus ajustes rápidos de siempre
    original, __, __, __ = cielo_sintetico()
    f, estrellas, pequenas = procesado.procesar(original, 1, aj, escala=0.5, balance={"r": 1.1, "b": 1.3, "n": 50}, solo_base=True)
    ajustes = dict(aj, temperatura=0.3, brillo=0.2, scnr=0.8, scnr_estrellas=True, saturacion=1.6, saturacion_estrellas=1.0, curvas=None)
    fondo = procesado.fondo_cielo(f)
    antes = procesado.ajustes_rapidos(f, ajustes, estrellas, pequenas, fondo=fondo)

    # b) Sin colores, o con un color a saturación 1, la foto sale idéntica (las fotos ya guardadas no cambian)
    neutro = [{"tono": 300.0, "croma": 0.2, "anchura": 45.0, "saturacion": 1.0}]
    iguales = [np.array_equal(antes, procesado.ajustes_rapidos(f, dict(ajustes, colores=c), estrellas, pequenas, fondo=fondo)) for c in (None, [], neutro)]
    comprobar(all(iguales), "sin colores, o con un color a saturación 1, el resultado es idéntico bit a bit")

    # c) El cuentagotas: la mediana de un disco en el centro de la nebulosa, a la entrada de la
    # saturación (base + temperatura + brillo + SCNR), como retoque.muestra en el navegador
    def tono_croma(img):
        r, g, b = img[..., 0].astype(np.float64), img[..., 1].astype(np.float64), img[..., 2].astype(np.float64)
        V, C = img.max(axis=-1).astype(np.float64), (img.max(axis=-1) - img.min(axis=-1)).astype(np.float64)
        d = np.maximum(C, 1e-12)
        H = np.where(V == r, 60 * (g - b) / d, np.where(V == g, 120 + 60 * (b - r) / d, 240 + 60 * (r - g) / d))
        return np.where(H < 0, H + 360, H), C

    def entrada_saturacion(img, fondo_cielo):
        img = procesado.brillo_general(procesado.temperatura_color(img, 0.3, fondo=fondo_cielo), 0.2)
        return procesado.scnr_verde(img, 0.8)
    g = entrada_saturacion(f, fondo)
    h, w = g.shape[:2]
    yc, xc, R = int(h * 0.45), int(w * 0.55), 3
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    muestra = np.median(g[yc - R:yc + R + 1, xc - R:xc + R + 1][yy * yy + xx * xx <= R * R], axis=0)
    H0, C0 = tono_croma(muestra.reshape(1, 1, 3))
    color = {"tono": round(float(H0[0, 0]), 1), "croma": round(float(C0[0, 0]), 4), "anchura": 45.0, "saturacion": 2.0}
    comprobar(color["croma"] > 8 / 255, f"el centro de la nebulosa tiene color que tomar: tono {color['tono']:.0f}°, croma {color['croma'] * 255:.0f} niveles")
    despues = procesado.ajustes_rapidos(f, dict(ajustes, colores=[color]), estrellas, pequenas, fondo=fondo)

    def saturacion_hsv(img):
        return (img.max(axis=2) - img.min(axis=2)) / np.maximum(img.max(axis=2), 1e-6)
    nucleo = (slice(yc - 10, yc + 11), slice(xc - 10, xc + 11))
    s_antes, s_despues = float(np.median(saturacion_hsv(antes)[nucleo])), float(np.median(saturacion_hsv(despues)[nucleo]))
    comprobar(1.5 * s_antes < s_despues < 0.99, f"el color tocado gana saturación en la nebulosa sin llegar al tope ({s_antes:.2f} -> {s_despues:.2f} con ×2)")
    comprobar(np.abs(despues.max(axis=2) - antes.max(axis=2)).max() < 1e-4, "el brillo (V de HSV) no cambia")

    # d) Los otros colores no se tocan: a más de la anchura del tono elegido, ni un nivel
    Hg, Cg = tono_croma(g)
    lejos = (np.abs((Hg - color["tono"] + 180) % 360 - 180) > color["anchura"] + 1) & (Cg > 8 / 255)
    comprobar(lejos.sum() > 50 and np.array_equal(antes[lejos], despues[lejos]), f"los {int(lejos.sum())} píxeles de otros tonos quedan idénticos")

    # e) El cielo no se tiñe: su color medio no se mueve ni medio nivel
    L = g.mean(axis=2)
    m = float(np.median(L))
    mad = float(np.median(np.abs(L - m))) * 1.4826 + 1e-6
    cielo = (L < m + mad) & (pequenas < 0.05) & (np.hypot(*np.mgrid[0:h, 0:w][::-1] - np.array([xc, yc]).reshape(2, 1, 1)) > 0.3 * w)
    corrido = np.abs((despues - antes)[cielo].mean(axis=0)) * 255
    comprobar(cielo.sum() > 1000 and corrido.max() < 0.5, f"el cielo no se tiñe: se mueve {corrido.max():.2f} niveles de media")

    # f) El rango cae sin escalones, en tono y en croma, y vale 1 en el color tocado
    tonos = np.arange(0, 360, 0.25)
    por_tono = procesado.peso_color(tonos, np.full_like(tonos, color["croma"]), color)
    cromas = np.linspace(0, 1, 2001)
    por_croma = procesado.peso_color(np.full_like(cromas, color["tono"]), cromas, color)
    comprobar(abs(float(por_tono.max()) - 1.0) < 1e-3 and float(np.abs(np.diff(np.append(por_tono, por_tono[0]))).max()) < 0.01
              and float(np.abs(np.diff(por_croma)).max()) < 0.02 and por_croma[0] == 0 and por_croma[-1] > 0.999,
              f"el peso cae sin escalones (salto máximo {float(np.abs(np.diff(por_tono)).max()):.3f} por cuarto de grado) y los grises no entran")
    comprobar(float(procesado.peso_color(np.array([color["tono"] + color["anchura"] / 2]), np.array([1.0]), color)[0]) == np.float32(0.5),
              "a media anchura el peso es la mitad")

    # g) Paridad servidor / navegador: lo mismo en 8 bits, paso a paso como retoque.js
    def previas(img, fondo_cielo):
        gan = np.array([1 + 0.3 * 0.3, 1, 1 - 0.3 * 0.3], dtype=np.float32)
        return np.power(np.clip(fondo_cielo + (img - fondo_cielo) * gan, 0, 1), 2 ** (-0.2))

    def scnr(img, factor):
        exceso = np.clip(img[..., 1] - (img[..., 0] + img[..., 2]) / 2, 0, None)
        out = img.copy()
        out[..., 1] = np.clip(out[..., 1] - factor * exceso, 0, None)
        return out

    def peso_js(Hn, Cn, c):
        c0, c1 = max(0.1 * c["croma"], 2 / 255), max(c["croma"], 8 / 255)
        d = np.abs(Hn - c["tono"])
        d = np.where(d > 180, 360 - d, d)
        t = np.minimum((Cn - c0) / (c1 - c0), 1)
        return np.where((Cn > c0) & (d < c["anchura"]), 0.5 * (1 + np.cos(np.pi * d / c["anchura"])) * t * t * (3 - 2 * t), 0)

    def saturar(img, gan, colores):
        V, mn = img.max(axis=2), img.min(axis=2)
        gan = np.broadcast_to(np.asarray(gan, dtype=np.float64), V.shape).copy()
        Hn, Cn = tono_croma(img)
        mult = np.ones(V.shape)
        for c in colores:
            mult *= 1 + (c["saturacion"] - 1) * peso_js(Hn, Cn, c)
        S = np.where(V > 0, (V - mn) / np.maximum(V, 1e-9), 0)
        S1 = frenar_js(np.minimum(gan * S, 1), S)
        hueco = np.maximum(1 - S1, 1e-6)
        S2 = np.where(S1 * mult > S1, S1 + hueco * np.tanh((S1 * mult - S1) / hueco), S1 * mult)
        k = (np.where(mult != 1, S2, S1) / np.maximum(S, 1e-9))[..., None]
        return np.where((V > 0)[..., None] & (V > mn)[..., None], V[..., None] - k * (V[..., None] - img), img)

    def a8(img):
        return np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)
    segundo = dict(color, tono=(color["tono"] + 60) % 360, saturacion=0.3, anchura=30.0)
    colores = [color, segundo]
    servidor = a8(procesado.ajustes_rapidos(f, dict(ajustes, colores=colores), estrellas, pequenas, fondo=fondo))
    f8 = a8(f).astype(np.float32) / 255.0
    p8 = np.round(np.clip(pequenas * 15.0 + 0.5, 0, 15).astype(np.uint8) * 17 / 255.0, 6)       # la máscara llega en 16 niveles
    nav = a8(saturar(scnr(previas(f8, fondo), 0.8), 1.6 * (1 - p8) + 1.0 * p8, colores))
    dif = np.abs(servidor.astype(int) - nav.astype(int))
    comprobar(np.percentile(dif, 99.5) <= 2 and dif.max() <= 8, f"paridad sin capas, con dos colores: p99,5 = {np.percentile(dif, 99.5):.0f}, máx = {dif.max()} niveles")

    # h) Con las estrellas aparte: el color selectivo solo en el objeto, la capa de estrellas con su saturación
    fondo_b = procesado.fondo_cielo(base)
    aj_capas = dict(ajustes, saturacion_estrellas=1.2, tamano_estrellas=100, curvas_estrellas=None)
    gb = entrada_saturacion(base, fondo_b)
    hb, wb = gb.shape[:2]
    yb, xb = int(hb * 0.45), int(wb * 0.55)
    mb = np.median(gb[yb - R:yb + R + 1, xb - R:xb + R + 1][yy * yy + xx * xx <= R * R], axis=0)
    Hb, Cb = tono_croma(mb.reshape(1, 1, 3))
    color_b = {"tono": round(float(Hb[0, 0]), 1), "croma": round(float(Cb[0, 0]), 4), "anchura": 45.0, "saturacion": 2.0}
    sin = procesado.ajustes_rapidos_capas(base, capa, aj_capas, fondo=fondo_b)
    con = procesado.ajustes_rapidos_capas(base, capa, dict(aj_capas, colores=[color_b]), fondo=fondo_b)
    comprobar(float(np.abs(con - sin).max()) * 255 > 4, f"con capas el color tocado cambia el objeto ({float(np.abs(con - sin).max()) * 255:.0f} niveles)")
    # La capa de estrellas sola (sobre un objeto negro) y un color tomado de la estrella más coloreada: no cambia nada
    ge = entrada_saturacion(capa, np.zeros(3, np.float32))
    He, Ce = tono_croma(ge)
    ye, xe = np.unravel_index(int(np.argmax(Ce)), Ce.shape)
    color_e = {"tono": round(float(He[ye, xe]), 1), "croma": round(float(Ce[ye, xe]), 4), "anchura": 90.0, "saturacion": 0.0}
    negro = np.zeros_like(base)
    comprobar(color_e["croma"] > 0.1 and np.array_equal(procesado.ajustes_rapidos_capas(negro, capa, aj_capas, fondo=fondo_b),
                                                        procesado.ajustes_rapidos_capas(negro, capa, dict(aj_capas, colores=[color_e]), fondo=fondo_b)),
              "con capas las estrellas no se tocan, ni con el color tomado de una estrella")
    b8 = a8(base).astype(np.float32) / 255.0
    c8 = np.clip(np.round(capa * 255), 0, 255).astype(np.float32) / 255.0
    o = saturar(scnr(previas(b8, fondo_b), 0.8), 1.6, [color_b])
    e = saturar(scnr(previas(c8, np.zeros(3, np.float32)), 0.8), 1.2, [])
    nav = a8(1 - (1 - o) * (1 - e))
    dif = np.abs(a8(con).astype(int) - nav.astype(int))
    comprobar(np.percentile(dif, 99.5) <= 2 and dif.max() <= 8, f"paridad con capas: p99,5 = {np.percentile(dif, 99.5):.0f}, máx = {dif.max()} niveles")


def prueba_realce():
    print("17. Realce del objeto (solo con las estrellas aparte)")
    h = w = 900
    rng = np.random.default_rng(7)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = (xx - 450) ** 2 + (yy - 430) ** 2
    nucleo = 300.0 * np.exp(-r2 / (2 * 45.0 ** 2))              # lo brillante
    halo = 30.0 * np.exp(-r2 / (2 * 150.0 ** 2))                # lo débil: del orden del ruido de un píxel
    # Moteado del cielo: manchas de ~40 px de ±2 ADU, las que quedan al quitar las estrellas
    # (Nebulosa del Mago del 26-nov: 1,3 a 2 ADU a esa escala, con la parte débil en 10-20)
    import cv2
    moteado = cv2.GaussianBlur(rng.normal(0, 1.0, (h, w)).astype(np.float32), (0, 0), 18)
    moteado *= 2.0 / float(moteado.std())
    objeto = np.stack([420.0 + moteado + 1.0 * (nucleo + halo), 420.0 + moteado + 0.35 * (nucleo + halo), 420.0 + moteado + 0.3 * (nucleo + halo)])
    objeto = (objeto + rng.normal(0, 12.0, objeto.shape)).astype(np.float32)
    U = np.zeros_like(objeto)
    aj = dict(procesado.ESTILOS["seestar"], estirado="multiescala", curvas=None, gradiente=False)
    balance = {"r": 1.0, "b": 1.0, "n": 50}
    base, capa, __, peso = procesado.procesar_capas(objeto, U, 1, aj, escala=1.0, balance=balance, solo_base=True)
    fondo = procesado.fondo_cielo(base)
    r = np.sqrt(r2)
    cielo = r > 420                                                # el halo ya no llega (30·exp(-3,9) = 0,6 ADU)
    comprobar(peso.dtype == np.float32 and peso.shape == (h, w) and 0 <= peso.min() and peso.max() <= 1, "el peso es un mapa de 0 a 1 del tamaño de la base")
    anillos = [float(peso[(r >= a) & (r < a + 20)].mean()) for a in range(0, 320, 20)]
    print("     peso por radio (cada 40 px):", ", ".join(f"{v:.2f}" for v in anillos[::2]))
    comprobar(peso[r < 100].mean() > 0.8, f"la nebulosa entra ({peso[r < 100].mean():.2f} de media hasta 100 px del centro)")
    saltos = [a - b for a, b in zip(anillos, anillos[1:])]
    comprobar(min(saltos) > -0.02 and max(saltos) < 0.2,
              f"y el peso baja poco a poco hacia fuera, sin escalón (como mucho {max(saltos):.2f} entre anillos de 20 px)")
    comprobar((peso[cielo] > 0.5).mean() < 0.01, f"el moteado del cielo no ({100 * (peso[cielo] > 0.5).mean():.2f} % del cielo con peso > 0,5)")
    comprobar(max(peso[0].max(), peso[-1].max(), peso[:, 0].max(), peso[:, -1].max()) == 0, "en el borde de la foto el peso es 0")

    sin = procesado.ajustes_rapidos_capas(base, capa, dict(aj, tamano_estrellas=100), fondo=fondo)
    cero = procesado.ajustes_rapidos_capas(base, capa, dict(aj, tamano_estrellas=100, realce=0.0), fondo=fondo, peso=peso)
    comprobar(np.array_equal(sin, cero), "con el realce a 0 la foto sale idéntica")
    uno = procesado.ajustes_rapidos_capas(base, capa, dict(aj, tamano_estrellas=100, realce=1.0), fondo=fondo, peso=peso)
    debil, brillante = (r > 130) & (r < 170), r < 25
    nivel = float(np.median(sin[cielo].max(axis=1)))

    def sube(zona):
        return (float(np.median(uno[zona].max(axis=1))) - nivel) / max(float(np.median(sin[zona].max(axis=1))) - nivel, 1e-6)
    comprobar(sube(debil) > 2.0, f"lo débil del objeto sube ×{sube(debil):.1f} sobre el cielo")
    comprobar(sube(brillante) < 0.6 * sube(debil) and sube(brillante) >= 1.0, f"lo brillante, menos (×{sube(brillante):.2f})")
    cambio_cielo = float(np.abs(uno[cielo] - sin[cielo]).mean()) * 255
    comprobar(cambio_cielo < 0.3, f"y el cielo no cambia ({cambio_cielo:.2f} niveles de media)")
    # El color no cambia: la ganancia es la misma en los tres canales respecto al cielo
    # (se mira en el propio paso, antes del SCNR y la saturación, que sí dependen del brillo)
    realzada = procesado.realzar(base, peso, 1.0, fondo)
    d0, d1 = (base[debil] - fondo).mean(axis=0), (realzada[debil] - fondo).mean(axis=0)
    parecido = float(np.dot(d0, d1) / (np.linalg.norm(d0) * np.linalg.norm(d1)))
    comprobar(parecido > 0.99, f"ni el color de la nebulosa (lo que sobresale del cielo apunta al mismo color: coseno {parecido:.3f})")

    # El ruido que fija el punto negro: el mismo a toda resolución que a media (lo que se ve es lo que se guarda)
    rgb = np.ascontiguousarray(np.transpose(objeto, (1, 2, 0)))
    media = cv2.resize(rgb, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    s_toda, s_media = procesado.sigma_fondo_referencia(rgb, 1.0), procesado.sigma_fondo_referencia(media, 0.5)
    comprobar(abs(s_toda - s_media) < 1e-9 and s_media == procesado.sigma_fondo(media) and s_toda < 0.8 * procesado.sigma_fondo(rgb),
              f"el sigma del estirado es el de media resolución en los dos casos ({s_toda:.6f}; a toda resolución sería {procesado.sigma_fondo(rgb):.6f})")


def prueba_halos_saturadas():
    print("18. Halo de las estrellas saturadas en la capa sin estrellas")
    h = w = 900
    rng = np.random.default_rng(11)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ex, ey = 430.0, 470.0                                          # la estrella saturada
    r = np.hypot(xx - ex, yy - ey)
    halo = 12.0 * np.exp(-r / 70.0)                                # el halo: redondo, cae hacia fuera y es azul
    nx, ny = 600.0, 380.0                                          # una nebulosa al lado, dentro del radio del halo
    nebulosa = 40.0 * np.exp(-((xx - nx) ** 2 + (yy - ny) ** 2) / (2 * 45.0 ** 2))
    cielo = np.array([1800.0, 3400.0, 2200.0], np.float32)
    objeto = np.stack([cielo[0] + 0.3 * halo + nebulosa, cielo[1] + 0.9 * halo + 0.2 * nebulosa, cielo[2] + 1.0 * halo + 0.15 * nebulosa])
    objeto = (objeto + rng.normal(0, 4.0, objeto.shape)).astype(np.float32)
    U = np.zeros((3, h, w), np.float32)
    U += np.clip(1.5 * np.exp(-r ** 2 / (2 * 3.0 ** 2)), 0, 1)                          # núcleo a tope: saturada
    U += 0.5 * np.exp(-((xx - 200) ** 2 + (yy - 700) ** 2) / (2 * 2.0 ** 2))            # una brillante sin saturar
    U += 0.2 * np.exp(-((xx - 800) ** 2 + (yy - 200) ** 2) / (2 * 2.0 ** 2))            # una normal
    U = np.clip(U, 0, 1)
    sat = procesado.estrellas_saturadas(U)
    comprobar(len(sat) == 1 and abs(sat[0][0] - ex) < 1 and abs(sat[0][1] - ey) < 1, f"una estrella saturada, en su sitio ({[(round(a), round(b), n) for a, b, n in sat]})")
    con_halo = procesado.estrellas_con_halo(U)
    comprobar([(round(a), round(b), r) for a, b, r in con_halo] == [(430, 470, procesado.HALO_RADIO_PX), (200, 700, procesado.HALO_RADIO_BRILLANTE_PX)],
              f"halo de la saturada (320 px) y de la brillante (160 px), la normal no ({[(round(a), round(b), r) for a, b, r in con_halo]})")
    copia = objeto.copy()
    limpio, n = procesado.quitar_halos_saturadas(objeto, U)
    comprobar(n == 2 and limpio is not objeto and np.array_equal(objeto, copia), "se restan dos halos y la capa de entrada no cambia")
    lejos_neb = np.hypot(xx - nx, yy - ny) > 150

    def queda(img, a, b, canal):
        z = (r >= a) & (r < b) & lejos_neb
        return float(np.median(img[canal][z])) - float(cielo[canal])
    antes = [queda(objeto, a, b, 2) for a, b in ((20, 40), (60, 90), (120, 160))]
    despues = [queda(limpio, a, b, 2) for a, b in ((20, 40), (60, 90), (120, 160))]
    comprobar(all(abs(d) < 0.15 * a + 0.4 for a, d in zip(antes, despues)),
              f"el halo azul desaparece: de {[round(v, 1) for v in antes]} a {[round(v, 1) for v in despues]} ADU a 30, 75 y 140 px")
    zona_neb = np.hypot(xx - nx, yy - ny) < 25
    pico0, pico1 = float(np.median(objeto[0][zona_neb])) - cielo[0], float(np.median(limpio[0][zona_neb])) - cielo[0]
    comprobar(pico1 > 0.9 * pico0, f"y la nebulosa de al lado se queda ({pico0:.1f} → {pico1:.1f} ADU de rojo)")
    lejos_brillante = np.hypot(xx - 200, yy - 700) > procesado.HALO_RADIO_BRILLANTE_PX + 2
    comprobar(float(np.abs(limpio - objeto)[:, (r > procesado.HALO_RADIO_PX + 2) & lejos_brillante].max()) == 0.0,
              "más allá del radio de cada halo no cambia nada")
    sin_brillantes = np.clip(U, 0, 0.25)
    igual, n0 = procesado.quitar_halos_saturadas(objeto, sin_brillantes)
    comprobar(n0 == 0 and igual is objeto, "sin estrellas saturadas ni brillantes la capa se devuelve tal cual")

    # M 42 del 11-dic: la nebulosa rodea casi entera a la estrella saturada (el Trapecio)
    # y solo queda oscuro un lado (la boca del pez). La mediana de cada anillo era
    # nebulosa y, restada en todo el círculo, dejaba el lado oscuro miles de ADU por
    # debajo del cielo: manchas negras, blancas y naranjas en el núcleo.
    ang = np.arctan2(yy - ey, xx - ex)
    lado = np.clip(np.cos(ang - 2.5) + 0.6, 0, 1)                  # 0 en algo menos de un tercio del círculo
    m42 = (20000.0 * np.exp(-r / 60.0) + 3000.0 * np.exp(-r / 200.0)) * lado
    color = np.array([1.0, 0.8, 0.9], np.float32)
    objeto = (cielo[:, None, None] + color[:, None, None] * (m42 + halo)[None] + rng.normal(0, 4.0, (3, h, w))).astype(np.float32)
    trapecio = np.clip(np.clip(1.5 * np.exp(-r ** 2 / (2 * 4.0 ** 2)), 0, 1)[None].repeat(3, axis=0), 0, 1)
    limpio, n = procesado.quitar_halos_saturadas(objeto, trapecio)
    bajo = float((limpio - cielo[:, None, None]).min())
    comprobar(n == 1 and bajo > -6 * 4.0, f"con la estrella dentro de M 42 ningún píxel se queda por debajo del cielo (mínimo {bajo:.0f} ADU)")
    brillante = (lado > 0.99) & (r > 100) & (r < 200)
    queda = float(np.median((limpio[0] - cielo[0])[brillante]) / np.median((objeto[0] - cielo[0])[brillante]))
    comprobar(queda > 0.95, f"y la nebulosa se queda ({100 * queda:.0f} % entre 100 y 200 px)")
    oscuro = (lado == 0) & (r > 40) & (r < 200)
    resto = float(np.median((limpio[2] - cielo[2])[oscuro]))
    comprobar(abs(resto) < 0.6, f"en el lado oscuro se va el halo azul y nada más ({resto:.1f} ADU)")


def prueba_gradiente():
    print("19. Quitar el gradiente sin llevarse una nebulosa grande y débil")
    import cv2
    lado = 1280
    rng = np.random.default_rng(13)
    yy, xx = np.mgrid[0:lado, 0:lado].astype(np.float32)
    u, v = xx / lado - 0.5, yy / lado - 0.5
    gradiente = 30.0 * u + 18.0 * v + 14.0 * u * u                         # contaminación lumínica: suave, de lado a lado
    borde = 15.0 * np.exp(-yy / 30.0)                                      # resplandor pegado al borde de arriba
    nx, ny, ns = 700.0, 600.0, 150.0                                       # nebulosa: 20 ADU, 350 px de anchura
    r = np.hypot(xx - nx, yy - ny)
    nebulosa = 20.0 * np.exp(-r ** 2 / (2 * ns ** 2))
    px, py = 250.0, 1000.0                                                 # sombra de polvo: -6 ADU, 90 px
    sombra = -6.0 * np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / (2 * 38.0 ** 2))
    cielo = np.array([1800.0, 3400.0, 2200.0], np.float32)
    color = np.array([1.0, 0.3, 0.25], np.float32)
    limpia = cielo + nebulosa[..., None] * color
    foto = (limpia + (gradiente + borde + sombra)[..., None] + rng.normal(0, 8.0, (lado, lado, 3))).astype(np.float32)

    def suave(img, s=12):
        return cv2.GaussianBlur(img[..., 0], (0, 0), s)
    lejos = (r > 480) & (yy > 200) & (np.hypot(xx - px, yy - py) > 200)
    protegido = float(procesado.quitar_gradiente(foto, rejilla=8, devolver_objeto=True)[1].mean())
    # Con una rejilla que no casa con las de buscar el objeto (6, 12) la zona es la misma salvo
    # el redondeo a sus celdas; con 6 celdas, buscándola con ellas, era casi toda la foto
    otras = {rejilla: float(procesado.quitar_gradiente(foto, rejilla=rejilla, devolver_objeto=True)[1].mean()) for rejilla in (6, 12)}
    comprobar(all(0.75 * protegido <= z <= 1.3 * protegido for z in otras.values()),
              f"rejilla 6 y 12: la zona protegida es la de 8 celdas salvo el redondeo ({', '.join(f'{100 * z:.0f} %' for z in otras.values())} frente al {100 * protegido:.0f} %)")
    for rejilla in (16, 32):
        sin, objeto = procesado.quitar_gradiente(foto, rejilla=rejilla, devolver_objeto=True)
        # La zona que se protege como objeto no puede encogerse al afinar la rejilla: lo que
        # deja fuera se resta (con celdas finas se quedaba en el 34 % y el 27 % de la foto)
        comprobar(float(objeto.mean()) >= 0.9 * protegido,
                  f"rejilla {rejilla}: se protege la misma zona que con 8 celdas (el {100 * objeto.mean():.0f} % de la foto frente al {100 * protegido:.0f} %)")
        R = suave(sin)
        fondo = float(np.median(R[lejos]))
        centro = float(R[int(ny), int(nx)]) - fondo
        ala = float(np.median(R[(r > 140) & (r < 160)])) - fondo           # a una sigma del centro: 12,1 ADU
        comprobar(centro > 0.85 * 20.0 and ala > 0.8 * 12.1,
                  f"rejilla {rejilla}: la nebulosa se conserva (centro {centro:.1f} de 20 ADU, a 150 px {ala:.1f} de 12,1)")
        desigual = float(np.percentile(R[lejos], 98) - np.percentile(R[lejos], 2))
        comprobar(desigual < 4.0, f"rejilla {rejilla}: el gradiente se quita (el cielo de lejos varía {desigual:.1f} ADU; entraba con 40)")
        celda = lado // rejilla
        lejos_arriba = objeto[0, :(300 // celda)]              # el borde de arriba, lejos de la nebulosa
        cy, cx = int(ny) // celda, int(nx) // celda            # la celda del centro puede no tener mediana (núcleo brillante)
        comprobar(objeto is not None and objeto[cy - 1:cy + 2, cx - 1:cx + 2].sum() >= 6 and not objeto[-2:, -2:].any() and not lejos_arriba.any(),
                  f"rejilla {rejilla}: el centro de la nebulosa cuenta como objeto y ni la esquina ni el resplandor del borde ({int(objeto.sum())} celdas)")
    sin = procesado.quitar_gradiente(foto, rejilla=32)
    R = suave(sin)
    fondo = float(np.median(R[lejos]))
    arriba = float(np.median(R[4:20, 100:400])) - fondo                    # lejos de la nebulosa; entraba con ~10 ADU
    comprobar(abs(arriba) < 5.0, f"rejilla 32: el resplandor del borde de arriba se quita en su mayor parte (queda {arriba:+.1f} ADU de 10; cae en 30 px y las celdas son de 40)")
    hueco = float(R[int(py), int(px)]) - fondo
    comprobar(hueco > -3.0, f"rejilla 32: la sombra de polvo se rellena (de -6 a {hueco:+.1f} ADU)")
    plana = (cielo + gradiente[..., None] + rng.normal(0, 8.0, (lado, lado, 3))).astype(np.float32)
    __, objeto = procesado.quitar_gradiente(plana, rejilla=16, devolver_objeto=True)
    comprobar(int(objeto.sum()) <= 0.06 * objeto.size, f"sin objeto, casi ninguna celda cuenta como objeto ({int(objeto.sum())} de {objeto.size})")


def prueba_color_bruma():
    print("20. Una bruma débil se funde con el cielo, sin corte de brillo ni de color")
    import cv2
    lado = 1200
    rng = np.random.default_rng(21)
    yy, xx = np.mgrid[0:lado, 0:lado].astype(np.float32)
    r = np.hypot(xx - 600, yy - 600)
    bruma = 15.0 * np.exp(-r ** 2 / (2 * 220.0 ** 2))                      # roja, 15 ADU, se apaga en ~500 px
    moteado = np.stack([cv2.GaussianBlur(rng.normal(0, 1.0, (lado, lado)).astype(np.float32), (0, 0), 14) for __ in range(3)], axis=-1)
    moteado *= 2.5 / float(moteado.std())                                  # manchas de color de ~50 px, 2,5 ADU
    foto = (1800.0 + bruma[..., None] * np.array([1.0, 0.25, 0.3], np.float32) + moteado
            + rng.normal(0, 1.5, (lado, lado, 3))).astype(np.float32)
    sal = procesado.suavizar_fondo_sin_estrellas(foto, 0.6, escala_imagen=1.0, sigma_px=procesado.SIGMA_SUAVIZADO_SIN_ESTRELLAS)

    def rojo(img):                                                         # exceso de rojo sobre verde y azul, a 40 px
        return cv2.GaussianBlur(img[..., 0] - 0.5 * (img[..., 1] + img[..., 2]), (0, 0), 40)
    antes, despues = rojo(foto), rojo(sal)
    lejos = r > 560
    quedan = []
    for radio in (220, 330, 440):                                          # a 1, 1,5 y 2 sigmas: 6,6, 3,5 y 1,5 ADU de exceso
        anillo = np.abs(r - radio) < 10
        quedan.append((float(np.median(despues[anillo]) - np.median(despues[lejos])))
                      / (float(np.median(antes[anillo]) - np.median(antes[lejos]))))
    comprobar(min(quedan) > 0.7, f"la bruma conserva su color hasta apagarse: queda el {', '.join(f'{100 * q:.0f} %' for q in quedan)} a 220, 330 y 440 px")
    perfil = [float(np.median(despues[np.abs(r - radio) < 10])) for radio in range(100, 560, 40)]
    saltos = np.diff(perfil)
    comprobar(float(saltos.max()) < 0.3 and float(-saltos.min()) < 2.0 * float(-np.diff([15.0 * 0.725 * np.exp(-q ** 2 / (2 * 220.0 ** 2)) for q in range(100, 560, 40)]).min()),
              f"y cae poco a poco, sin escalón (el mayor paso entre anillos, {-saltos.min():.2f} ADU)")

    def manchas(img):                                                      # moteado de color: el rojo respecto a la luminancia, sin la gran escala
        c = img[..., 0] - img.mean(axis=2)
        return float((cv2.GaussianBlur(c, (0, 0), 8) - cv2.GaussianBlur(c, (0, 0), 60))[lejos].std())
    comprobar(manchas(sal) < 0.5 * manchas(foto), f"el moteado de color del cielo se va: de {manchas(foto):.2f} a {manchas(sal):.2f} ADU")

    # El estirado: una bruma de pocos ADU, mucho menor que el cielo (1 800), tiene que salir
    # con el mismo perfil con que entra, en brillo y en color; antes entraba de golpe en el
    # fondo de gran escala (cuantizado a ~14 ADU) y el color cambiaba de ganancia en un umbral
    lado = 1280
    yy, xx = np.mgrid[0:lado, 0:lado].astype(np.float32)
    r = np.hypot(xx - 640, yy - 640)
    bruma = 12.0 * np.exp(-r ** 2 / (2 * 230.0 ** 2))
    lineal = (1800.0 + bruma[..., None] * np.array([0.9, 0.6, 1.5], np.float32) + rng.normal(0, 2.0, (lado, lado, 3))).astype(np.float32)
    aj = dict(procesado.ESTILOS["agresivo"], estirado="multiescala", curva="asinh", fondo_objetivo=0.12, compresion=0.4)
    estirada = procesado.estirar_multiescala(lineal, aj, escala_imagen=1.0, sigma=8.0 / 65535.0) * 255.0
    lejos = r > 600
    radios = list(range(60, 520, 40))

    def perfil(img, canal):
        v = img.mean(axis=2) if canal is None else img[..., 2] - img[..., 1]
        return np.array([float(np.median(v[np.abs(r - q) < 8]) - np.median(v[lejos])) for q in radios])
    for canal, etq in ((None, "el brillo"), ("azul", "el color (azul - verde)")):
        entra, sale = perfil(lineal, canal), perfil(estirada, canal)
        ganancia = sale[entra > 0.8] / entra[entra > 0.8]
        comprobar(float(ganancia.max() / ganancia.min()) < 1.35 and float(ganancia.min()) > 0,
                  f"estirado: {etq} de la bruma sale con el perfil con que entra (ganancia entre {ganancia.min():.2f} y {ganancia.max():.2f} niveles/ADU)")


def prueba_punto_neutro():
    print("21. El gris del cielo se fija en sus zonas más oscuras, no en la mediana")
    lado = 960
    rng = np.random.default_rng(22)
    xx = np.mgrid[0:lado, 0:lado][1].astype(np.float32)
    cielo = np.array([1800.0, 3400.0, 2200.0], np.float32)                 # el cielo verdoso del sensor, sin equilibrar
    balance = {"r": 1.45, "b": 1.66, "n": 100}
    ruido = rng.normal(0, 4.0, (lado, lado, 3)).astype(np.float32)

    def medianas(img, columnas):
        return np.median(img[:, columnas].reshape(-1, 3), axis=0)
    # Un campo sin nebulosidad: las dos referencias coinciden y todo el cielo queda gris
    plano = procesado.calibrar_color(cielo + ruido, balance)
    m = medianas(plano, slice(None))
    comprobar(float(m.max() - m.min()) < 0.5, f"un cielo sin nebulosidad queda gris (R, G y B a {m.max() - m.min():.2f} ADU)")
    # Una nebulosidad roja débil (25 ADU) sobre el 70 % del campo: la mediana de la foto cae
    # dentro de ella; restándola, su color se iba con el cielo y lo oscuro quedaba cian
    nebulosa = 25.0 * np.clip((xx - 0.3 * lado) / 80.0, 0, 1)
    foto = (cielo + nebulosa[..., None] * np.array([1.0, 0.2, 0.25], np.float32) + ruido).astype(np.float32)
    calibrada = procesado.calibrar_color(foto, balance)
    oscuro, tenida = medianas(calibrada, slice(0, int(0.25 * lado))), medianas(calibrada, slice(int(0.5 * lado), None))
    comprobar(float(oscuro.max() - oscuro.min()) < 0.7, f"con nebulosidad en el 70 % del campo, el cielo sin ella queda gris ({oscuro.max() - oscuro.min():.2f} ADU)")
    comprobar(float(tenida[0] - tenida[1]) > 20.0,
              f"y la nebulosidad conserva su rojo sobre ese gris: {tenida[0] - tenida[1]:.1f} ADU más de rojo que de verde (entran ~24)")
    # Sin balance de las estrellas lo iguala el estirado, multiplicando: el mismo punto neutro
    neutra = procesado.neutralizar_fondo(foto)
    oscuro, tenida = medianas(neutra, slice(0, int(0.25 * lado))), medianas(neutra, slice(int(0.5 * lado), None))
    comprobar(float(oscuro.max() - oscuro.min()) < 1.0 and float(tenida[0] - tenida[1]) > 20.0,
              f"sin balance, igual: lo oscuro a {oscuro.max() - oscuro.min():.2f} ADU y la nebulosidad con {tenida[0] - tenida[1]:.1f} ADU de rojo")
    # Ya estirada (el retoque final del color): el sesgo de un nivel se quita en lo oscuro, sin tocar el color de la nebulosidad
    estirada = (0.11 + nebulosa[..., None] / 25.0 * np.array([0.05, 0.02, 0.025], np.float32) + ruido / 4.0 * 0.004
                + np.array([0.004, 0.0, -0.003], np.float32)).astype(np.float32)
    final = procesado.neutralizar_fondo_final(estirada)
    oscuro, tenida = medianas(final, slice(0, int(0.25 * lado))) * 255, medianas(final, slice(int(0.5 * lado), None)) * 255
    comprobar(float(oscuro.max() - oscuro.min()) < 0.2 and abs(float(tenida[0] - tenida[1]) - 0.03 * 255) < 0.5,
              f"estirada: lo oscuro a {oscuro.max() - oscuro.min():.2f} niveles y la nebulosidad con {tenida[0] - tenida[1]:.1f} de rojo (entran 7,7)")
    # Los bordes negros de un apilado girado no son el cielo más oscuro
    ganancias = np.array([1.45, 1.0, 1.66], np.float32)
    con_borde = foto.copy()
    con_borde[:120] = 0.0
    con_borde[:, :60] = 0.0
    a, b = procesado.cielo_oscuro(foto, ganancias), procesado.cielo_oscuro(con_borde, ganancias)
    comprobar(b is not None and float(np.abs(a - b).max()) < 1.0 and float(np.abs(a - cielo).max()) < 2.0,
              f"los bordes negros no cuentan: el cielo oscuro sale en {', '.join(f'{v:.0f}' for v in b)} ADU (es 1800, 3400, 2200)")
    comprobar(procesado.cielo_oscuro(np.zeros((20, 20, 3), np.float32)) is None, "una imagen diminuta no da zonas (se usa la mediana)")


def prueba_pie_suave():
    print("23. Lo que está bajo las sombras no queda en negro puro (nebulosas oscuras)")
    m, sigma = 0.0011, 0.000015
    v = np.array([m - 8 * sigma, m - 4 * sigma, m - 2 * sigma, m - sigma, m, m + sigma, m + 20 * sigma, 0.2], dtype=np.float32)
    for tipo in ("gamma", "asinh", "mtf"):
        procesado.PIE_FRACCION = 0.0
        sin_pie = procesado.CurvaFondo(m, sigma, 0.12, 0.8, tipo, blanco=0.05)
        procesado.PIE_FRACCION = 1.0
        con_pie = procesado.CurvaFondo(m, sigma, 0.12, 0.8, tipo, blanco=0.05)
        a, b = sin_pie(v), con_pie(v)
        comprobar(abs(float(b[4]) - 0.12) < 1e-3 and np.allclose(a[4:], b[4:], atol=1e-5),
                  f"{tipo}: el cielo sigue en su sitio y lo de encima no cambia")
        comprobar(float(a[1]) <= 1e-6 and float(b[0]) > 0 and bool(np.all(np.diff(b) > 0)),
                  f"{tipo}: bajo las sombras ya no es negro puro y lo más oscuro sigue más oscuro")
        d = con_pie.derivada(v)
        comprobar(bool(np.all(d > 0)) and abs(float(d[4]) / float(sin_pie.derivada(v)[4]) - 1) < 1e-3,
                  f"{tipo}: la pendiente es positiva y en el cielo la de siempre")
    procesado.PIE_FRACCION = 1.0


def prueba_campo_lleno():
    print("24. Campo lleno de nebulosa: el cielo del realce son las nubes oscuras")
    rng = np.random.default_rng(7)
    h = w = 600
    yy, xx = np.mgrid[0:h, 0:w]
    ruido = 10.0      # el de un píxel antes de limpiar; lo que llega al peso ya está limpio (1)
    normal = rng.normal(0, 1.0, (h, w)) + 30.0 * np.exp(-((xx - 300) ** 2 + (yy - 300) ** 2) / (2 * 60.0 ** 2))
    normal = normal.astype(np.float32)
    a, b = procesado.peso_objeto(normal, 1.0), procesado.peso_objeto(normal, 1.0, ruido=ruido)
    comprobar(np.allclose(a, b, atol=1e-6), "un cielo normal con un objeto no cambia")
    # Nebulosa difusa (+5, medio ruido) en todo el campo menos en franjas oscuras (un 30 %)
    oscuro = (np.sin(xx / 45.0) + 0.6 * np.sin(yy / 70.0)) > 0.9
    lleno = (np.where(oscuro, 0.0, 5.0) + rng.normal(0, 1.0, (h, w))).astype(np.float32)
    lleno = cv2.GaussianBlur(lleno, (0, 0), 3)
    t = procesado.campo_lleno(cv2.GaussianBlur(lleno, (0, 0), 20)[::3, ::3], float(np.median(lleno)), ruido)[0]
    sin = procesado.peso_objeto(lleno, 1.0)
    con = procesado.peso_objeto(lleno, 1.0, ruido=ruido)
    c = slice(60, -60)
    dif, osc = ~oscuro[c, c], oscuro[c, c]
    comprobar(t > 0.99, f"se reconoce el campo lleno ({t:.2f})")
    comprobar(float(con[c, c][dif].mean()) > 0.2 and float(sin[c, c][dif].mean()) < 0.1,
              f"la nebulosa difusa pasa a ser objeto ({float(sin[c, c][dif].mean()):.2f} -> {float(con[c, c][dif].mean()):.2f})")
    comprobar(float(np.median(con[c, c][osc])) < 0.05, "las nubes oscuras siguen siendo cielo")
    # El pivote del realce y de la temperatura: con el peso, las nubes oscuras
    f = np.dstack([np.where(oscuro, 0.08, 0.12)] * 3).astype(np.float32) + rng.normal(0, 0.003, (h, w, 3)).astype(np.float32)
    viejo, nuevo = procesado.fondo_cielo(f), procesado.fondo_cielo(f, con)
    comprobar(abs(float(viejo[0]) - 0.12) < 0.01 and abs(float(nuevo[0]) - 0.08) < 0.01,
              f"el cielo pasa de la mediana ({float(viejo[0]):.3f}) a lo oscuro ({float(nuevo[0]):.3f})")


def prueba_modelo_polinomio():
    print("25. Modelo del gradiente «polinomio» (superficie suave de grado 4)")
    import editor_fotos
    rng = np.random.default_rng(3)
    h = w = 640
    yy, xx = np.mgrid[0:h, 0:w]
    u, v = xx / w * 2 - 1, yy / h * 2 - 1
    cuenco = 2000.0 + 60.0 * (u ** 2 + v ** 2) + 25.0 * u ** 3 * v - 30.0 * v ** 4
    color = np.array([1.0, 1.6, 1.1], dtype=np.float32)                 # la contaminación, verdosa como en crudo
    # Nebulosa difusa de tamaño medio (un sexto del campo): la rejilla se come parte; el polinomio, menos.
    # Una que llene medio campo no la deja entera ningún polinomio de grado 4.
    nebulosa = 12.0 * np.exp(-(((xx - 380) / 100.0) ** 2 + ((yy - 300) / 80.0) ** 2))
    img = (cuenco[..., None] * color + nebulosa[..., None] * np.array([1.0, 0.4, 0.4])
           + rng.normal(0, 3.0, (h, w, 3))).astype(np.float32)
    poli = procesado.quitar_gradiente_polinomio(img)
    lejos = (np.hypot((xx - 380) / 100.0, (yy - 300) / 80.0) > 2.2)[40:-40, 40:-40]
    fondo = cv2.GaussianBlur(poli, (0, 0), 6)[40:-40, 40:-40][..., 1]
    comprobar(float(np.percentile(fondo[lejos], 99) - np.percentile(fondo[lejos], 1)) < 6.0,
              f"quita el cuenco (de {float(np.ptp(cuenco * 1.6)):.0f} ADU a {float(np.percentile(fondo[lejos], 99) - np.percentile(fondo[lejos], 1)):.1f})")
    def pico(sal):
        s = cv2.GaussianBlur(sal[..., 0], (0, 0), 8)
        return float(s[300, 380] - np.median(s[40:-40, 40:-40][lejos]))
    rej = procesado.quitar_gradiente(img, rejilla=16, escala_resto=procesado.GRADIENTE_ESCALA_RESTO)
    comprobar(pico(poli) > 6.0 and pico(poli) > pico(rej) + 1.5,
              f"conserva la nebulosa difusa ({pico(poli):.1f} ADU de 12; rejilla {pico(rej):.1f})")
    comprobar(procesado.modelo_gradiente({}) == "automatico" and procesado.modelo_gradiente({"modelo_gradiente": "POLINOMIO"}) == "polinomio"
              and procesado.modelo_gradiente({"modelo_gradiente": "Automático"}) == "automatico"
              and procesado.modelo_gradiente({"modelo_gradiente": "otro"}) == "automatico", "de serie, el automático")
    aj, aj0 = editor_fotos.ajustes_desde({"modelo_gradiente": "polinomio"}), editor_fotos.ajustes_desde({})
    j, j0 = editor_fotos._ajustes_para_json(aj), editor_fotos._ajustes_para_json(aj0)
    comprobar(j.get("modelo_gradiente") == "polinomio" and j0.get("modelo_gradiente") == "automatico",
              "el editor lo guarda siempre con la foto (el de serie se puede cambiar en el config.ini)")
    llamadas = []
    orig = procesado.quitar_gradiente_polinomio
    procesado.quitar_gradiente_polinomio = lambda rgb, devolver_objeto=False: (llamadas.append(1), orig(rgb, devolver_objeto))[1]
    try:
        cubo = np.ascontiguousarray(img[:256, :256])
        procesado.procesar(cubo, ajustes=dict(procesado.leer_config(), modelo_gradiente="polinomio"), escala=1.0, balance=None)
        procesado.procesar(cubo, ajustes=dict(procesado.leer_config(), modelo_gradiente="polinomio", ver_fondo_gradiente=True), escala=1.0, balance=None)
    finally:
        procesado.quitar_gradiente_polinomio = orig
    comprobar(len(llamadas) == 2, "el procesado lo usa al pedirlo, también para «ver el fondo»")


def prueba_sin_muestras():
    print("28. Modelo del gradiente «sin_muestras»")
    import editor_fotos
    rng = np.random.default_rng(11)
    h = w = 768
    yy, xx = np.mgrid[0:h, 0:w]
    u, v = xx / w * 2 - 1, yy / h * 2 - 1
    gradiente = 2000.0 + 50.0 * u + 35.0 * v + 40.0 * (u ** 2 + v ** 2) - 20.0 * u * v
    color = np.array([1.0, 1.6, 1.1], dtype=np.float32)
    # Nebulosa difusa grande (un tercio del campo) y débil, y estrellas
    nebulosa = 10.0 * np.exp(-(((xx - 430) / 130.0) ** 2 + ((yy - 360) / 110.0) ** 2))
    img = gradiente[..., None] * color + nebulosa[..., None] * np.array([1.0, 0.4, 0.5]) + rng.normal(0, 3.0, (h, w, 3))
    for __ in range(300):
        y, x = rng.integers(0, h), rng.integers(0, w)
        img[max(0, y - 1):y + 2, max(0, x - 1):x + 2] += rng.uniform(50, 2000)
    img = img.astype(np.float32)
    sm, zona = procesado.quitar_gradiente_sin_muestras(img, devolver_objeto=True)
    rej = procesado.quitar_gradiente(img, rejilla=16, escala_resto=procesado.GRADIENTE_ESCALA_RESTO)
    r = np.hypot((xx - 430) / 130.0, (yy - 360) / 110.0)
    lejos = (r > 2.3)[40:-40, 40:-40]
    def suave(sal):
        return cv2.medianBlur(np.ascontiguousarray(sal[..., 1]), 5)
    fondo = cv2.GaussianBlur(suave(sm), (0, 0), 8)[40:-40, 40:-40]
    desigual = float(np.percentile(fondo[lejos], 99) - np.percentile(fondo[lejos], 1))
    comprobar(desigual < 6.0, f"quita el gradiente (de {float(np.ptp(gradiente * 1.6)):.0f} ADU a {desigual:.1f})")
    def pico(sal):
        s = cv2.GaussianBlur(cv2.medianBlur(np.ascontiguousarray(sal[..., 0]), 5), (0, 0), 8)
        return float(s[360, 430] - np.median(s[40:-40, 40:-40][lejos]))
    comprobar(pico(sm) > 7.0 and pico(sm) >= pico(rej) - 0.5,
              f"conserva la nebulosa difusa ({pico(sm):.1f} ADU de 10; rejilla {pico(rej):.1f})")
    anillo = ((r > 1.3) & (r < 2.0))
    s0 = cv2.GaussianBlur(cv2.medianBlur(np.ascontiguousarray(sm[..., 0]), 5), (0, 0), 8)
    hueco = float(np.median(s0[anillo]) - np.median(s0[40:-40, 40:-40][lejos]))
    comprobar(hueco > -2.0, f"sin hueco oscuro alrededor ({hueco:+.1f} ADU)")
    comprobar(zona is not None and bool(zona[360 // procesado.SM_REDUCCION, 430 // procesado.SM_REDUCCION]),
              "marca la nebulosa como objeto (para «ver el fondo que se resta»)")
    comprobar(procesado.modelo_gradiente({"modelo_gradiente": "sin_muestras"}) == "sin_muestras", "se puede pedir")
    j = editor_fotos._ajustes_para_json(editor_fotos.ajustes_desde({"modelo_gradiente": "sin_muestras"}))
    comprobar(j.get("modelo_gradiente") == "sin_muestras", "el editor lo guarda con la foto")
    procesado._estirar_objeto(img, dict(procesado.leer_config(), modelo_gradiente="sin_muestras"), 1.0, None, None, sin_estrellas=True)
    comprobar(procesado.modelo_gradiente_usado() == "sin_muestras", "el procesado lo usa al pedirlo")


def prueba_gradiente_automatico():
    print("26. Modelo del gradiente «automatico»")
    rng = np.random.default_rng(5)
    h = w = 768
    yy, xx = np.mgrid[0:h, 0:w]
    u, v = xx / w * 2 - 1, yy / h * 2 - 1
    cuenco = (1500.0 + 40.0 * (u ** 2 + v ** 2) + 15.0 * u)[..., None] * np.array([1.0, 1.4, 1.1], dtype=np.float32)
    ruido = rng.normal(0, 4.0, (h, w, 3))
    # Campo lleno: nubes de nebulosa por todo el campo (ruido rosa grande) con nubes oscuras
    nubes = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 45)
    nubes = 10.0 * (nubes - nubes.min()) / (nubes.max() - nubes.min())
    lleno = cuenco + nubes[..., None] * np.array([1.0, 0.45, 0.4]) + ruido
    # Objeto grande con cielo alrededor, y un cielo casi vacío con un objeto pequeño
    # (como la del Mago: destaca del cielo de alrededor; una muy débil que casi llena el campo es
    # ya un campo lleno y puede ir al polinomio)
    grande = cuenco + 30.0 * np.exp(-(((xx - 384) / 120.0) ** 2 + ((yy - 384) / 100.0) ** 2))[..., None] * np.array([1.0, 0.5, 0.5]) + ruido
    pequeno = cuenco + 30.0 * np.exp(-(((xx - 384) / 25.0) ** 2 + ((yy - 384) / 25.0) ** 2))[..., None] + ruido
    aj = dict(procesado.leer_config(), modelo_gradiente="automatico", ruido=0.0)
    def usado(img, sin_estrellas):
        procesado._estirar_objeto(img.astype(np.float32), dict(aj), 1.0, None, None, sin_estrellas=sin_estrellas)
        return procesado.modelo_gradiente_usado()
    comprobar(usado(lleno, True) == "polinomio", "campo lleno de nebulosa sin estrellas: polinomio")
    comprobar(usado(grande, True) == "rejilla", "objeto grande con cielo alrededor: rejilla")
    comprobar(usado(pequeno, True) == "rejilla", "cielo casi vacío con un objeto pequeño: rejilla")
    comprobar(usado(lleno, False) == "rejilla", "con las estrellas en la foto: rejilla, como antes")
    procesado._estirar_objeto(lleno.astype(np.float32), dict(aj, modelo_gradiente="rejilla"), 1.0, None, None, sin_estrellas=True)
    forzado_r = procesado.modelo_gradiente_usado()
    procesado._estirar_objeto(pequeno.astype(np.float32), dict(aj, modelo_gradiente="polinomio"), 1.0, None, None, sin_estrellas=True)
    comprobar(forzado_r == "rejilla" and procesado.modelo_gradiente_usado() == "polinomio", "se puede forzar uno u otro")
    procesado._estirar_objeto(lleno.astype(np.float32), dict(aj, gradiente=False), 1.0, None, None, sin_estrellas=True)
    comprobar(procesado.modelo_gradiente_usado() is None, "sin quitar el gradiente no dice ninguno")


def prueba_freno_saturacion():
    print("27. Freno de la saturación")
    S = np.array([[0.20, 0.45, 0.60, 0.70, 0.90]], dtype=np.float32)
    img = np.dstack([np.full_like(S, 0.8), 0.8 * (1 - S), 0.8 * (1 - S)])       # rojos de V = 0,8 y esas saturaciones
    def sat(x):
        return cv2.cvtColor(np.clip(x, 0, 1).astype(np.float32), cv2.COLOR_RGB2HSV)[..., 1][0]
    con = sat(procesado.saturar(img, 2.0))
    sin = sat(procesado.saturar(img, 2.0, freno=False))
    comprobar(abs(con[0] - 0.40) < 0.01, f"lo poco saturado sube igual (0,20 → {con[0]:.2f})")
    comprobar(float(con[1:4].max()) < procesado.SATURACION_TOPE + 1e-3 and float(sin[2:].min()) > 0.999,
              f"lo que se sube mucho no llega a 1 ({np.round(con, 2).tolist()}; sin freno {np.round(sin, 2).tolist()})")
    comprobar(bool(np.all(np.diff(con) >= -1e-4)), "y sigue en orden: lo más saturado, más")
    poco = sat(procesado.saturar(img, 1.1))
    comprobar(bool(np.all(poco >= S[0] - 1e-3)), f"nunca baja de lo que traía la foto (×1,1: {np.round(poco, 2).tolist()})")
    menos = sat(procesado.saturar(img, 0.5))
    comprobar(np.allclose(menos, S[0] * 0.5, atol=0.01), "bajar la saturación no cambia")
    comprobar(procesado._bool(procesado.leer_config().get("freno_saturacion"), True)
              and editor_fotos_ajustes({})["freno_saturacion"] is True
              and editor_fotos_ajustes({"freno_saturacion": "false"})["freno_saturacion"] is False,
              "de serie sí, y el editor lo puede quitar")


def editor_fotos_ajustes(datos):
    import editor_fotos
    return editor_fotos.ajustes_desde(datos)


def prueba_rejilla_avanzada():
    print("22. La rejilla del gradiente como ajuste avanzado del editor")
    import cv2
    import editor_fotos
    rg = procesado.rejilla_gradiente
    comprobar(rg({}, False) == procesado.REJILLA_CON_ESTRELLAS == 12 and rg({}, True) == procesado.REJILLA_SIN_ESTRELLAS == 16
              and rg({"rejilla_gradiente": 0}, True) == 16 and rg(None, False) == 12,
              "automática: 12 celdas con las estrellas en la foto y 16 con las estrellas aparte")
    comprobar(rg({"rejilla_gradiente": 8}, True) == 8 and rg({"rejilla_gradiente": "24"}, False) == 24,
              "la que se pide manda, con y sin las estrellas aparte")
    comprobar(rg({"rejilla_gradiente": 500}, False) == 64 and rg({"rejilla_gradiente": 2}, True) == 16 and rg({"rejilla_gradiente": "x"}, False) == 12,
              "fuera de rango: tope de 64, y por debajo de 4 o con basura, la automática")
    aj = editor_fotos.ajustes_desde({"rejilla_gradiente": "8", "ver_fondo_gradiente": "true"})
    aj0 = editor_fotos.ajustes_desde({})
    comprobar(aj["rejilla_gradiente"] == 8 and aj["ver_fondo_gradiente"] is True and aj0["rejilla_gradiente"] == 0 and aj0["ver_fondo_gradiente"] is False,
              "el editor entiende los dos ajustes y de serie son automática y apagado")
    j, j0 = editor_fotos._ajustes_para_json(aj), editor_fotos._ajustes_para_json(aj0)
    comprobar(j.get("rejilla_gradiente") == 8 and "rejilla_gradiente" not in j0 and "ver_fondo_gradiente" not in j,
              "con la foto se guarda la rejilla elegida (la automática no) y nunca «ver el fondo»")

    # La rejilla que llega a quitar_gradiente, espiando la llamada
    original, objeto, U, __ = cielo_sintetico(320, 320)
    vistas, restos = [], []
    de_verdad = procesado.quitar_gradiente

    def espia(rgb, rejilla=12, devolver_objeto=False, escala_resto=0.0):
        vistas.append(rejilla)
        restos.append(escala_resto)
        return de_verdad(rgb, rejilla=rejilla, devolver_objeto=devolver_objeto, escala_resto=escala_resto)
    procesado.quitar_gradiente = espia
    try:
        base_aj = dict(procesado.ESTILOS["seestar"], gradiente=True)
        normal = procesado.procesar(original, 20, base_aj, escala=0.5, solo_base=True)[0]
        procesado.procesar_capas(objeto, U, 20, base_aj, escala=0.5, solo_base=True)
        procesado.procesar(original, 20, dict(base_aj, rejilla_gradiente=8), escala=0.5, solo_base=True)
        fondo = procesado.procesar(original, 20, dict(base_aj, ver_fondo_gradiente=True), escala=0.5, solo_base=True)[0]
    finally:
        procesado.quitar_gradiente = de_verdad
    comprobar(vistas == [12, 16, 8, 12], f"al procesar se usa la automática o la pedida ({vistas})")
    e = procesado.GRADIENTE_ESCALA_RESTO
    comprobar(restos == [e, e, 0.0, e], f"la automática sigue solo lo grande (1/8 del lado); la pedida, a una celda ({restos})")
    comprobar(fondo.shape == normal.shape and float(np.abs(fondo - normal).mean()) > 0.01, "«ver el fondo» enseña otra imagen en la vista previa")

    # Al guardar, «ver el fondo» no cuenta: la foto sale igual con la casilla marcada
    carpetas = editor_fotos.CARPETA_FOTOS, editor_fotos.CARPETA_ORIGINALES
    with tempfile.TemporaryDirectory() as tmp:
        editor_fotos.CARPETA_FOTOS, editor_fotos.CARPETA_ORIGINALES = tmp, os.path.join(tmp, "originales")
        try:
            nombre = "Rejilla_20261202_210000.jpg"
            hdr = fits.Header()
            hdr["NSTACK"], hdr["EXPTOT"] = 20, 1200.0
            fits.writeto(os.path.join(tmp, "Rejilla_20261202_210000.fits"), original, hdr)
            cv2.imwrite(os.path.join(tmp, nombre), np.full((320, 320, 3), 90, np.uint8))
            ajustes = {"estilo": "seestar", "gradiente": True, "firma": False}
            sin, __ = editor_fotos.procesar_foto(nombre, ajustes, completa=True)
            con, meta = editor_fotos.procesar_foto(nombre, dict(ajustes, ver_fondo_gradiente=True, rejilla_gradiente=8), completa=True)
            otra, __ = editor_fotos.procesar_foto(nombre, dict(ajustes, rejilla_gradiente=8), completa=True)
            comprobar(np.array_equal(con, otra) and meta["ajustes"].get("rejilla_gradiente") == 8 and "ver_fondo_gradiente" not in meta["ajustes"],
                      "la foto guardada es la misma con «ver el fondo» marcado, y lleva anotada su rejilla")
            comprobar(not np.array_equal(sin, otra), "y cambiar la rejilla sí cambia la foto guardada")
            vista_sin = editor_fotos.procesar_foto(nombre, ajustes, solo_base=True)[0]
            vista_con = editor_fotos.procesar_foto(nombre, dict(ajustes, ver_fondo_gradiente=True), solo_base=True)[0]
            comprobar(not np.array_equal(vista_sin, vista_con), "en la vista previa del editor sí se ve el fondo restado")
        finally:
            editor_fotos.CARPETA_FOTOS, editor_fotos.CARPETA_ORIGINALES = carpetas
            editor_fotos._cache_cubo.update({"ruta": None, "cubo": None})


if __name__ == "__main__":
    prueba_pantalla()
    base, capa, aj = prueba_procesado()
    prueba_paridad(base, capa, aj)
    prueba_encogido()
    prueba_estirado_estrellas()
    prueba_contraste_sin_estrellas()
    prueba_halo_brillante()
    prueba_cima_blanca()
    prueba_sombra_objeto()
    prueba_huecos_cielo()
    prueba_halo_moffat()
    prueba_capas_guardadas()
    prueba_progreso()
    prueba_comprobar_instalacion()
    prueba_arranque_fallido()
    prueba_cola()
    prueba_color_selectivo(base, capa, aj)
    prueba_realce()
    prueba_halos_saturadas()
    prueba_gradiente()
    prueba_color_bruma()
    prueba_punto_neutro()
    prueba_rejilla_avanzada()
    prueba_pie_suave()
    prueba_campo_lleno()
    prueba_modelo_polinomio()
    prueba_gradiente_automatico()
    prueba_freno_saturacion()
    prueba_sin_muestras()
    print()
    if FALLOS:
        print(f"❌ {len(FALLOS)} fallo(s):")
        for f in FALLOS:
            print("   -", f)
        sys.exit(1)
    print("✅ Todo en orden")
