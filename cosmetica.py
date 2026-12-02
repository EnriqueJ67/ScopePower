"""
Corrección cosmética: píxeles calientes y fríos sueltos de una foto en crudo (mosaico
Bayer), antes de pasarla a color y alinearla.

El dark quita la mayoría de los píxeles calientes, pero no todos (Nebulosa del Mago,
26-nov, con la Saturn-C):
  - los que se saturan: en el dark valen 48 000 o el tope de 65 535 y, restado el
    dark, en cada foto les sobran 15 000;
  - los que se encienden y se apagan solos (señal telegráfica): uno valía 151 en el
    dark de 20 °C y 4 119 en el de 14 °C;
  - y, al revés, los que el dark resta de más cuando el sensor se enfría durante la
    sesión y se quedan a cero.
Con el dither cada pocas fotos, uno de estos píxeles cae varias fotos seguidas en el
mismo sitio del cielo, el rechazo del apilado no lo quita y el revelado lo convierte
en una bola de color.

Cada píxel se compara con los de su mismo color a 2 px (el subplano del mosaico) y
con sus cuatro vecinos a 1 px, que son de otros colores. Un píxel caliente es un pico
de un solo píxel: muy por encima de los de su color y con los de al lado en el fondo.
Una estrella, por fina que sea, sube también los píxeles de al lado: con una anchura
(FWHM) de 2 px el vecino a 1 px conserva la mitad del pico. Lo que se corrige se
sustituye por la mediana de los de su color.

Al final del módulo, lo mismo para un apilado ya hecho (analizar_apilado y
aplicar_apilado): lo usa el editor de la galería con los apilados antiguos.
"""

import cv2
import numpy as np

SIGMAS = 10.0           # el pico tiene que salirse al menos esto del ruido de su color...
VECES_VECINOS = 8.0     # ...y ser este número de veces lo que suben los de su color y los de al lado
SIGMAS_FRIO = 10.0      # un píxel frío: tantos sigmas por debajo de los de su color, con los de al lado normales
MAX_FRACCION = 0.002    # si sale más del 0,2 % de la foto, algo no cuadra (foto rara): no se toca nada


def _subplanos(cfa):
    return [cfa[i::2, j::2] for i in (0, 1) for j in (0, 1)]


def corregir(cfa):
    """
    cfa: mosaico Bayer (H, W), cualquier tipo numérico. Devuelve (corregido float32,
    número de píxeles calientes, número de fríos). No cambia `cfa`.
    """
    a = np.asarray(cfa, dtype=np.float32)
    h, w = a.shape
    if h < 16 or w < 16 or h % 2 or w % 2:
        return a.copy(), 0, 0
    mediana = np.empty_like(a)      # mediana de los 9 de su color (3×3 en el subplano)
    fondo = np.empty_like(a)        # fondo local de su color (5×5 en el subplano: 10×10 px)
    ruido = np.empty_like(a)
    cielo = np.empty_like(a)        # fondo del cielo de toda la foto para su color
    for (i, j), sp in zip(((0, 0), (0, 1), (1, 0), (1, 1)), _subplanos(a)):
        sp = np.ascontiguousarray(sp)
        m3 = cv2.medianBlur(sp, 3)
        m5 = cv2.medianBlur(sp, 5)
        resto = (sp - m3)[::2, ::2]
        sigma = 1.4826 * float(np.median(np.abs(resto - np.median(resto)))) + 1e-3
        mediana[i::2, j::2] = m3
        fondo[i::2, j::2] = m5
        ruido[i::2, j::2] = sigma
        cielo[i::2, j::2] = float(np.median(sp[::4, ::4]))
    exceso = a - fondo
    # Lo que suben los cuatro vecinos a 1 px (otros colores), cada uno sobre su propio fondo
    vecinos = cv2.blur(exceso, (3, 3), borderType=cv2.BORDER_REFLECT) * 9.0
    cruz = (vecinos - exceso - (np.roll(exceso, (1, 1), (0, 1)) + np.roll(exceso, (1, -1), (0, 1))
                                + np.roll(exceso, (-1, 1), (0, 1)) + np.roll(exceso, (-1, -1), (0, 1)))) / 4.0
    propio = mediana - fondo
    sube = np.maximum(np.maximum(propio, cruz), ruido)
    caliente = (a - mediana > SIGMAS * ruido) & (exceso > VECES_VECINOS * sube)
    # Un píxel frío queda muy por debajo del cielo de toda la foto, cosa que nada real hace (entre estrellas
    # muy juntas el centro puede quedar por debajo de sus vecinos de color, y hasta del fondo de 10×10 px)
    frio = ((mediana - a > SIGMAS_FRIO * ruido) & (cielo - a > SIGMAS_FRIO * ruido)
            & (np.abs(cruz) < 3.0 * ruido) & (np.abs(propio) < 3.0 * ruido))
    for m in (caliente, frio):          # bordes: el reflejo de los filtros no es de fiar
        m[:2, :] = m[-2:, :] = False
        m[:, :2] = m[:, -2:] = False
    malos = caliente | frio
    n = int(malos.sum())
    salida = a.copy()
    if n == 0 or n > MAX_FRACCION * a.size:
        return salida, 0, 0
    salida[malos] = mediana[malos]
    return salida, int(caliente.sum()), int(frio.sum())


