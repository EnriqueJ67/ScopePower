# herramientas/probar_autoenfoque.py
#
# Prueba del enfoque automático (autoenfoque.py) sin enfocador ni cámara: el enfocador simulado de
# enfocador.py (con holgura, como un piñón-cremallera) y un «vivo» falso que, en lugar de fotogramas,
# le pasa al autoenfoque lo que mediría enfoque.py con una óptica inventada cuyo foco se conoce:
#
#   1. La hipérbola de la curva en V encuentra el vértice con datos exactos y con un punto malo.
#   2. Estrella sin máscara: FWHM = √(2,2² + (k·desenfoque)²) con el ruido del seeing, el foco fuera
#      del primer barrido (la curva se alarga) y holgura en el enfocador. Los fotogramas con el tubo
#      moviéndose salen «movidos» y no cuentan.
#   3. Sol: anchura del limbo = √(4,1² + desenfoque²) más el seeing, que solo la ensancha (percentil 25).
#   4. Bahtinov: el desvío del pico central es una recta que cruza el cero en el foco (con la pendiente
#      negativa: el signo depende de cómo esté girada la máscara).
#   5. Curva plana (la estrella no cambia): avisa y deja el enfocador donde estaba.
#   6. «Parar» a mitad.
#   7. Lo que se toma de cada fotograma.
#   8. Calibración: mide el paso de la curva y la holgura del simulador (estrella y Sol) y los guarda.
#   9. Varias estrellas: en un campo sintético con estrellas, una saturada y píxeles calientes, la
#      mediana del FWHM sale bien sin la saturada ni los calientes, y con el seeing de cada estrella
#      baila bastante menos que la de la más brillante sola.
#  10. Píxeles calientes con exposición corta (como Altair a 0,3–5 s el 5-nov en mini bestia, donde 21 de
#      las 25 «estrellas» eran calientes): con color no se cuela ninguno porque no tienen luz en rojo ni
#      en azul; sin color, por ser un píxel solo. Y al desenfocar, la medida del campo sube.
#
#   python herramientas\probar_autoenfoque.py
#
# Sale con código 0 si todo va bien y 1 si algo falla. Lo ejecuta el workflow «Comprobar».

import os
import sys
import tempfile
import threading
import time

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)

import numpy as np

import autoenfoque
import enfocador

fallos = []


def comprobar(condicion, texto):
    print(("  OK  " if condicion else "  MAL ") + texto)
    if not condicion:
        fallos.append(texto)


class TrabajadorFalso:
    """Lo que hace TrabajadorCOM con el enfocador, sin COM: ejecuta la orden con el simulador."""

    def __init__(self, sim):
        self.sim = sim
        self._lock = threading.Lock()

    def ejecutar(self, fn, timeout=30, conectar=True):
        with self._lock:
            return fn(self.sim)


class VivoFalso:
    """Manda al autoenfoque una medida cada `cada_s`, como el bucle del vivo con cada fotograma."""

    def __init__(self, trabajo, sim, medir, cada_s=0.01):
        self.trabajo, self.sim, self.medir, self.cada_s = trabajo, sim, medir, cada_s
        self.rng = np.random.default_rng(7)
        self._parar = threading.Event()
        self.hilo = threading.Thread(target=self._bucle, daemon=True)

    def _bucle(self):
        while not self._parar.is_set():
            info = self.medir(self.sim.posicion_optica, self.sim.IsMoving, self.rng)
            self.trabajo.anotar(info, 0.0)
            time.sleep(self.cada_s)

    def __enter__(self):
        self.hilo.start()
        return self

    def __exit__(self, *a):
        self._parar.set()
        self.hilo.join(2)


CONF = dict(enfocador.POR_DEFECTO, paso_curva=100, puntos_curva=9, holgura=30, asentamiento_s=0.05,
            segundos_punto=0.15, fotogramas_punto=5)


