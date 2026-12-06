// Ingreso: botón «Mostrar» de la contraseña y cambio de foto del campus cada 6 segundos.
(function () {
    'use strict';

    document.querySelectorAll('[data-password-toggle]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var campo = document.getElementById(boton.getAttribute('aria-controls'));
            var mostrar = campo.type === 'password';
            campo.type = mostrar ? 'text' : 'password';
            boton.textContent = mostrar ? 'Ocultar' : 'Mostrar';
            boton.setAttribute('aria-pressed', String(mostrar));
        });
    });

    var fotos = document.querySelectorAll('.acceso .portada .foto');
    var quieto = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (fotos.length < 2 || quieto) return;
    var actual = 0;
    setInterval(function () {
        fotos[actual].classList.remove('visible');
        actual = (actual + 1) % fotos.length;
        fotos[actual].classList.add('visible');
    }, 6000);
})();
