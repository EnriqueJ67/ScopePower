# herramientas/probar_deriva.py
#
# Prueba sintética de la corrección de la deriva del campo (deriva.py) sin montura,
# cámara ni ASTAP:
#
#   - Noche simulada de dos horas en el mismo objeto con 6″/min de deriva hacia el norte
#     (error de puesta en estación), fotos de 60 s, dither cada 3 fotos y el apilador
#     resolviendo cada foto con una foto de retraso: sin corregir el encuadre se va 12′;
#     corrigiendo se queda cerca de su sitio, con el dither y sin él, y la velocidad
#     medida es la de verdad.
#   - No se corrige dos veces lo mismo: tras una corrección no hay otra hasta tener medida
#     una foto hecha después, ni antes de `cada`.
#   - Fotos de otra sesión o sin las claves no cuentan; un salto de más de 5′ o la montura
#     movida por algo ajeno (GoTo, centrado) empiezan otra medida.
#   - Dither.mover con la corrección dentro, en la montura altacimutal falsa: el punto de
#     partida se desplaza lo corregido, sin tomarlo por un movimiento ajeno, y la montura
#     acaba alrededor del punto de partida nuevo.
#
#   python herramientas\probar_deriva.py
#
# Sale con código 0 si todo pasa y 1 si no. Tarda unos diez segundos.

import os
import sys
import math
import random

from astropy.coordinates import SkyCoord
import astropy.units as u

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from probar_guiado_disco import LUGAR, comprobar, FALLOS     # noqa: E402  (también fija el cwd y J2000)
from probar_dither import MonturaConGoTo, apunta, AMPLITUD     # noqa: E402

import deriva                                                  # noqa: E402
import dither                                                  # noqa: E402

ESCALA = 3.2           # ″/px
UMBRAL_PX = 10
CADA_S = 60.0
EXPOSICION = 60.0
VELOCIDAD = (0.0, 6.0)  # ″/min (este, norte)
CENTRO0 = SkyCoord(ra=83.82 * u.deg, dec=-5.39 * u.deg)


class Reloj:
    def __init__(self):
        self.t = 1.0e9

    def __call__(self):
        return self.t


def desplazado(c, e, n):
    return c.spherical_offsets_by(e * u.arcsec, n * u.arcsec)


def noche(corregir=True, con_dither=True, horas=2.0, semilla=1):
    """
    Simula el bucle del apilado. El centro de cada foto en el cielo es el de partida más lo
    que la app ha movido la montura a propósito más la deriva. Devuelve (errores en ″ de cada
    foto respecto a donde debería estar, correcciones, estado final).
    """
    rng = random.Random(semilla)
    reloj = Reloj()
    d = deriva.Deriva(reloj=reloj)
    t0 = reloj.t
    mandado = [0.0, 0.0]                 # lo que se ha movido de verdad la montura a propósito
    dither_pos = (0.0, 0.0)              # dónde quiere el dither el encuadre respecto al de partida
    por_resolver = None                  # (cabecera, centro): el apilador va una foto por detrás
    errores, correcciones = [], 0
    fotos = int(horas * 3600 / (EXPOSICION + 5))
    for i in range(fotos):
        toca_dither = con_dither and i > 0 and i % 3 == 0
        c = d.pendiente(UMBRAL_PX * ESCALA, CADA_S) if corregir else None
        if toca_dither:
            nuevo = (rng.uniform(-AMPLITUD, AMPLITUD) * 0.7, rng.uniform(-AMPLITUD, AMPLITUD) * 0.7)
            # el dither llega a su punto con un residuo de hasta un cuarto de la amplitud
            residuo = (rng.uniform(-6, 6), rng.uniform(-6, 6))
            mov = (nuevo[0] - dither_pos[0] + (c[0] if c else 0) + residuo[0],
                   nuevo[1] - dither_pos[1] + (c[1] if c else 0) + residuo[1])
            dither_pos = nuevo
            mandado[0] += mov[0]
            mandado[1] += mov[1]
            d.anotar_movimiento(mov, c or (0.0, 0.0))
            correcciones += bool(c)
        elif c:
            real = (c[0] * rng.uniform(0.9, 1.1), c[1] * rng.uniform(0.9, 1.1))
            mandado[0] += real[0]
            mandado[1] += real[1]
            d.anotar_movimiento(real, real)
            correcciones += 1
        # La foto
        reloj.t += EXPOSICION
        cab = {k: v[0] for k, v in d.cabecera(EXPOSICION).items()}
        t_medio = reloj.t - EXPOSICION / 2 - t0
        deriva_e = VELOCIDAD[0] * t_medio / 60 + rng.gauss(0, 1.5)
        deriva_n = VELOCIDAD[1] * t_medio / 60 + rng.gauss(0, 1.5)
        centro = desplazado(CENTRO0, mandado[0] + deriva_e, mandado[1] + deriva_n)
        deseado = desplazado(CENTRO0, dither_pos[0], dither_pos[1])
        errores.append(float(deseado.separation(centro).arcsec))
        if por_resolver is not None:
            d.medir(*por_resolver)
        por_resolver = (cab, centro)
        reloj.t += 5.0
    return errores, correcciones, d


