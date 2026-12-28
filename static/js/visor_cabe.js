// static/js/visor_cabe.js
//
// La foto de Cámara y de Apilado, entera en la pantalla sin bajar la página (tablet apaisada y portátil).
//
// Con el sensor cuadrado, una foto a todo el ancho de su columna es más alta que la tablet y su parte
// de abajo, con el pad o el botón de guardar, quedaba fuera. Aquí se calcula el ancho con el que la foto
// (.visor-cabe) y lo que lleva debajo marcado con data-bajo-visor caben en el alto que queda, y se deja en
// --visor-ancho; el CSS solo lo usa en pantalla apaisada (scopepower.css). Se estrecha la caja entera y no
// la imagen, así que lo que va encima (puntero, pad, anotaciones) sigue coincidiendo con la foto.

(function () {
    "use strict";
    const visor = document.querySelector(".visor-cabe");
    const img = visor && visor.querySelector("img");
    if (!img) return;
    const columna = visor.parentElement;
    const MINIMO = 300;      // px de alto: con menos, la foto no sirve para nada y es mejor bajar la página
    let pedido = false;

    function medir() {
        pedido = false;
        const w = img.naturalWidth, h = img.naturalHeight;
        if (!w || !h) return;
        let debajo = 0;
        const hueco = parseFloat(getComputedStyle(columna).rowGap) || 0;
        columna.querySelectorAll(":scope > [data-bajo-visor]").forEach(e => { if (e.offsetHeight) debajo += e.offsetHeight + hueco; });
        // Dónde empieza la foto con la página arriba del todo. La columna de Cámara es sticky: se mide su
        // rejilla (que no se mueve) y lo que la foto baja dentro de ella
        let arriba = 0;
        for (let e = visor; e; e = e.offsetParent) arriba += e.offsetTop;
        if (getComputedStyle(columna).position === "sticky") {
            const cabecera = columna.previousElementSibling;
            if (cabecera) arriba = cabecera.getBoundingClientRect().bottom + window.scrollY
                                   + (parseFloat(getComputedStyle(columna.parentElement).rowGap) || 0);
        }
        const alto = Math.max(MINIMO, window.innerHeight - arriba - debajo - 14);
        // En la rejilla, no en la caja: la hereda la foto y la usa Apilado para el ancho de su columna
        columna.parentElement.style.setProperty("--visor-ancho", Math.floor(alto * w / h) + "px");
    }
    function pedir() { if (!pedido) { pedido = true; requestAnimationFrame(medir); } }

    img.addEventListener("load", pedir);
    window.addEventListener("resize", pedir);
    window.addEventListener("load", pedir);
    // Los avisos de encima (empezar, darks, reenfocar) y los botones de debajo aparecen y desaparecen
    if (typeof ResizeObserver !== "undefined") {
        const vigia = new ResizeObserver(pedir);
        Array.from(columna.children).forEach(e => { if (e !== visor) vigia.observe(e); });
        if (columna.previousElementSibling) vigia.observe(columna.previousElementSibling);
    }
    pedir();
})();
