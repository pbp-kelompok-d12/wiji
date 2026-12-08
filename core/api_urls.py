"""Endpoint DRF Modul D (katalog tanaman) di bawah /api/v1/."""
from django.urls import path

from . import api_views

app_name = 'core_api'

urlpatterns = [
    path('tanaman/', api_views.daftar_tanaman_api, name='tanaman_list'),
    path('tanaman/<int:pk>/', api_views.detail_tanaman_api, name='tanaman_detail'),
    path('tanaman/<int:pk>/arsip/', api_views.arsip_tanaman_api, name='tanaman_arsip'),
    path('tanaman/<int:pk>/pulihkan/', api_views.pulihkan_tanaman_api, name='tanaman_pulihkan'),
    path('jenis-kontaminan/', api_views.daftar_jenis_kontaminan_api, name='jenis_kontaminan_list'),
]
