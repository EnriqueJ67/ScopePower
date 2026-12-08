// Zoom del visor de los editores de fotos: acercar una zona para verla mejor.
//
// - Rueda del ratón: acerca o aleja hacia donde está el puntero.
// - Arrastrar (ratón o un dedo) con la foto acercada: mueve la zona que se ve.
// - Pellizco con dos dedos (tablet): acerca o aleja.
// - Doble clic o doble toque: de ajustada a ×3 en ese punto, y vuelta.
// - Botones − / + / ajustar arriba a la derecha del visor.
//
// El mismo zoom vale para todas las imágenes y lienzos del visor (Original, Anterior,
// Reprocesada): al cambiar de vista se compara la misma zona. Se hace con transform
// sobre cada uno, en fracciones de su propio tamaño, así que no hace falta medirlos ni
// los ocultos se quedan atrás. getBoundingClientRect devuelve la caja transformada, de
// modo que los toques sobre la foto (cuentagotas, centro del encuadre) siguen cayendo
// en el punto de la foto que se toca. Un arrastre no cuenta como toque.
(function () {
    const MAX = 8, DOBLE = 3;

    function iniciar(visor) {
        const medios = () => visor.querySelectorAll("img, canvas");
        let s = 1, cx = 0.5, cy = 0.5;       // aumento y centro de la zona vista (fracciones de la foto)

        // Botones
        const barra = document.createElement("div");
        barra.className = "visor-zoom";
        barra.innerHTML =
            '<button type="button" data-z="menos" title="' + _("Alejar") + '">−</button>' +
            '<span class="visor-zoom-valor">×1</span>' +
            '<button type="button" data-z="mas" title="' + _("Acercar (también con la rueda del ratón o pellizcando)") + '">+</button>' +
            '<button type="button" data-z="ajustar" title="' + _("Ver la foto entera") + '"><svg><use href="#i-pantalla-salir"/></svg></button>';
        visor.appendChild(barra);
        const valor = barra.querySelector(".visor-zoom-valor");
        barra.addEventListener("click", ev => {
            const b = ev.target.closest("button");
            ev.stopPropagation();
            if (!b) return;
            if (b.dataset.z === "mas") zoomEn(s * 1.5, null);
            else if (b.dataset.z === "menos") zoomEn(s / 1.5, null);
            else zoomEn(1, null);
        });
        barra.addEventListener("pointerdown", ev => ev.stopPropagation());
        barra.addEventListener("dblclick", ev => ev.stopPropagation());

        function limitar() {
            s = Math.min(MAX, Math.max(1, s));
            const m = 0.5 / s;
            cx = Math.min(1 - m, Math.max(m, cx));
            cy = Math.min(1 - m, Math.max(m, cy));
        }
        function aplicar() {
            limitar();
            const t = s <= 1.0001 ? "" :
                "translate(" + ((0.5 - s * cx) * 100).toFixed(3) + "%, " + ((0.5 - s * cy) * 100).toFixed(3) + "%) scale(" + s.toFixed(4) + ")";
            medios().forEach(el => { el.style.transformOrigin = "0 0"; el.style.transform = t; });
            visor.classList.toggle("visor-acercado", s > 1.0001);
            valor.textContent = "×" + (s < 10 ? s.toFixed(1).replace(/\.0$/, "") : Math.round(s)).toString().replace(".", ",");
        }
        // El medio que se ve ahora (el que no está oculto)
        function visible() {
            for (const el of medios()) if (el.offsetParent !== null && el.style.display !== "none") return el;
            return null;
        }
        // Punto de la foto (fracciones) bajo unas coordenadas de pantalla, y su posición en la caja sin zoom
        function punto(x, y) {
            const el = visible();
            if (!el) return null;
            const r = el.getBoundingClientRect();
            const u = (x - r.left) / r.width, v = (y - r.top) / r.height;
            return { u, v, a: 0.5 + (u - cx) * s, b: 0.5 + (v - cy) * s };
        }
        // Nuevo aumento manteniendo quieto el punto de pantalla (x, y); sin punto, alrededor del centro
        function zoomEn(nuevo, p) {
            nuevo = Math.min(MAX, Math.max(1, nuevo));
            if (p) { cx = p.u - (p.a - 0.5) / nuevo; cy = p.v - (p.b - 0.5) / nuevo; }
            s = nuevo;
            aplicar();
        }

        visor.addEventListener("wheel", ev => {
            const p = punto(ev.clientX, ev.clientY);
            if (!p) return;
            ev.preventDefault();
            zoomEn(s * Math.exp(-ev.deltaY * (ev.deltaMode === 1 ? 0.05 : 0.0015)), p);
        }, { passive: false });

        visor.addEventListener("dblclick", ev => {
            if (visor.classList.contains("visor-toque")) return;      // ahí cada toque es una elección
            const p = punto(ev.clientX, ev.clientY);
            if (!p) return;
            ev.preventDefault();
            zoomEn(s > 1.0001 ? 1 : DOBLE, p);
        });

        // Arrastre y pellizco con pointer events
        const punteros = new Map();
        let movido = false, pellizco = null, ultimoToque = 0;
        visor.addEventListener("pointerdown", ev => {
            if (ev.button !== 0 && ev.pointerType === "mouse") return;
            punteros.set(ev.pointerId, { x: ev.clientX, y: ev.clientY, x0: ev.clientX, y0: ev.clientY });
            if (punteros.size === 1) movido = false;
            if (punteros.size === 2) {
                const [a, b] = [...punteros.values()];
                pellizco = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, s };
            }
            if (s > 1.0001 || punteros.size === 2) visor.setPointerCapture(ev.pointerId);
        });
        visor.addEventListener("pointermove", ev => {
            const q = punteros.get(ev.pointerId);
            if (!q) return;
            const dx = ev.clientX - q.x, dy = ev.clientY - q.y;
            q.x = ev.clientX; q.y = ev.clientY;
            if (Math.hypot(q.x - q.x0, q.y - q.y0) > 5) movido = true;
            if (punteros.size === 2 && pellizco) {
                const [a, b] = [...punteros.values()];
                const p = punto((a.x + b.x) / 2, (a.y + b.y) / 2);
                if (p) zoomEn(pellizco.s * Math.hypot(a.x - b.x, a.y - b.y) / pellizco.d, p);
                return;
            }
            if (s <= 1.0001) return;
            const el = visible();
            if (!el) return;
            const r = el.getBoundingClientRect();      // ya con el zoom: un píxel de pantalla = 1/r.width de la foto
            cx -= dx / r.width; cy -= dy / r.height;
            aplicar();
            visor.classList.add("visor-moviendo");
        });
        function soltar(ev) {
            if (!punteros.delete(ev.pointerId)) return;
            if (punteros.size < 2) pellizco = null;
            if (punteros.size === 0) visor.classList.remove("visor-moviendo");
            // Doble toque con el dedo (el dblclick no llega en todas las tablets)
            if (ev.type === "pointerup" && ev.pointerType === "touch" && !movido && punteros.size === 0
                && !visor.classList.contains("visor-toque")) {
                const ahora = performance.now();
                if (ahora - ultimoToque < 320) {
                    const p = punto(ev.clientX, ev.clientY);
                    if (p) zoomEn(s > 1.0001 ? 1 : DOBLE, p);
                    ultimoToque = 0;
                } else ultimoToque = ahora;
            }
        }
        visor.addEventListener("pointerup", soltar);
        visor.addEventListener("pointercancel", soltar);
        // Un arrastre o un pellizco no es un toque sobre la foto (cuentagotas, centro del encuadre)
        visor.addEventListener("click", ev => {
            if (movido) { ev.stopPropagation(); ev.preventDefault(); movido = false; }
        }, true);

        aplicar();
        return { ajustar: () => zoomEn(1, null) };
    }

    window.VisorZoom = { iniciar };
    document.querySelectorAll(".visor[data-zoom]").forEach(v => { v.visorZoom = iniciar(v); });
})();