# ─────────────────────────────────────────────────────────────────────────────
#  Apilados ya hechos (el editor de la galería)
# ─────────────────────────────────────────────────────────────────────────────
#
# La corrección de arriba actúa foto a foto, al apilar. Un apilado anterior a ella
# (o uno al que se le coló un rayo cósmico) lleva los defectos dentro del FITS:
#
#   - Picos de un solo canal. Un píxel caliente está en un solo color del mosaico y,
#     pasado a color y promediado, queda como un punto que sube en R, en G o en B y en
#     los otros dos nada. En el FITS es débil (Nebulosa del Mago del 26-nov: 300 a
#     900 ADU sobre un cielo de 1 800; M 33 del 13-nov: 64 ADU), pero el estirado
#     calcula la ganancia con la luminosidad y la aplica a los tres canales: un punto
#     que solo tiene rojo tiene poca luminosidad, se lleva mucha ganancia y su único
#     canal llega al tope. Después «un solo color por estrella» lo toma por una
#     estrella y pinta toda la mancha de ese color: una bola roja, verde o azul.
#     Un programa que estira canal a canal lo deja como una mota que no se ve.
#   - El borde. Hasta la versión 1.7.3 la primera y la última fila y columna del
#     apilado incremental solo tenían la foto de referencia: una tira de un píxel con
#     el ruido de una sola foto, que el revelado convierte en una raya de colores.
#
# Nada del cielo sube en un solo canal: una estrella, por roja o azul que sea, sube
# en los tres, y una nebulosa de emisión que solo dé rojo es más ancha que una
# estrella. Así que un pico compacto con los otros dos canales en el fondo se tapa
# con lo que marcan los otros dos canales, que casi siempre es el cielo. La anchura
# no sirve para distinguirlos: con el dither cada tres fotos el píxel caliente cae
# tres veces casi en el mismo sitio y sale tan ancho como una estrella.
#
# Con el dither el mismo píxel deja además copias a unos píxeles (la montura se
# movió y volvió a caer tres fotos seguidas): una copia que cae sobre una estrella
# débil ya no es «de un solo canal» pura, y se reconoce por estar junto a un pico
# claro del mismo canal.

SIGMAS_PICO = 12.0          # un pico claro: tantos sigmas del canal sobre su fondo local...
COMPANIA_MAXIMA = 0.15      # ...y los otros canales suben menos que esta fracción (cada uno en sus sigmas)
SIGMAS_COPIA = 8.0          # una copia por dither junto a un pico claro: basta con esto...
COMPANIA_COPIA = 0.30       # ...y con esta compañía
RADIO_COPIAS = 40           # px: hasta dónde se busca la copia
ANCHURA_MAXIMA = 1.4        # veces la anchura de las estrellas: más ancho es nebulosa, no se toca
MARGEN_ZONA = 10            # px: los picos se buscan a esta distancia del borde de la zona cubierta, o más
RADIO_TAPADO = 4            # px: radio del disco que se sustituye en un pico débil...
RADIO_TAPADO_MAX = 7        # ...y en uno fuerte, que deja un halo (un píxel más cada SIGMAS_POR_PIXEL sigmas)
SIGMAS_POR_PIXEL = 25.0
CORRELACION_HALO = 0.6      # correlación del canal con los otros dos en el anillo para fiarse del color de ahí
MAX_PICOS = 400             # con más, la imagen no es lo que se espera: no se toca nada
VECES_BORDE = 2.0           # la fila o columna del borde tiene este número de veces el ruido de la siguiente


