"""Rutas de la app dashboard (SISTRA-14)."""

from django.urls import path

from .views import app_instalable, dashboard

app_name = 'dashboard'

urlpatterns = [
    # SISTRA-14 · Dashboard
    path('', dashboard.inicio, name='inicio'),
    path('estudiante/', dashboard.dashboard_estudiante, name='estudiante'),
    path('director/', dashboard.dashboard_director, name='director'),
    path('administrador/', dashboard.dashboard_administrador, name='administrador'),
    path(
        'notificaciones/<int:id_notificacion>/abrir/',
        dashboard.abrir_notificacion,
        name='abrir_notificacion',
    ),
    path(
        'notificaciones/<int:id_notificacion>/borrar/',
        dashboard.borrar_notificacion,
        name='borrar_notificacion',
    ),
    path('notificaciones/borrar/', dashboard.borrar_notificaciones, name='borrar_notificaciones'),
    path('notificaciones/campana/', dashboard.campana, name='campana'),
    # App instalable en el celular (PO, 6/12/2026): van en la raíz para que el
    # service worker cubra todo el sitio.
    path('manifest.webmanifest', app_instalable.manifiesto, name='manifiesto'),
    path('sw.js', app_instalable.service_worker, name='service_worker'),
]