def correr(medir, inicial, holgura_sim=30, conf=None, metodo="auto", objetivo="", parar_tras_s=None, guardar_config=None,
           volver_si_falla=False):
    sim = enfocador.EnfocadorSimulado(maximo=20000, inicial=inicial, velocidad=20000.0, holgura=holgura_sim)
    motor = enfocador.Enfocador(TrabajadorFalso(sim))
    ruta = os.path.join(tempfile.mkdtemp(prefix="autoenfoque_"), "enfocador.json")
    trabajo = autoenfoque.TrabajoAutoenfoque(ruta_guardados=ruta)
    with VivoFalso(trabajo, sim, medir):
        trabajo.iniciar(motor, conf or CONF, metodo=metodo, objetivo=objetivo, guardar_config=guardar_config,
                        volver_si_falla=volver_si_falla)
        if parar_tras_s:
            time.sleep(parar_tras_s)
            trabajo.parar()
        trabajo.esperar(120)
    return trabajo, sim, ruta


def estrella(foco, k=0.012, suelo=2.2):
    def medir(p, moviendo, rng):
        if moviendo:
            return {"fwhm_g": 9.0, "movida": True}
        v = np.hypot(suelo, k * (p - foco)) * (1 + 0.04 * rng.standard_normal())
        return {"fwhm_g": round(float(v), 2), "movida": False, "saturada": False, "sin_estrella": False}
    return medir