def _anchura(exceso, x, y, r=3):
    """Anchura (FWHM por momentos, px) del pico de `exceso` en (x, y), en una ventana de (2r+1)²."""
    s = np.clip(exceso[y - r:y + r + 1, x - r:x + r + 1], 0, None)
    total = float(s.sum())
    if total <= 0:
        return 0.0
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    mx, my = float((s * xx).sum()) / total, float((s * yy).sum()) / total
    return 2.355 * float(np.sqrt(max(float((s * ((xx - mx) ** 2 + (yy - my) ** 2)).sum()) / total / 2.0, 0.0)))


def _ruido_linea(v):
    """Ruido de una fila o columna: diferencias a dos píxeles, con la mediana (las estrellas no cuentan)."""
    d = v[2:] - v[:-2]
    return 1.4826 * float(np.median(np.abs(d - np.median(d)))) / 1.414


def _bordes_ruidosos(cubo):
    """(arriba, abajo, izquierda, derecha): True si esa fila o columna del borde solo tiene una foto."""
    h, w = cubo.shape[1:]
    if h < 64 or w < 64:
        return (False, False, False, False)
    lineas = ((cubo[:, 0, :], cubo[:, 1, :]), (cubo[:, -1, :], cubo[:, -2, :]),
              (cubo[:, :, 0], cubo[:, :, 1]), (cubo[:, :, -1], cubo[:, :, -2]))
    salida = []
    for borde, siguiente in lineas:
        peores = 0
        for c in range(3):
            r1, r2 = _ruido_linea(borde[c]), _ruido_linea(siguiente[c])
            if r2 > 0 and r1 > VECES_BORDE * r2:
                peores += 1
        salida.append(peores >= 2)
    return tuple(salida)


def analizar_apilado(cubo, zona=None):
    """
    Busca en un apilado lineal (3, H, W) los picos de un solo canal y los bordes de
    una sola foto. zona: (x0, y0, ancho, alto) cubierta por todas las fotos; fuera de
    ella (y a menos de MARGEN_ZONA px de su borde) no se buscan picos, porque con
    pocas fotos el ruido es otro y sale lleno de ellos. Devuelve {"picos": [(x, y, canal, radio), ...], "razones": matriz 3×3,
    "bordes": (arriba, abajo, izquierda, derecha)}; `razones[c][o]` es lo que sube el
    canal c por cada ADU del canal o en una estrella corriente de esta foto. No
    cambia `cubo`. Lo que devuelve vale también para las capas de estrellas aparte
    del mismo apilado (aplicar_apilado).
    """
    cubo = np.asarray(cubo, dtype=np.float32)
    nada = {"picos": [], "razones": np.ones((3, 3), np.float32), "bordes": (False, False, False, False)}
    if cubo.ndim != 3 or cubo.shape[0] != 3 or min(cubo.shape[1:]) < 64:
        return nada
    exceso, sigma, suma = [], [], []
    for c in range(3):
        canal = np.ascontiguousarray(np.nan_to_num(cubo[c]))
        e = canal - cv2.medianBlur(canal, 5)
        m = e[::3, ::3]
        exceso.append(e)
        sigma.append(1.4826 * float(np.median(np.abs(m - np.median(m)))) + 1e-6)
        suma.append(cv2.blur(e, (3, 3)) * 9.0)      # el pico y sus ocho vecinos
    nucleo = np.ones((3, 3), np.uint8)       # máximo entre sus ocho vecinos: un pico de un píxel pegado a otro también cuenta
    h, w = cubo.shape[1:]
    x0, y0, x1, y1 = 0, 0, w, h
    if zona:
        x0, y0 = max(0, int(zona[0])), max(0, int(zona[1]))
        x1, y1 = min(w, x0 + int(zona[2])), min(h, y0 + int(zona[3]))
    dentro = np.zeros((h, w), bool)
    dentro[y0 + MARGEN_ZONA:y1 - MARGEN_ZONA, x0 + MARGEN_ZONA:x1 - MARGEN_ZONA] = True
    candidatos = []         # (x, y, canal, sigmas, compañía)
    razones = np.ones((3, 3), np.float32)
    anchura_estrellas = [0.0, 0.0, 0.0]
    for c in range(3):
        otros = [k for k in range(3) if k != c]
        pico = (exceso[c] > SIGMAS_COPIA * sigma[c]) & (exceso[c] == cv2.dilate(exceso[c], nucleo))
        ys, xs = np.nonzero(pico & dentro)
        if len(ys) == 0:
            continue
        propio = suma[c][ys, xs]
        sigmas = exceso[c][ys, xs] / sigma[c]
        compania = np.maximum(suma[otros[0]][ys, xs] / sigma[otros[0]],
                              suma[otros[1]][ys, xs] / sigma[otros[1]]) / (propio / sigma[c])
        # Estrellas corrientes: bien acompañadas y de brillo medio. Dan el color normal
        # de una estrella en esta foto y la anchura con la que comparar
        normales = np.nonzero((compania > 0.5) & (sigmas > 30) & (sigmas < 400))[0]
        if len(normales):
            for o in otros:
                razones[c, o] = float(np.median(propio[normales] / np.maximum(suma[o][ys, xs][normales], 1e-6)))
            anchura_estrellas[c] = float(np.median([_anchura(exceso[c], xs[i], ys[i]) for i in normales[:300]]))
        for i in np.nonzero(compania < COMPANIA_COPIA)[0]:
            candidatos.append((int(xs[i]), int(ys[i]), c, float(sigmas[i]), float(compania[i])))
    claros = []
    for x, y, c, s, q in candidatos:
        if s < SIGMAS_PICO or q >= COMPANIA_MAXIMA:
            continue
        if anchura_estrellas[c] > 0 and _anchura(exceso[c], x, y) > ANCHURA_MAXIMA * anchura_estrellas[c]:
            continue
        claros.append((x, y, c))
    picos = {}
    for x, y, c, s, q in candidatos:        # los claros y sus copias por dither
        if (x, y, c) in claros or any(k == c and abs(x - a) <= RADIO_COPIAS and abs(y - b) <= RADIO_COPIAS
                                      for a, b, k in claros):
            picos[(x, y, c)] = min(RADIO_TAPADO_MAX, RADIO_TAPADO + int(s / SIGMAS_POR_PIXEL))
    if len(picos) > MAX_PICOS:
        picos = {}
    return {"picos": sorted(k + (r,) for k, r in picos.items()), "razones": razones, "bordes": _bordes_ruidosos(cubo)}


