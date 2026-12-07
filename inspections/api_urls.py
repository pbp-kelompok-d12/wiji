"""Endpoint DRF Modul B (pemesanan pemeriksaan) di bawah /api/v1/.

Daftar endpoint lengkapnya ada di docs/WORK-PLAN.md repo wiji-mobile.
"""
from django.urls import path

from . import api_views

app_name = 'inspections_api'

urlpatterns = [
    path('jenis-pemeriksaan/', api_views.daftar_jenis, name='jenis'),
    path('pesanan/', api_views.daftar_pesanan, name='pesanan'),
    path('pesanan/pilihan-lahan/', api_views.pilihan_lahan, name='pilihan_lahan'),
    path('pesanan/<int:pk>/', api_views.detail_pesanan, name='detail_pesanan'),
    path('pesanan/<int:pk>/batalkan/', api_views.batalkan, name='batalkan'),
    path('pesanan/<int:pk>/jadwal-ulang/', api_views.jadwal_ulang, name='jadwal_ulang'),
    path('tugas/', api_views.daftar_tugas, name='tugas'),
    path('tugas/<int:pk>/', api_views.detail_tugas, name='detail_tugas'),
    path('tugas/<int:pk>/lanjut/', api_views.lanjut_tugas, name='lanjut_tugas'),
]
