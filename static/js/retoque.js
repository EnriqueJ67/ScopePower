// static/js/retoque.js — los ajustes rápidos del editor de la galería, hechos en el navegador.
//
// El servidor manda la BASE de la vista previa (la foto estirada, con el fondo
// neutralizado y el color de las estrellas, en 8 bits), las dos máscaras de
// estrellas y la firma como capa transparente (editor_fotos.vista_previa). Aquí se
// aplican sobre esa base, en vivo y sin pedir nada al mini PC, los mismos pasos que
// procesado.ajustes_rapidos hace en coma flotante al guardar, EN EL MISMO ORDEN:
//
//   1. temperatura de color   afín alrededor del nivel del cielo (fondo), por canal
//   2. brillo general         potencia 2^(-brillo), por canal
//   3. SCNR                   G -= factor · max(G - (R + B) / 2, 0), sin las estrellas si se pide
//   4. saturación             S × factor en HSV (V y H fijos), × factor_estrellas en las estrellas pequeñas,
//                             y × el color selectivo del cuentagotas (ver más abajo)
//   5. curvas                 la de los tres canales y después la de cada uno (curvas.js)
//
// Con las ESTRELLAS APARTE (estrellas_aparte.py) el paquete trae además la capa de
// estrellas sobre negro, y se hace lo que procesado.ajustes_rapidos_capas: sobre la
// base (el objeto, sin estrellas) los pasos 1-4 con la saturación general; sobre la
// capa, temperatura (sobre negro) y brillo, el SCNR si se pide también en las
// estrellas, su propia saturación y el tamaño (0..100 %); pantalla de las dos
// (1 - (1 - a)(1 - b)) y, al final, las curvas.
//
// El REALCE DEL OBJETO (procesado.realzar, la misma cuenta; solo con las estrellas aparte)
// va entre los pasos 2 y 3: cada canal se aleja del cielo (el fondo, pasado por el brillo)
// por 1 + realce · 3 · peso / (1 + (D / 0,10)²), con D lo que el canal mayor tiene sobre
// el cielo y `peso` (0..1) el mapa de dónde hay objeto que manda el servidor
// (procesado.peso_objeto, paquete.realce). Sube lo débil y deja lo brillante y el cielo.
//
// El tamaño REDUCE las estrellas pintándolas de nuevo como campanas de Gauss
// (procesado.pintar_estrellas, la misma aritmética) desde el catálogo que manda el
// servidor (procesado.catalogo_estrellas: x, y, sigma, r, g, b y sobreexposición A de cada
// estrella): sigma nueva = raíz((sigma·tamaño)² + 0,5²), la misma proporción para todas,
// hasta 3,5 sigmas (o con perfil de Moffat de la misma media altura, según el halo:
// procesado.beta_halo); el color por A y recortado a 1 (la cima blanca de las brillantes);
// donde se solapan manda la más brillante; por debajo del 25 % el pico baja con
// (tamaño/0,25)², y entre el 100 y el 85 % se funde con la capa original. Se pinta una
// vez por valor del deslizador (_reducida, con caché).
//
// El COLOR SELECTIVO (el cuentagotas; procesado.ganancia_colores, la misma cuenta): de cada
// color elegido se guardan el tono (H de HSV, 0..360°) y la croma (V - mínimo, 0..1) del punto
// tocado, medidos a la entrada del paso 4, la anchura del rango en grados y su saturación. Cada
// píxel entra con un peso = coseno alzado del tono (1 en el tono tocado, 0 a `anchura` grados) ×
// smoothstep de la croma (0 por debajo de 0,1 veces la croma tocada, 1 desde 1 vez; nunca por
// debajo de 2 y 8 niveles: el tono de un píxel casi gris es ruido y sin esto se teñía el cielo),
// y su saturación, ya multiplicada por la general, se multiplica además por m = 1 + (saturación
// - 1)·peso; al subir no se recorta en 1, se acerca con S' = S + (1 - S)·tanh((S·m - S) / (1 - S))
// (recortados, los rojos a tope quedaban planos). Con las estrellas aparte solo cambia el objeto;
// la capa de estrellas sigue con su propia saturación.
//
// El FRENO DE LA SATURACIÓN (procesado.frenar_saturacion, aj.freno_saturacion, de serie sí): la
// saturación ya multiplicada por la general, por encima de RODILLA, se acerca a TOPE sin llegar,
// S' = R + (T - R)·tanh((S - R) / (T - R)), y nunca baja de la de partida. Va antes del color selectivo.
//
// Los pasos 1, 2 y 5 son por tabla (256 entradas por canal); 3 y 4 píxel a píxel.
// Si se cambia algo aquí hay que cambiarlo también en procesado.py, y al revés.
//
//   const r = new Retoque(canvas);
//   await r.cargar(paquete)       {base: Blob, mascaras: Blob, firma: Blob, fondo: [r, g, b], estrellas?: Blob}
//   r.aplicar(ajustes, editorCurvas.tablas(), conFirma)   → pinta el lienzo; devuelve el histograma {r, g, b, l}
//   r.muestra(u, v, ajustes)      → {tono, croma} del punto (u, v) de la foto, para el cuentagotas
(function () {
    "use strict";

    const SATURACION_RODILLA = 0.45, SATURACION_TOPE = 0.80;      // procesado.SATURACION_RODILLA y SATURACION_TOPE

    async function decodificar(blob) {
        if (typeof createImageBitmap === "function") {
            try { return await createImageBitmap(blob); } catch (e) { /* al <img> */ }
        }
        return new Promise((ok, mal) => {
            const img = new Image();
            const url = URL.createObjectURL(blob);
            img.onload = () => { URL.revokeObjectURL(url); ok(img); };
            img.onerror = () => { URL.revokeObjectURL(url); mal(new Error("imagen")); };
            img.src = url;
        });
    }

    function pixeles(imagen, w, h) {
        const c = document.createElement("canvas");
        c.width = w; c.height = h;
        const ctx = c.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(imagen, 0, 0, w, h);
        return ctx.getImageData(0, 0, w, h);
    }

    // Catálogo de estrellas, 10 bytes por estrella (editor_fotos.empaquetar_catalogo: x·16, y·16 y
    // sigma·100 en uint16 little-endian, r, g, b ·255 y log2(A)·32 en uint8) → Float32Array(7·N) con los valores reales
    // procesado.beta_halo: el beta de Moffat del control «Halo de las estrellas», o 0 para la campana de Gauss
    function betaHalo(halo) {
        const h = Number(halo);
        const q = Math.min(1, Math.max(0, isFinite(h) ? h : 0.75)) / 1.5;      // procesado.HALO_ESTRELLAS, HALO_BETA_MIN
        return q < 0.02 ? 0 : 1 / q;
    }

    function leerCatalogo(buffer) {
        const v = new DataView(buffer), n = Math.floor(buffer.byteLength / 10), cat = new Float32Array(n * 7);
        for (let i = 0; i < n; i++) {
            const o = i * 10, k = i * 7;
            cat[k] = v.getUint16(o, true) / 16; cat[k + 1] = v.getUint16(o + 2, true) / 16; cat[k + 2] = v.getUint16(o + 4, true) / 100;
            cat[k + 3] = v.getUint8(o + 6) / 255; cat[k + 4] = v.getUint8(o + 7) / 255; cat[k + 5] = v.getUint8(o + 8) / 255;
            cat[k + 6] = Math.pow(2, v.getUint8(o + 9) / 32);
        }
        return cat;
    }

    // Colores del cuentagotas listos para el bucle (procesado.normalizar_colores y los límites de
    // la rampa de croma de procesado.peso_color): [{i, tono, anchura, k = saturación - 1, c0, inv}]
    function prepararColores(colores) {
        const lista = [];
        if (!Array.isArray(colores)) return lista;
        for (let i = 0; i < colores.length && lista.length < 4; i++) {           // procesado.MAX_COLORES
            const c = colores[i] || {};
            if (c.tono === null || c.tono === undefined || c.croma === null || c.croma === undefined) continue;
            const tono = Number(c.tono), croma = Number(c.croma), a = Number(c.anchura), s = Number(c.saturacion);
            if (!isFinite(tono) || !isFinite(croma)) continue;
            const cr = Math.min(1, Math.max(0, croma));
            const c0 = Math.max(0.1 * cr, 2 / 255), c1 = Math.max(cr, 8 / 255);          // procesado.RAMPA_CROMA y RAMPA_CROMA_MIN
            lista.push({ i, tono: ((tono % 360) + 360) % 360, anchura: Math.min(90, Math.max(15, isFinite(a) ? a : 45)),
                         k: Math.min(3, Math.max(0, isFinite(s) ? s : 1)) - 1, c0, inv: 1 / (c1 - c0) });
        }
        return lista;
    }

    // Tono H de HSV en grados (0..360), como cv2.COLOR_RGB2HSV en float; V = máximo, diff = V - mínimo > 0
    function tonoHSV(r, g, b, V, diff) {
        const H = V === r ? 60 * (g - b) / diff : V === g ? 120 + 60 * (b - r) / diff : 240 + 60 * (r - g) / diff;
        return H < 0 ? H + 360 : H;
    }

    // Peso 0..1 de un píxel de tono H y croma C en el rango del color c (procesado.peso_color)
    function pesoColor(H, C, c) {
        if (C <= c.c0) return 0;
        let d = Math.abs(H - c.tono);
        if (d > 180) d = 360 - d;
        if (d >= c.anchura) return 0;
        let t = (C - c.c0) * c.inv;
        if (t > 1) t = 1;
        return 0.5 * (1 + Math.cos(Math.PI * d / c.anchura)) * t * t * (3 - 2 * t);
    }

    class Retoque {
        constructor(canvas) {
            this.canvas = canvas;
            this.ctx = canvas.getContext("2d");
            this.base = null;         // ImageData de la base
            this.estrellas = null;    // Uint8ClampedArray (w·h) 0..255
            this.pequenas = null;
            this.capa = null;         // ImageData de la capa de estrellas (estrellas aparte) o null
            this.realce = null;       // Uint8ClampedArray (w·h) 0..255: el peso del realce del objeto, o null
            this.catalogo = null;     // Float32Array(7·N): x, y, sigma, r, g, b, A de cada estrella (leerCatalogo)
            this.reducida = null;     // {tamano, datos: Uint8ClampedArray (w·h·4)} la última capa reducida
            this.firma = null;        // ImageBitmap / Image con transparencia
            this.fondo = [0, 0, 0];
            this.salida = null;       // ImageData de trabajo
            this.ancho = 0; this.alto = 0;
        }

        async cargar(paquete) {
            const [imgBase, imgMasc, imgFirma, imgCapa, bufCatalogo, imgRealce] = await Promise.all([
                decodificar(paquete.base), decodificar(paquete.mascaras), paquete.firma ? decodificar(paquete.firma) : null,
                paquete.estrellas ? decodificar(paquete.estrellas) : null,
                paquete.catalogo ? paquete.catalogo.arrayBuffer() : null,
                paquete.realce ? decodificar(paquete.realce) : null]);
            const w = imgBase.width, h = imgBase.height;
            this.ancho = w; this.alto = h;
            this.base = pixeles(imgBase, w, h);
            // Máscaras: estrellas | pequeñas lado a lado, a media resolución; se estiran al tamaño de la base
            const mw = imgMasc.width / 2, mh = imgMasc.height;
            const c = document.createElement("canvas");
            c.width = w; c.height = h;
            const cx = c.getContext("2d", { willReadFrequently: true });
            cx.imageSmoothingEnabled = true;
            cx.drawImage(imgMasc, 0, 0, mw, mh, 0, 0, w, h);
            const e = cx.getImageData(0, 0, w, h).data;
            cx.drawImage(imgMasc, mw, 0, mw, mh, 0, 0, w, h);
            const p = cx.getImageData(0, 0, w, h).data;
            const n = w * h;
            this.estrellas = new Uint8ClampedArray(n);
            this.pequenas = new Uint8ClampedArray(n);
            for (let i = 0, j = 0; i < n; i++, j += 4) { this.estrellas[i] = e[j]; this.pequenas[i] = p[j]; }
            // El peso del realce llega a la mitad del lado: se estira igual que las máscaras
            this.realce = null;
            if (imgRealce) {
                cx.drawImage(imgRealce, 0, 0, imgRealce.width, imgRealce.height, 0, 0, w, h);
                const q = cx.getImageData(0, 0, w, h).data;
                this.realce = new Uint8ClampedArray(n);
                for (let i = 0, j = 0; i < n; i++, j += 4) this.realce[i] = q[j];
                if (imgRealce.close) imgRealce.close();
            }
            this.capa = imgCapa ? pixeles(imgCapa, w, h) : null;
            this.catalogo = bufCatalogo ? leerCatalogo(bufCatalogo) : null;
            this.reducida = null;
            this.firma = imgFirma;
            this.fondo = (paquete.fondo || [0, 0, 0]).map(Number);
            this.canvas.width = w; this.canvas.height = h;
            this.salida = this.ctx.createImageData(w, h);
            if (imgBase.close) imgBase.close();
            if (imgMasc.close) imgMasc.close();
            if (imgCapa && imgCapa.close) imgCapa.close();
        }

        get lista() { return !!this.base; }
        get conCapas() { return !!this.capa; }

        // Capa de estrellas con el tamaño 0..1 (procesado.reducir_estrellas): las estrellas del
        // catálogo pintadas como gaussianas, fundidas con la original entre el 100 y el 85 %
        _reducida(tamano, halo) {
            const beta = betaHalo(halo);
            if (this.reducida && this.reducida.tamano === tamano && this.reducida.beta === beta) return this.reducida.datos;
            const w = this.ancho, h = this.alto, n = w * h, cat = this.catalogo || new Float32Array(0);
            const pintada = new Float32Array(n * 3), Lout = new Float32Array(n);
            if (tamano > 0) {
                const apagado = tamano < 0.25 ? Math.pow(tamano / 0.25, 2) : 1;          // procesado.TAMANO_PICO
                const k50 = beta ? Math.sqrt(Math.pow(2, 1 / beta) - 1) : 1;
                for (let e = 0; e < cat.length; e += 7) {
                    const x = cat[e], y = cat[e + 1], s = cat[e + 2], r = cat[e + 3], g = cat[e + 4], b = cat[e + 5], A = cat[e + 6];
                    const P = Math.max(r, g, b);
                    if (P <= 0) continue;
                    const s2 = Math.sqrt((s * tamano) * (s * tamano) + 0.25);          // procesado.SIGMA_MINIMA = 0,5
                    const alfa = 1.1774 * s2 / k50, alfa2 = alfa * alfa;               // Moffat: la misma media altura
                    const R = beta ? Math.min(Math.ceil(alfa * Math.sqrt(Math.pow(Math.max(P * A * apagado * 510, 1), 1 / beta) - 1)), 120)   // procesado.HALO_RADIO_PINTADO
                                   : Math.ceil(3.5 * s2);
                    const xc = Math.round(x), yc = Math.round(y);
                    const x0 = Math.max(0, xc - R), x1 = Math.min(w, xc + R + 1), y0 = Math.max(0, yc - R), y1 = Math.min(h, yc + R + 1);
                    const dos = 2 * s2 * s2;
                    for (let yy = y0; yy < y1; yy++) {
                        const gy = Math.exp(-((yy - y) * (yy - y)) / dos), dy2 = (yy - y) * (yy - y);
                        for (let xx = x0; xx < x1; xx++) {
                            const k = beta ? A * apagado * Math.pow(1 + (dy2 + (xx - x) * (xx - x)) / alfa2, -beta)
                                           : A * apagado * gy * Math.exp(-((xx - x) * (xx - x)) / dos);   // sin recortar
                            const v = Math.min(P * k, 1);
                            const i = yy * w + xx;
                            if (v > Lout[i]) {
                                Lout[i] = v;
                                pintada[i * 3] = Math.min(k * r, 1); pintada[i * 3 + 1] = Math.min(k * g, 1); pintada[i * 3 + 2] = Math.min(k * b, 1);
                            }
                        }
                    }
                }
            }
            const a = Math.min(1, Math.max(0, (1 - tamano) / (1 - 0.85)));              // procesado.TAMANO_FUNDIDO
            const d = this.capa.data, datos = new Uint8ClampedArray(n * 4);
            for (let i = 0, j = 0; i < n; i++, j += 4) {
                datos[j] = Math.round(d[j] * (1 - a) + pintada[i * 3] * 255 * a);
                datos[j + 1] = Math.round(d[j + 1] * (1 - a) + pintada[i * 3 + 1] * 255 * a);
                datos[j + 2] = Math.round(d[j + 2] * (1 - a) + pintada[i * 3 + 2] * 255 * a);
                datos[j + 3] = 255;
            }
            this.reducida = { tamano, beta, datos };
            return datos;
        }

        // Tablas por canal de temperatura + brillo (pasos 1 y 2), en float 0..1.
        // fondo: el nivel del cielo alrededor del que gira la temperatura ([0, 0, 0] para la capa de estrellas)
        _tablasPrevias(aj, fondo) {
            const t = Math.min(1, Math.max(-1, Number(aj.temperatura) || 0));
            const b = Math.min(1, Math.max(-1, Number(aj.brillo) || 0));
            const gan = [1 + 0.3 * t, 1, 1 - 0.3 * t];
            const exp = Math.pow(2, -b);
            const tablas = [];
            for (let c = 0; c < 3; c++) {
                const tb = new Float32Array(256), f = fondo[c] || 0;
                for (let i = 0; i < 256; i++) {
                    let v = i / 255;
                    if (Math.abs(t) >= 1e-3) v = f + (v - f) * gan[c];
                    v = Math.min(1, Math.max(0, v));
                    if (Math.abs(b) >= 1e-3) v = Math.pow(v, exp);
                    tb[i] = v;
                }
                tablas.push(tb);
            }
            return tablas;
        }

        // El realce del objeto: {k: realce · ganancia (0 = sin realce), cielo: [r, g, b] tras el brillo}.
        // Solo con las estrellas aparte y el peso del servidor (procesado.ajustes_rapidos_capas)
        _realce(aj) {
            const r = Math.min(1, Math.max(0, Number(aj.realce) || 0));
            if (!(this.capa && this.realce) || r < 1e-3) return { k: 0, cielo: [0, 0, 0] };
            const b = Math.min(1, Math.max(-1, Number(aj.brillo) || 0));
            const exp = Math.pow(2, -b);
            const cielo = this.fondo.map(f => {
                const v = Math.min(1, Math.max(0, f || 0));
                return Math.abs(b) >= 1e-3 ? Math.pow(v, exp) : v;
            });
            return { k: r * 3, cielo };      // procesado.REALCE_GANANCIA
        }

        // Tablas finales de las curvas (paso 5), de 1024 entradas (índice = valor float × 1023) a
        // byte: la de los tres canales y después la del canal. Con 1024 entradas el redondeo a 8
        // bits se hace una sola vez, al final, y el resultado queda a ±1 nivel del servidor en float
        _tablasCurvas(curvas) {
            const salida = [];
            const rgb = curvas && curvas.rgb;
            for (const k of ["r", "g", "b"]) {
                const propia = curvas && curvas[k];
                const tb = new Uint8ClampedArray(1024);
                for (let i = 0; i < 1024; i++) {
                    let v = rgb ? rgb[i] : i / 1023;
                    if (propia) v = propia[Math.round(v * 1023)];
                    tb[i] = Math.round(v * 255);
                }
                salida.push(tb);
            }
            return salida;
        }

        // Las mismas tablas pero en float 0..1 (para las curvas propias de las estrellas, que van
        // antes de la pantalla y no se redondean a 8 bits ahí); null si las tres son la recta
        _tablasCurvasFloat(curvas) {
            if (!(curvas && (curvas.rgb || curvas.r || curvas.g || curvas.b))) return null;
            const salida = [];
            const rgb = curvas.rgb;
            for (const k of ["r", "g", "b"]) {
                const propia = curvas[k];
                const tb = new Float32Array(1024);
                for (let i = 0; i < 1024; i++) {
                    let v = rgb ? rgb[i] : i / 1023;
                    if (propia) v = propia[Math.round(v * 1023)];
                    tb[i] = v;
                }
                salida.push(tb);
            }
            return salida;
        }

        /**
         * Aplica los ajustes y pinta. aj: {temperatura, brillo, realce, scnr, scnr_estrellas, saturacion,
         * saturacion_estrellas, tamano_estrellas, colores: los del cuentagotas, ver_color: índice del
         * color cuya selección se enseña (lo que entra en su rango en color y el resto en gris; solo
         * en pantalla, no se guarda) o -1}; curvas: tablas de EditorCurvas.tablas() (o null);
         * conFirma: pintar la firma; curvasEstrellas: las tablas de las curvas propias de las
         * estrellas (estrellas aparte, o null). Devuelve el histograma {r, g, b, l} (Uint32Array(256))
         * de la imagen ANTES de las curvas, que es lo que el editor de curvas enseña de fondo.
         */
        aplicar(aj, curvas, conFirma, curvasEstrellas) {
            if (!this.base) return null;
            const src = this.base.data, dst = this.salida.data, n = this.ancho * this.alto;
            const previas = this._tablasPrevias(aj, this.fondo);
            const tR = previas[0], tG = previas[1], tB = previas[2];
            const scnr = Math.min(1, Math.max(0, Number(aj.scnr) || 0));
            const scnrEstrellas = aj.scnr_estrellas !== false;
            const sat = Number(aj.saturacion); const satG = isFinite(sat) ? sat : 1;
            const satE = aj.saturacion_estrellas === undefined || aj.saturacion_estrellas === null || !isFinite(Number(aj.saturacion_estrellas)) ? satG : Number(aj.saturacion_estrellas);
            const haySat = Math.abs(satG - 1) >= 1e-3 || Math.abs(satE - 1) >= 1e-3;
            const freno = aj.freno_saturacion !== false, huecoFreno = SATURACION_TOPE - SATURACION_RODILLA;
            // Color selectivo: los colores que cambian algo, el que se enseña y la croma desde la que hay que mirar el tono
            const todos = prepararColores(aj.colores);
            const sel = todos.filter(c => Math.abs(c.k) >= 1e-3), nSel = sel.length;
            const ver = todos.find(c => c.i === aj.ver_color) || null;
            const hayColores = nSel > 0 || !!ver;
            let cMin = 2;
            for (const c of sel) if (c.c0 < cMin) cMin = c.c0;
            if (ver && ver.c0 < cMin) cMin = ver.c0;
            const cR = this._tablasCurvas(curvas), hayCurvas = !!(curvas && (curvas.rgb || curvas.r || curvas.g || curvas.b));
            const cE = this.capa ? this._tablasCurvasFloat(curvasEstrellas) : null;
            const hR = new Uint32Array(256), hG = new Uint32Array(256), hB = new Uint32Array(256), hL = new Uint32Array(256);
            const est = this.estrellas, peq = this.pequenas;
            const rl = this._realce(aj), kRealce = rl.k, sR = rl.cielo[0], sG = rl.cielo[1], sB = rl.cielo[2], pesoR = this.realce;
            // Estrellas aparte: la capa con sus propias tablas (temperatura sobre negro) y el tamaño
            let capa = this.capa ? this.capa.data : null;
            let cRt = null, cGt = null, cBt = null;
            if (capa) {
                const tc = this._tablasPrevias(aj, [0, 0, 0]);
                cRt = tc[0]; cGt = tc[1]; cBt = tc[2];
                const t = Number(aj.tamano_estrellas);
                const tamano = isFinite(t) ? Math.min(100, Math.max(0, t)) / 100 : 1;
                if (tamano < 1) capa = this._reducida(tamano, aj.halo_estrellas);      // el tamaño va antes que el color, como en el servidor
            }
            // Saturación en HSV (V y H fijos), sin crear arrays por píxel: deja el resultado en `rgb3`.
            // mult: lo que multiplica además el color selectivo (1 = nada)
            const rgb3 = new Float32Array(3);
            const saturar = (r, g, b, gan, mult) => {
                const V = r > g ? (r > b ? r : b) : (g > b ? g : b);
                const mn = r < g ? (r < b ? r : b) : (g < b ? g : b);
                if (V <= 0 || V <= mn) { rgb3[0] = r; rgb3[1] = g; rgb3[2] = b; return; }
                const S = (V - mn) / V;
                let S1 = gan * S;
                if (S1 > 1) S1 = 1;       // la saturación no pasa de 1 (como el clip del servidor)
                if (freno && S1 > SATURACION_RODILLA) {      // procesado.frenar_saturacion
                    const frenada = SATURACION_RODILLA + huecoFreno * Math.tanh((S1 - SATURACION_RODILLA) / huecoFreno);
                    const piso = S < S1 ? S : S1;
                    S1 = frenada > piso ? frenada : piso;
                }
                if (mult !== 1) {
                    // Color selectivo, sobre la saturación ya multiplicada por la general: al subir
                    // se acerca a 1 sin recortarse (procesado.saturar)
                    const buscada = S1 * mult;
                    if (buscada > S1) { const hueco = 1 - S1; S1 = hueco > 1e-6 ? S1 + hueco * Math.tanh((buscada - S1) / hueco) : 1; }
                    else S1 = buscada;
                }
                gan = S1 / S;
                rgb3[0] = V - gan * (V - r); rgb3[1] = V - gan * (V - g); rgb3[2] = V - gan * (V - b);
            };
            for (let i = 0, j = 0; i < n; i++, j += 4) {
                let r = tR[src[j]], g = tG[src[j + 1]], b = tB[src[j + 2]];
                if (kRealce > 0 && pesoR[i] > 0) {      // realce del objeto (procesado.realzar)
                    const dr = r - sR, dg = g - sG, db = b - sB;
                    let D = dr > dg ? (dr > db ? dr : db) : (dg > db ? dg : db);
                    D = D > 0 ? D / 0.10 : 0;                                  // procesado.REALCE_BRILLO
                    const gan = 1 + kRealce * (pesoR[i] / 255) / (1 + D * D);
                    r = sR + dr * gan; g = sG + dg * gan; b = sB + db * gan;
                    r = r < 0 ? 0 : r > 1 ? 1 : r; g = g < 0 ? 0 : g > 1 ? 1 : g; b = b < 0 ? 0 : b > 1 ? 1 : b;
                }
                if (scnr > 0) {
                    let exceso = g - (r + b) / 2;
                    if (exceso > 0) {
                        if (!scnrEstrellas && !capa) exceso *= 1 - est[i] / 255;
                        g -= scnr * exceso;
                        if (g < 0) g = 0;
                    }
                }
                let pesoVer = 0;
                if (haySat || hayColores) {
                    // Sin capas, la saturación de las estrellas va por la máscara de las pequeñas; con
                    // capas el objeto lleva la general y la capa la suya
                    const pe = capa ? 0 : peq[i] / 255;
                    const gan = satG * (1 - pe) + satE * pe;
                    let mult = 1;
                    if (hayColores) {      // el color selectivo multiplica la saturación de los píxeles de su rango
                        const V = r > g ? (r > b ? r : b) : (g > b ? g : b);
                        const C = V - (r < g ? (r < b ? r : b) : (g < b ? g : b));
                        if (C > cMin) {
                            const H = tonoHSV(r, g, b, V, C);
                            for (let q = 0; q < nSel; q++) mult *= 1 + sel[q].k * pesoColor(H, C, sel[q]);
                            if (ver) pesoVer = pesoColor(H, C, ver);
                        }
                    }
                    saturar(r, g, b, gan, mult); r = rgb3[0]; g = rgb3[1]; b = rgb3[2];
                }
                if (capa) {
                    let er = cRt[capa[j]], eg = cGt[capa[j + 1]], eb = cBt[capa[j + 2]];
                    if (scnr > 0 && scnrEstrellas) {
                        const exceso = eg - (er + eb) / 2;
                        if (exceso > 0) { eg -= scnr * exceso; if (eg < 0) eg = 0; }
                    }
                    if (Math.abs(satE - 1) >= 1e-3) { saturar(er, eg, eb, satE, 1); er = rgb3[0]; eg = rgb3[1]; eb = rgb3[2]; }
                    if (cE) {      // curvas propias de las estrellas (procesado.ajustes_rapidos_capas: curvas_estrellas)
                        er = cE[0][Math.round(Math.min(1, Math.max(0, er)) * 1023)];
                        eg = cE[1][Math.round(Math.min(1, Math.max(0, eg)) * 1023)];
                        eb = cE[2][Math.round(Math.min(1, Math.max(0, eb)) * 1023)];
                    }
                    // Pantalla: 1 - (1 - objeto)(1 - estrellas)
                    r = 1 - (1 - r) * (1 - er); g = 1 - (1 - g) * (1 - eg); b = 1 - (1 - b) * (1 - eb);
                }
                r = r < 0 ? 0 : r > 1 ? 1 : r; g = g < 0 ? 0 : g > 1 ? 1 : g; b = b < 0 ? 0 : b > 1 ? 1 : b;
                let r8 = Math.round(r * 255), g8 = Math.round(g * 255), b8 = Math.round(b * 255);
                hR[r8]++; hG[g8]++; hB[b8]++; hL[(r8 + g8 + b8) / 3 | 0]++;
                if (hayCurvas) { r8 = cR[0][Math.round(r * 1023)]; g8 = cR[1][Math.round(g * 1023)]; b8 = cR[2][Math.round(b * 1023)]; }
                if (ver) {      // «Ver la selección»: fuera del rango, gris y más apagado
                    const gris = (r8 + g8 + b8) * 0.2;
                    r8 = gris + pesoVer * (r8 - gris); g8 = gris + pesoVer * (g8 - gris); b8 = gris + pesoVer * (b8 - gris);
                }
                dst[j] = r8; dst[j + 1] = g8; dst[j + 2] = b8; dst[j + 3] = 255;
            }
            this.ctx.putImageData(this.salida, 0, 0);
            if (conFirma && this.firma) this.ctx.drawImage(this.firma, 0, 0, this.ancho, this.alto);
            return { r: hR, g: hG, b: hB, l: hL };
        }

        /**
         * El cuentagotas: el color de la foto en el punto (u, v) (fracciones 0..1 del ancho y del
         * alto del lienzo) tal como entra en la saturación, es decir, la base con la temperatura,
         * el brillo, el realce del objeto y el SCNR de `aj` (los mismos pasos que aplicar). Se toma la mediana por canal
         * de un disco de ~6 px de radio (a 1200 px), para que una estrella o un píxel de ruido
         * bajo el dedo no cuenten. Devuelve {tono (0..360), croma (0..1)} o null sin base.
         */
        muestra(u, v, aj) {
            if (!this.base) return null;
            const w = this.ancho, h = this.alto, src = this.base.data, est = this.estrellas;
            const previas = this._tablasPrevias(aj, this.fondo);
            const tR = previas[0], tG = previas[1], tB = previas[2];
            const scnr = Math.min(1, Math.max(0, Number(aj.scnr) || 0));
            const scnrEstrellas = aj.scnr_estrellas !== false;
            const rl = this._realce(aj), kRealce = rl.k, sR = rl.cielo[0], sG = rl.cielo[1], sB = rl.cielo[2], pesoR = this.realce;
            const R = Math.max(3, Math.round(Math.max(w, h) / 200));
            const xc = Math.min(w - 1, Math.max(0, Math.floor(u * w))), yc = Math.min(h - 1, Math.max(0, Math.floor(v * h)));
            const rs = [], gs = [], bs = [];
            for (let yy = Math.max(0, yc - R); yy <= Math.min(h - 1, yc + R); yy++) {
                for (let xx = Math.max(0, xc - R); xx <= Math.min(w - 1, xc + R); xx++) {
                    if ((xx - xc) * (xx - xc) + (yy - yc) * (yy - yc) > R * R) continue;
                    const i = yy * w + xx, j = i * 4;
                    let r = tR[src[j]], b = tB[src[j + 2]];
                    let g = tG[src[j + 1]];
                    if (kRealce > 0 && pesoR[i] > 0) {
                        const dr = r - sR, dg = g - sG, db = b - sB;
                        let D = dr > dg ? (dr > db ? dr : db) : (dg > db ? dg : db);
                        D = D > 0 ? D / 0.10 : 0;
                        const gan = 1 + kRealce * (pesoR[i] / 255) / (1 + D * D);
                        r = Math.min(1, Math.max(0, sR + dr * gan)); g = Math.min(1, Math.max(0, sG + dg * gan)); b = Math.min(1, Math.max(0, sB + db * gan));
                    }
                    if (scnr > 0) {
                        let exceso = g - (r + b) / 2;
                        if (exceso > 0) {
                            if (!scnrEstrellas && !this.capa) exceso *= 1 - est[i] / 255;
                            g = Math.max(0, g - scnr * exceso);
                        }
                    }
                    rs.push(r); gs.push(g); bs.push(b);
                }
            }
            const mediana = a => { a.sort((x, y) => x - y); const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
            const r = mediana(rs), g = mediana(gs), b = mediana(bs);
            const V = Math.max(r, g, b), croma = V - Math.min(r, g, b);
            return { tono: croma > 0 ? tonoHSV(r, g, b, V, croma) : 0, croma };
        }
    }

    window.Retoque = Retoque;
})();