def aplicar_apilado(cubo, analisis):
    """
    Tapa en `cubo` (3, H, W) lo que encontró analizar_apilado y devuelve el resultado
    (el mismo `cubo` si no había nada; si no, una copia). Vale para el apilado y para
    sus capas de estrellas aparte, que tienen la misma geometría: en cada pico el
    canal que sobra se queda en lo que le corresponde por los otros dos (el fondo de
    alrededor más lo que suban ellos, con el color de una estrella corriente), y la
    fila o columna del borde se copia de la de al lado.
    """
    picos, bordes = analisis.get("picos") or [], analisis.get("bordes") or (False,) * 4
    if not picos and not any(bordes):
        return cubo
    salida = np.array(cubo, dtype=np.float32, copy=True)
    h, w = salida.shape[1:]
    if bordes[0]:
        salida[:, 0, :] = salida[:, 1, :]
    if bordes[1]:
        salida[:, -1, :] = salida[:, -2, :]
    if bordes[2]:
        salida[:, :, 0] = salida[:, :, 1]
    if bordes[3]:
        salida[:, :, -1] = salida[:, :, -2]
    razones = np.asarray(analisis.get("razones", np.ones((3, 3))), dtype=np.float32)
    for x, y, c, r in picos:
        R = r + 5
        if x < R or y < R or x >= w - R or y >= h - R:
            continue
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        dist = np.hypot(xx, yy)
        disco = dist <= r + 0.3
        anillo = (dist >= r + 1) & (dist <= R)
        ventana = salida[:, y - R:y + R + 1, x - R:x + R + 1]      # una vista: se escribe en `salida`
        fondo = [float(np.median(ventana[k][anillo])) for k in range(3)]
        otros = [k for k in range(3) if k != c]
        previsto = 0.5 * sum(razones[c, o] * (ventana[o] - fondo[o]) for o in otros)
        # Sobre el halo de una estrella el color no es el de una estrella corriente: si en el
        # anillo el canal sigue de cerca a los otros dos, se usa la proporción que tiene ahí
        # (M 17 del 8-oct: un pico rojo en el halo de una estrella naranja dejaba un cerco verde)
        escala = 1.0
        pa, ra = previsto[anillo], ventana[c][anillo] - fondo[c]
        vp, vr = float(np.var(pa)), float(np.var(ra))
        if vp > 0 and vr > 0:
            covarianza = float(np.mean((pa - pa.mean()) * (ra - ra.mean())))
            if covarianza / np.sqrt(vp * vr) > CORRELACION_HALO:
                escala = float(np.clip(covarianza / vp, 0.4, 3.0))
        esperado = fondo[c] + escala * previsto
        ventana[c][disco] = np.minimum(ventana[c], esperado)[disco]
    return salida