def main():
    print("1. Ajuste de la hipérbola")
    xs = np.arange(9000, 10900, 100)
    ys = np.hypot(3.0, 0.01 * (xs - 9876))
    aj = autoenfoque.ajustar_hiperbola(xs, ys)
    comprobar(aj is not None and abs(aj["centro"] - 9876) < 1 and abs(aj["minimo"] - 3.0) < 0.05,
              f"datos exactos: centro {aj and round(aj['centro'], 1)} (9876), mínimo {aj and round(aj['minimo'], 2)} (3)")
    ys_malo = ys.copy()
    ys_malo[3] *= 2.5                                  # una nube en un punto
    aj = autoenfoque.ajustar_hiperbola(xs, ys_malo)
    comprobar(aj is not None and abs(aj["centro"] - 9876) < 15, f"con un punto malo: centro {aj and round(aj['centro'], 1)}")
    comprobar(autoenfoque.ajustar_hiperbola(xs, -ys + 20) is None, "una curva que abre hacia abajo no es una V")

    print("2. Estrella sin máscara, foco fuera del primer barrido y con holgura")
    foco = 10520
    trabajo, sim, ruta = correr(estrella(foco), inicial=10000)
    est = trabajo.estado()
    print(f"     {est['mensaje'] or est['error']} · {len(est['puntos'])} puntos · tubo en {sim.posicion_optica:.0f}")
    comprobar(not est["error"], "sin error")
    comprobar(est["metodo"] == "curva" and est["tipo"] == "estrella", f"método {est['metodo']}, tipo {est['tipo']}")
    comprobar(max(pt["p"] for pt in est["puntos"]) > 10400, "la curva se ha alargado hacia el foco")
    comprobar(abs(sim.posicion_optica - foco) <= 25, f"el tubo queda a {sim.posicion_optica - foco:+.0f} pasos del foco (≤ 25)")
    guardado = autoenfoque.leer_guardados(ruta).get("noche")
    comprobar(guardado is not None and guardado["posicion"] == est["resultado"]["posicion"], "foco guardado como «noche»")

    print("3. Sol: anchura del limbo con seeing")
    foco = 9790

    def sol(p, moviendo, rng):
        if moviendo:
            return {"limbo": None, "motivo": "la imagen se mueve"}
        v = np.hypot(4.1, 0.01 * (p - foco)) + abs(rng.normal(0, 0.4))   # el seeing solo ensancha
        return {"limbo": round(float(v), 2), "limbo_foto": round(float(v), 2)}
    conf = dict(CONF, holgura=0)                       # la holgura de verdad (40) no se sabe: la cubre el paso de más
    trabajo, sim, ruta = correr(sol, inicial=10000, holgura_sim=40, conf=conf, objetivo="sol")
    est = trabajo.estado()
    print(f"     {est['mensaje'] or est['error']} · {len(est['puntos'])} puntos · tubo en {sim.posicion_optica:.0f}")
    comprobar(not est["error"] and est["tipo"] == "disco", "curva del limbo sin error")
    comprobar(abs(sim.posicion_optica - foco) <= 40, f"el tubo queda a {sim.posicion_optica - foco:+.0f} pasos del foco (≤ 40)")
    comprobar("sol" in autoenfoque.leer_guardados(ruta), "foco guardado como «sol»")

    print("4. Bahtinov (pendiente negativa)")
    foco = 10230

    def bahtinov(p, moviendo, rng):
        if moviendo:
            return {"fwhm_g": 9.0, "movida": True}
        d = -0.004 * (p - foco) + rng.normal(0, 0.03)
        return {"fwhm_g": 3.0, "bahtinov": {"desvio": round(d, 2), "desvio_foto": round(float(d), 3)}}
    trabajo, sim, ruta = correr(bahtinov, inicial=10000)
    est = trabajo.estado()
    print(f"     {est['mensaje'] or est['error']} · {len(est['puntos'])} puntos · tubo en {sim.posicion_optica:.0f}")
    comprobar(not est["error"] and est["metodo"] == "bahtinov", "método Bahtinov sin error")
    comprobar(len(est["puntos"]) <= 6, f"pocas posiciones: {len(est['puntos'])}")
    comprobar(abs(sim.posicion_optica - foco) <= 45, f"el tubo queda a {sim.posicion_optica - foco:+.0f} pasos del foco (≤ 45)")

    print("5. Curva plana")
    trabajo, sim, ruta = correr(estrella(10000, k=0.0001), inicial=10000)
    est = trabajo.estado()
    comprobar("plana" in (est["error"] or ""), f"avisa: {est['error']}")
    comprobar(abs(sim.Position - 10000) <= 1, f"el enfocador vuelve a donde estaba ({sim.Position})")

    print("6. Parar a mitad")
    trabajo, sim, ruta = correr(estrella(10500), inicial=10000, parar_tras_s=0.5)
    est = trabajo.estado()
    comprobar(est["fase"] == "parado" and not est["en_curso"], f"fase {est['fase']}")
    comprobar(not sim.IsMoving, "el enfocador está quieto")
    trabajo, sim, ruta = correr(estrella(10500), inicial=10000, parar_tras_s=0.5, volver_si_falla=True)
    comprobar(trabajo.estado()["fase"] == "parado" and sim.Position == 10000,
              f"en mitad del apilado (volver_si_falla) vuelve a donde estaba ({sim.Position})")

    def nube(p, moviendo, rng):
        return None if p < 9800 else {"fwhm_g": 3.0}
    trabajo, sim, ruta = correr(nube, inicial=10000, volver_si_falla=True)
    comprobar(trabajo.estado()["error"] and sim.Position == 10000,
              f"si falla a mitad de la curva (una nube), también vuelve ({sim.Position}: {trabajo.estado()['error']})")

    print("7. Lo que se toma de cada fotograma")
    comprobar(autoenfoque.muestra({"fwhm_g": 3.1, "movida": True}) is None, "estrella movida: no cuenta")
    comprobar(autoenfoque.muestra({"limbo": 4.2, "limbo_foto": None}) is None, "limbo rechazado en ese fotograma: no cuenta")
    comprobar(autoenfoque.muestra({"limbo": 4.2, "limbo_foto": 4.5}) == ("disco", 4.5), "limbo: el del fotograma, no el de la ventana")
    comprobar(autoenfoque.muestra({"fwhm_g": 3.0, "bahtinov": {"desvio": 0.5, "desvio_foto": 0.7}}) == ("bahtinov", 0.7),
              "Bahtinov: el desvío del fotograma")
    comprobar(autoenfoque.muestra({"fwhm_g": 3.1, "fwhm_campo": 3.4, "n_estrellas": 12}) == ("estrella", 3.4),
              "con varias estrellas: la mediana del campo")
    comprobar(autoenfoque.muestra({"fwhm_g": 3.1, "fwhm_campo": 3.4, "n_estrellas": 2}) == ("estrella", 3.1),
              "con menos de 3: la más brillante")
    comprobar(autoenfoque.muestra({"fwhm_g": 9.0, "saturada": True, "fwhm_campo": 3.4, "n_estrellas": 8}) == ("estrella", 3.4),
              "la más brillante saturada no tira el fotograma si hay campo")

    print("8. Calibración del paso de la curva y la holgura")
    # Estrella: a/k = 2,2/0,012 = 183 pasos → paso_curva ≈ 183·√8/4 = 130; holgura de verdad 40
    for nombre, medir, foco, holgura_real, paso_esperado, objetivo in (
            ("estrella", estrella(10100), 10100, 40, 2.2 / 0.012 * np.sqrt(8) / 4, ""),
            ("Sol", None, 9900, 80, 4.1 / 0.01 * np.sqrt(8) / 4, "sol")):
        if medir is None:
            def medir(p, moviendo, rng, foco=foco):
                if moviendo:
                    return {"limbo": None}
                v = np.hypot(4.1, 0.01 * (p - foco)) + abs(rng.normal(0, 0.3))
                return {"limbo": round(float(v), 2), "limbo_foto": round(float(v), 2)}
        guardado = {}
        conf = dict(CONF, holgura=0, paso_curva=100)
        trabajo, sim, ruta = correr(medir, inicial=10000, holgura_sim=holgura_real, conf=conf, metodo="calibrar",
                                    objetivo=objetivo, guardar_config=guardado.update)
        est = trabajo.estado()
        cal = (est["resultado"] or {}).get("calibracion") or {}
        print(f"     {nombre}: {est['mensaje'] or est['error']} · {len(est['puntos'])} puntos")
        comprobar(not est["error"] and guardado.get("paso_curva") == cal.get("paso_curva") and guardado.get("calibrado"),
                  f"{nombre}: calibrado y guardado en [Enfocador] ({guardado})")
        comprobar(abs(cal.get("paso_curva", 0) - paso_esperado) <= 0.25 * paso_esperado,
                  f"{nombre}: paso_curva {cal.get('paso_curva')} (≈ {paso_esperado:.0f})")
        comprobar(abs(cal.get("holgura", -999) - holgura_real) <= 0.5 * holgura_real,
                  f"{nombre}: holgura {cal.get('holgura')} (de verdad {holgura_real})")
        comprobar(abs(sim.posicion_optica - foco) <= 30, f"{nombre}: el tubo queda a {sim.posicion_optica - foco:+.0f} pasos del foco")
    trabajo, sim, ruta = correr(lambda p, m, r: {"fwhm_g": 3.0, "bahtinov": {"desvio": 0.5, "desvio_foto": 0.5}},
                                inicial=10000, metodo="calibrar")
    comprobar("máscara" in (trabajo.estado()["error"] or ""), "con la máscara puesta no calibra y lo dice")

    print("9. Varias estrellas del campo (enfoque.estrellas_del_campo)")
    import enfoque
    rng = np.random.default_rng(3)
    lado = 600
    yy, xx = np.mgrid[0:lado, 0:lado]
    posiciones = [(int(x), int(y)) for x, y in rng.uniform(60, lado - 60, size=(40, 2))]
    posiciones = [p for i, p in enumerate(posiciones) if all(np.hypot(p[0] - q[0], p[1] - q[1]) > 40 for q in posiciones[:i])]

    def campo(sigmas, saturada=True):
        img = rng.normal(1000, 15, (lado, lado)).astype(np.float32)
        for (x, y), s_, k in zip(posiciones, sigmas, range(len(posiciones))):
            pico = 20000 * 0.93 ** k
            img += (pico * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s_ * s_))).astype(np.float32)
        if saturada:   # una estrella quemada, más gorda por el núcleo recortado
            img += (200000 * np.exp(-((xx - 300) ** 2 + (yy - 40) ** 2) / (2 * 3.0 ** 2))).astype(np.float32)
        for __ in range(20):                                    # píxeles calientes
            img[rng.integers(30, lado - 30), rng.integers(30, lado - 30)] = 30000
        return np.clip(img, 0, 65535)

    sigma = 1.6
    img = campo([sigma] * len(posiciones))
    info = enfoque.medir(img, img, img, escala_px=1.0)     # gris: la misma luz en los tres colores
    esperado = 2.355 * sigma
    print(f"     {len(posiciones)} estrellas puestas · medidas {info.get('n_estrellas')} · campo {info.get('fwhm_campo')} px"
          f" · la más brillante {info.get('fwhm_g')} px (de verdad {esperado:.2f})")
    comprobar(info.get("n_estrellas", 0) >= 15, f"mide muchas estrellas ({info.get('n_estrellas')})")
    comprobar(abs(info.get("fwhm_campo", 0) - esperado) <= 0.12 * esperado, "la mediana del campo sale bien (sin la saturada ni los calientes)")
    # Seeing: cada estrella de cada fotograma con un 12 % de error propio
    unas, campos = [], []
    for __ in range(40):
        img = campo(sigma * (1 + 0.12 * rng.standard_normal(len(posiciones))), saturada=False)
        info = enfoque.medir(img, img, img, escala_px=1.0)
        unas.append(info["fwhm_g"])
        campos.append(info["fwhm_campo"])
    d1, dn = float(np.std(unas)), float(np.std(campos))
    print(f"     dispersión entre fotogramas: una estrella {d1:.3f} px · campo {dn:.3f} px")
    comprobar(dn < 0.6 * d1, "la mediana del campo baila bastante menos que una estrella sola")

    print("10. Píxeles calientes con exposición corta")
    pocas = posiciones[:4]

    def corta(s_, color=True):
        """Pocas estrellas débiles y 60 píxeles calientes en el verde, con su ruido alrededor."""
        planos = []
        for k_color in range(3 if color else 1):
            img = rng.normal(500, 12, (lado, lado)).astype(np.float32)
            for (x, y), k in zip(pocas, range(4)):
                img += (3000 * 0.8 ** k * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s_ * s_))).astype(np.float32)
            planos.append(img)
        r2 = np.random.default_rng(11)                          # los mismos sitios del sensor en cada toma
        for __ in range(60):
            y, x = int(r2.integers(40, lado - 40)), int(r2.integers(40, lado - 40))
            planos[1 if color else 0][y, x] += float(r2.uniform(2000, 20000))
        return planos

    r, g, b = corta(1.6)
    info = enfoque.medir(g, r, b, escala_px=1.0)
    comprobar(info.get("n_estrellas", 0) <= len(pocas), f"con color: {info.get('n_estrellas')} estrellas (hay {len(pocas)} y 60 calientes)")
    (g_mono,) = corta(1.6, color=False)
    n_mono = len(enfoque.estrellas_del_campo(g_mono, 7, 1.0))
    comprobar(n_mono <= len(pocas), f"sin color (mono): {n_mono} estrellas (hay {len(pocas)} y 60 calientes)")
    r, g, b = corta(3.2)
    info2 = enfoque.medir(g, r, b, escala_px=1.0)
    comprobar(info2.get("fwhm_campo", 0) > 1.5 * info.get("fwhm_campo", 99),
              f"al desenfocar la medida del campo sube: {info.get('fwhm_campo')} → {info2.get('fwhm_campo')} px")

    if fallos:
        print(f"\n{len(fallos)} comprobaciones fallan")
        return 1
    print("\nTodo bien")
    return 0


if __name__ == "__main__":
    sys.exit(main())
