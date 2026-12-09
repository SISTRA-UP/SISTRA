/* Observaciones del Director por campo (pedido del cliente, 2/12/2026).
   Al marcar un campo se abre su caja de observación; cada cambio avisa con el
   evento «obs-campos-cambio» para que la ventana recalcule su botón Confirmar. */
(() => {
    if (window.obsCampos) return;
    const MINIMO = 10;

    function avisar(raiz) {
        raiz.dispatchEvent(new CustomEvent('obs-campos-cambio', { bubbles: true }));
    }

    function pintar(campo) {
        const marcado = campo.querySelector('input[type="checkbox"]').checked;
        const caja = campo.querySelector('[data-obs-caja]');
        const texto = caja.querySelector('textarea');
        campo.classList.toggle('marcado', marcado);
        caja.hidden = !marcado;
        texto.disabled = !marcado;
        texto.required = marcado;
        campo.querySelector('[data-obs-n]').textContent = texto.value.length;
    }

    document.addEventListener('change', evento => {
        const campo = evento.target.closest('[data-obs-campo]');
        if (!campo || evento.target.type !== 'checkbox') return;
        pintar(campo);
        if (evento.target.checked) campo.querySelector('textarea').focus();
        avisar(campo.closest('[data-obs-campos]'));
    });

    document.addEventListener('input', evento => {
        const campo = evento.target.closest('[data-obs-campo]');
        if (!campo || evento.target.tagName !== 'TEXTAREA') return;
        campo.querySelector('[data-obs-n]').textContent = evento.target.value.length;
        avisar(campo.closest('[data-obs-campos]'));
    });

    window.obsCampos = {
        /* Muestra u oculta el bloque; al ocultarlo no se envía nada. */
        mostrar(raiz, visible) {
            raiz.hidden = !visible;
            raiz.querySelectorAll('[data-obs-campo]').forEach(campo => {
                const casilla = campo.querySelector('input[type="checkbox"]');
                casilla.disabled = !visible;
                if (!visible) casilla.checked = false;
                pintar(campo);
            });
        },
        reiniciar(raiz) {
            raiz.querySelectorAll('[data-obs-campo]').forEach(campo => {
                campo.querySelector('input[type="checkbox"]').checked = false;
                campo.querySelector('textarea').value = '';
                campo.querySelector('[data-obs-valor]').textContent = '';
                pintar(campo);
            });
        },
        /* valores: {clave: texto} para mostrar lo que escribió el estudiante. */
        valores(raiz, valores) {
            raiz.querySelectorAll('[data-obs-campo]').forEach(campo => {
                const valor = valores[campo.dataset.obsCampo];
                campo.querySelector('[data-obs-valor]').textContent = valor && valor !== '—' ? valor : '';
            });
        },
        marcados(raiz) {
            return raiz.hidden ? 0 : raiz.querySelectorAll('input[type="checkbox"]:checked').length;
        },
        /* '' si todo está bien; si no, el primer problema en palabras. */
        mensaje(raiz) {
            if (raiz.hidden) return '';
            for (const campo of raiz.querySelectorAll('[data-obs-campo]')) {
                if (!campo.querySelector('input[type="checkbox"]').checked) continue;
                const largo = campo.querySelector('textarea').value.trim().length;
                if (largo < MINIMO) {
                    const nombre = campo.querySelector('.obs-campo-cabeza span').textContent.trim();
                    return `La observación del campo ${nombre} debe tener al menos ${MINIMO} caracteres.`;
                }
            }
            return '';
        },
    };
})();
