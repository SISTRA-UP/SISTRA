"""SISTRA-UP instalable en el celular (pedido del PO, 6/12/2026)."""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.usuarios.models import Rol


class AppInstalable(TestCase):

    def test_el_manifiesto_trae_nombre_iconos_y_color(self):
        respuesta = self.client.get(reverse('dashboard:manifiesto'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta['Content-Type'], 'application/manifest+json')
        datos = json.loads(respuesta.content)
        self.assertEqual(datos['name'], 'SISTRA-UP')
        self.assertEqual(datos['short_name'], 'SISTRA-UP')
        self.assertEqual(datos['display'], 'standalone')
        self.assertEqual(datos['start_url'], '/')
        tamanos = {icono['sizes'] for icono in datos['icons']}
        self.assertEqual(tamanos, {'192x192', '512x512'})

    def test_el_service_worker_cubre_todo_el_sitio_y_no_se_guarda_en_cache(self):
        respuesta = self.client.get(reverse('dashboard:service_worker'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta['Content-Type'].startswith('application/javascript'))
        self.assertEqual(respuesta['Service-Worker-Allowed'], '/')
        self.assertIn('no-store', respuesta['Cache-Control'])
        contenido = respuesta.content.decode()
        self.assertIn('Sin conexión', contenido)
        # No guarda pantallas ni datos en el teléfono.
        self.assertNotIn('caches.', contenido)

    def test_las_paginas_enlazan_el_manifiesto(self):
        respuesta = self.client.get(reverse('usuarios:login'))
        self.assertContains(respuesta, f'<link rel="manifest" href="{reverse("dashboard:manifiesto")}">', html=False)
        self.assertContains(respuesta, 'apple-mobile-web-app-title" content="SISTRA-UP"')

    def test_con_contrasena_temporal_no_se_redirigen(self):
        # El navegador pide estos archivos solo; si se redirigieran al cambio de
        # contraseña, la app instalable dejaría de funcionar.
        usuario = get_user_model().objects.create_user(
            correo_institucional='temporal@unipamplona.edu.co', password='ClaveDePrueba123',
            nombre='Con Temporal', cedula='1234567', nombre_usuario='temporal',
            rol=Rol.objects.get_or_create(nombre='Director')[0], requiere_cambio_contrasena=True,
        )
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse('dashboard:manifiesto')).status_code, 200)
        self.assertEqual(self.client.get(reverse('dashboard:service_worker')).status_code, 200)

    def test_el_login_trae_la_ayuda_para_iphone_escondida(self):
        # Sale solo en iPhone, por JavaScript; en el HTML llega escondida.
        respuesta = self.client.get(reverse('usuarios:login'))
        self.assertContains(respuesta, 'id="ayudaIphone" role="note" hidden')
        self.assertContains(respuesta, 'Agregar a inicio')