def caso_noche():
    print("Dos horas en el mismo objeto con 6″/min de deriva hacia el norte")
    errores, n, d0 = noche(corregir=False)
    comprobar(errores[-1] > 600 and d0.referencia is not None and len(d0.medidas) > 20,
              "sin corregir la deriva se sigue midiendo toda la noche, sin tomarla por un salto")
    comprobar(errores[-1] > 600, f"sin corregir, el encuadre acaba a {errores[-1]:.0f}″ ({errores[-1] / ESCALA:.0f} px)")

    for con_dither in (True, False):
        errores, n, d = noche(corregir=True, con_dither=con_dither)
        peor = max(errores[10:])
        texto = "con dither cada 3 fotos" if con_dither else "sin dither"
        # umbral más lo que deriva mientras la corrección se ve en una foto ya resuelta (~3 min)
        comprobar(peor < UMBRAL_PX * ESCALA + 3 * math.hypot(*VELOCIDAD) + 15,
                  f"{texto}: {n} correcciones, el encuadre nunca pasa de {peor:.0f}″ ({peor / ESCALA:.0f} px) "
                  f"de su sitio tras las primeras fotos")
        comprobar(5 <= n <= 60, "  ni pocas ni una por foto")
        vel = d.estado(ESCALA)["velocidad_arcsec_min"]
        comprobar(vel is not None and abs(vel[0] - VELOCIDAD[0]) < 0.6 and abs(vel[1] - VELOCIDAD[1]) < 0.6,
                  f"  velocidad medida {vel} ″/min (de verdad {VELOCIDAD})")


def caso_sin_doble_correccion():
    print("Tras corregir no se vuelve a corregir hasta medir una foto nueva, ni antes de `cada`")
    reloj = Reloj()
    d = deriva.Deriva(reloj=reloj)
    for k in range(4):
        cab = {c: v[0] for c, v in d.cabecera(0).items()}
        d.medir(cab, desplazado(CENTRO0, 0, 20.0 * k))
        reloj.t += 60
    c = d.pendiente(30.0, CADA_S)
    comprobar(c is not None and c[1] < -50, f"toca corregir: {c}")
    d.anotar_movimiento(c, c)
    reloj.t += 600
    comprobar(d.pendiente(30.0, CADA_S) is None, "sin foto medida después, no se corrige otra vez")
    cab = {k: v[0] for k, v in d.cabecera(0).items()}
    reloj.t += 1
    d.medir(cab, desplazado(CENTRO0, c[0], 20.0 * 3 + c[1] + 10))
    comprobar(d.pendiente(30.0, 7200) is None, "con la foto medida pero antes de `cada`, tampoco")


def caso_reinicios():
    print("Fotos de otra sesión, saltos grandes y movimientos ajenos")
    reloj = Reloj()
    d = deriva.Deriva(reloj=reloj)
    cab = {k: v[0] for k, v in d.cabecera(0).items()}
    d.medir(cab, CENTRO0)
    vieja = dict(cab)
    d.reiniciar("prueba")
    comprobar(d.medir(vieja, desplazado(CENTRO0, 0, 30)) is None, "una foto de la sesión anterior no cuenta")
    comprobar(d.medir({"OBJECT": "M 42"}, CENTRO0) is None, "una foto sin las claves no cuenta")
    cab = {k: v[0] for k, v in d.cabecera(0).items()}
    d.medir(cab, CENTRO0)
    reloj.t += 60
    cab = {k: v[0] for k, v in d.cabecera(0).items()}
    comprobar(d.medir(cab, desplazado(CENTRO0, 0, 900)) is None and d.referencia is None,
              "15′ de salto de una foto a la siguiente: otra medida")
    d.anotar_movimiento((0, 0), apuntado=CENTRO0)
    comprobar(not d.comprobar_apuntado(desplazado(CENTRO0, 5, 5)), "unos segundos de arco en los codificadores: nada")
    comprobar(d.comprobar_apuntado(desplazado(CENTRO0, 0, 300)), "5′ en los codificadores sin la app: otra medida")


def caso_dither_con_correccion():
    print("Dither con la corrección de deriva dentro, en la montura altacimutal falsa")
    m = MonturaConGoTo()
    dt = dither.Dither(rng=random.Random(5))
    dt.mover(m, AMPLITUD, LUGAR)
    origen = dt.origen
    c = (0.0, -60.0)
    r = dt.mover(m, AMPLITUD, LUGAR, correccion=c)
    comprobar(not r["nuevo_origen"] and r["correccion"] == c, "no lo toma por un movimiento ajeno")
    e, n = deriva.desplazamiento(origen, dt.origen)
    comprobar(abs(e - c[0]) < 0.5 and abs(n - c[1]) < 0.5, f"el punto de partida se ha movido ({e:.1f}″, {n:.1f}″)")
    tol = max(dither.TOLERANCIA_MINIMA_ARCMIN * 60, dither.TOLERANCIA_FRACCION * AMPLITUD)
    lejos = float(apunta(m).separation(dt.origen).arcsec)
    comprobar(lejos <= AMPLITUD + tol + 2, f"la montura queda a {lejos:.0f}″ del punto de partida nuevo")
    comprobar(r["apuntado"] is not None and r["movido_real"] is not None, "y dice cuánto se ha movido de verdad")
    r = dt.mover(m, AMPLITUD, LUGAR)
    comprobar(not r["nuevo_origen"], "el dither siguiente sigue con el mismo punto de partida")
    dt.desplazar_origen((40.0, 0.0))
    m._ra_h, m._dec = dt.punto(dt.desplazamiento).ra.hour, dt.punto(dt.desplazamiento).dec.deg
    r = dt.mover(m, AMPLITUD, LUGAR)
    comprobar(not r["nuevo_origen"], "corrección hecha aparte con desplazar_origen: tampoco")


def main():
    caso_noche()
    caso_sin_doble_correccion()
    caso_reinicios()
    caso_dither_con_correccion()
    print()
    if FALLOS:
        print(f"❌ {len(FALLOS)} comprobaciones fallidas")
        sys.exit(1)
    print("✅ Todo bien")


if __name__ == "__main__":
    main()
