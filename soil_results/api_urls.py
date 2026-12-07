from django.urls import path

from . import api_views

app_name = "soil_results_api"

urlpatterns = [
    path(
        "hasil/",
        api_views.daftar_hasil,
        name="daftar_hasil",
    ),
    path(
        "hasil/<int:hasil_id>/",
        api_views.detail_hasil,
        name="detail_hasil",
    ),
    path(
        "hasil/pilihan-lahan/",
        api_views.pilihan_lahan,
        name="pilihan_lahan",
    ),
    path(
        "hasil/<int:hasil_id>/unsur-hara/",
        api_views.tambah_unsur_hara,
        name="tambah_unsur_hara",
    ),
    path(
        "unsur-hara/<int:pengukuran_id>/",
        api_views.kelola_unsur_hara,
        name="kelola_unsur_hara",
    ),
    path(
        "hasil/jenis-kontaminan/",
        api_views.jenis_kontaminan,
        name="jenis_kontaminan",
    ),
    path(
        "hasil/<int:hasil_id>/kontaminan/",
        api_views.tambah_kontaminan,
        name="tambah_kontaminan",
    ),
    path(
        "kontaminan/<int:temuan_id>/",
        api_views.kelola_kontaminan,
        name="kelola_kontaminan",
    ),
    path(
        "tugas/<int:pesanan_id>/hasil/",
        api_views.simpan_draf_petugas,
        name="simpan_draf_petugas",
    ),
    path(
        "hasil/<int:hasil_id>/finalisasi/",
        api_views.finalisasi_hasil,
        name="finalisasi_hasil",
    ),
]