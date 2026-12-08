"""Endpoint DRF Modul A (manajemen lahan) di bawah /api/v1/lahan/."""
from django.urls import path

from . import api_views

app_name = 'lands_api'

urlpatterns = [
    path('lahan/', api_views.daftar_lahan, name='daftar'),
    path('lahan/tujuan/', api_views.daftar_tujuan, name='tujuan'),
    path('lahan/cari-lokasi/', api_views.cari_lokasi, name='cari_lokasi'),
    path('lahan/reverse-lokasi/', api_views.reverse_lokasi, name='reverse_lokasi'),
    path('lahan/<uuid:pk>/', api_views.detail_lahan, name='detail'),
    path('lahan/<uuid:pk>/arsip/', api_views.arsip_lahan, name='arsip'),
    path('lahan/<uuid:pk>/pulihkan/', api_views.pulihkan_lahan, name='pulihkan'),
    path('lahan/<uuid:pk>/hapus/', api_views.hapus_lahan, name='hapus'),
]
