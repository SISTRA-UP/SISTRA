/* Campos coherentes (pedido del cliente, 2/12/2026): mientras se escribe, cada
   campo marcado solo deja lo que tiene sentido. El servidor valida lo mismo.
   data-solo="digitos": solo números (cédula).
   data-solo="nombre": letras, espacios, apóstrofo, guion y punto. */
(() => {
    const filtros = {
        digitos: /[^0-9]/g,
        nombre: /[^\p{L}\s'.\-]/gu,
    };
    document.addEventListener('input', evento => {
        const campo = evento.target;
        const filtro = filtros[campo.dataset ? campo.dataset.solo : ''];
        if (!filtro) return;
        const limpio = campo.value.replace(filtro, '');
        if (limpio !== campo.value) {
            const posicion = Math.max(0, campo.selectionStart - (campo.value.length - limpio.length));
            campo.value = limpio;
            campo.setSelectionRange(posicion, posicion);
        }
    });
})();
