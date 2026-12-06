/*
 * Búsqueda en vivo (decisión D9 del PO).
 *
 * Todo <form method="get" data-busqueda-en-vivo> se envía solo:
 *  - al escribir en un campo de texto, después de 400 ms sin teclear;
 *  - al cambiar un <select> o una fecha, de una vez.
 * Al volver a cargar, el cursor queda al final del campo donde se escribía.
 * Con los campos vacíos el servidor devuelve todo, igual que «Limpiar».
 */
(function () {
    'use strict';

    var ESPERA_MS = 400;
    var CLAVE_FOCO = 'sistra.busqueda-en-vivo.campo';
    var TIPOS_DE_TEXTO = ['text', 'search', 'number', 'email', 'tel'];

    function enviar(formulario, campo) {
        try {
            sessionStorage.setItem(CLAVE_FOCO, campo && campo.name ? campo.name : '');
        } catch (e) { /* sin almacenamiento: solo se pierde el foco */ }
        // requestSubmit dispara el evento submit, así los indicadores de carga de cada pantalla siguen funcionando.
        if (typeof formulario.requestSubmit === 'function') {
            formulario.requestSubmit();
        } else {
            formulario.submit();
        }
    }

    function devolverFoco(formulario) {
        var nombre = null;
        try {
            nombre = sessionStorage.getItem(CLAVE_FOCO);
            sessionStorage.removeItem(CLAVE_FOCO);
        } catch (e) { return; }
        if (!nombre) return;
        var campo = formulario.elements.namedItem(nombre);
        if (!campo || typeof campo.focus !== 'function') return;
        campo.focus();
        // setSelectionRange solo existe en texto, búsqueda y teléfono; en número o correo lanza error.
        if (['text', 'search', 'tel'].indexOf(campo.type) !== -1) {
            var fin = campo.value.length;
            campo.setSelectionRange(fin, fin);
        }
    }

    function preparar(formulario) {
        var temporizador = null;
        Array.prototype.forEach.call(formulario.elements, function (campo) {
            if (campo.tagName === 'SELECT' || campo.type === 'date') {
                campo.addEventListener('change', function () { enviar(formulario, campo); });
                return;
            }
            if (campo.tagName === 'INPUT' && TIPOS_DE_TEXTO.indexOf(campo.type) !== -1) {
                var ultimoEnviado = campo.value.trim();
                campo.addEventListener('input', function () {
                    clearTimeout(temporizador);
                    temporizador = setTimeout(function () {
                        if (campo.value.trim() === ultimoEnviado) return;
                        ultimoEnviado = campo.value.trim();
                        enviar(formulario, campo);
                    }, ESPERA_MS);
                });
            }
        });
        devolverFoco(formulario);
    }

    function iniciar() {
        document.querySelectorAll('form[data-busqueda-en-vivo]').forEach(function (formulario) {
            if ((formulario.getAttribute('method') || 'get').toLowerCase() === 'get') preparar(formulario);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', iniciar);
    } else {
        iniciar();
    }
})();
