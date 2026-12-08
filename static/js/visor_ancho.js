// Visor de los editores en pantalla grande (.ancho-completo, ver scopepower.css): apunta en cada
// imagen y lienzo del visor su proporción (--aspecto = ancho / alto) para que el CSS lo dibuje tan
// grande como quepa a lo ancho de la columna y a lo alto de la pantalla, sin deformarlo ni dejarlo
// en su tamaño natural (la vista previa mide 1200 px y en un monitor grande quedaría pequeña).
// La caja sigue siendo la foto, así que los toques sobre ella caen donde se toca.
(function () {
    function apuntar(el) {
        const w = el.naturalWidth || el.width, h = el.naturalHeight || el.height;
        if (w > 0 && h > 0) el.style.setProperty("--aspecto", (w / h).toFixed(5));
    }
    document.querySelectorAll(".ancho-completo .visor img, .ancho-completo .visor canvas").forEach(el => {
        apuntar(el);
        if (el.tagName === "IMG") el.addEventListener("load", () => apuntar(el));
        else new MutationObserver(() => apuntar(el)).observe(el, { attributes: true, attributeFilter: ["width", "height"] });
    });
})();
