"""API DRF Modul B (pemesanan pemeriksaan) di /api/v1/, buat aplikasi mobile.

Aturannya manggil fungsi yang sama kayak halaman web (pemesanan.py, services.py),
jadi pesanan dari HP dan dari web dicek dengan cara yang persis sama.
Endpoint JSON lama di api.py tetap ada dan tetap dipakai web.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import F
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import API_AUTH, IsPemilik, IsPetugas
from lands.models import Lahan

from .models import JenisPemeriksaan, PesananPemeriksaan
from .pemesanan import ajukan_jadwal_ulang, batalkan_pesanan, ubah_usulan
from .serializers import (
    BatalkanSerializer,
    JadwalUlangSerializer,
    JenisPemeriksaanSerializer,
    LahanPilihanSerializer,
    PesananBaruSerializer,
    PesananDetailSerializer,
    PesananSerializer,
    TugasDetailSerializer,
    TugasSerializer,
    UbahUsulanSerializer,
)
from .services import ubah_status
from .views_petugas import FILTER_TUGAS, LANGKAH_BERIKUTNYA, tugas_petugas


def _pesanan_pemilik(request):
    # Pemilik cuma boleh liat pesanan buat lahannya sendiri. Pesanan orang lain jadi 404, bukan 403.
    return PesananPemeriksaan.objects.filter(lahan__owner=request.user).select_related(
        'lahan', 'jenis', 'petugas',
    )


def _detail_pemilik(request, pk):
    pesanan = get_object_or_404(
        _pesanan_pemilik(request).prefetch_related('riwayat__oleh'), pk=pk,
    )
    return Response(PesananDetailSerializer(pesanan).data)


def _jalankan(aksi):
    """Aturan di pemesanan.py ngelempar ValidationError Django, dibalas 400 kayak error form."""
    try:
        aksi()
    except DjangoValidationError as e:
        raise ValidationError({'non_field_errors': e.messages})


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsAuthenticated])
def daftar_jenis(request):
    """Pilihan jenis pemeriksaan buat form pesan. Yang nggak aktif nggak ikut."""
    jenis = JenisPemeriksaan.objects.filter(aktif=True)
    return Response(JenisPemeriksaanSerializer(jenis, many=True).data)


@api_view(['GET', 'POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def daftar_pesanan(request):
    """GET: pesanan milik pemilik (boleh ?status=diajukan). POST: pesan pemeriksaan baru."""
    if request.method == 'GET':
        pesanan = _pesanan_pemilik(request)
        status_dicari = request.query_params.get('status', '').strip()
        if status_dicari:
            pesanan = pesanan.filter(status=status_dicari)
        return Response(PesananSerializer(pesanan, many=True).data)

    serializer = PesananBaruSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    pesanan = serializer.save()
    return Response(PesananDetailSerializer(pesanan).data, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def pilihan_lahan(request):
    """Lahan aktif milik pemilik buat form pesan, lengkap sama bisa dipesan atau nggak."""
    lahan = Lahan.objects.filter(owner=request.user, diarsipkan=False).order_by('nama')
    return Response(LahanPilihanSerializer(lahan, many=True).data)


@api_view(['GET', 'PATCH'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def detail_pesanan(request, pk):
    """GET: detail plus riwayat. PATCH: ubah usulan, cuma selama masih Diajukan."""
    if request.method == 'PATCH':
        pesanan = get_object_or_404(_pesanan_pemilik(request), pk=pk)
        serializer = UbahUsulanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _jalankan(lambda: ubah_usulan(pesanan, **serializer.validated_data))
    return _detail_pemilik(request, pk)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def batalkan(request, pk):
    pesanan = get_object_or_404(_pesanan_pemilik(request), pk=pk)
    serializer = BatalkanSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    _jalankan(lambda: batalkan_pesanan(pesanan, request.user, serializer.validated_data['alasan']))
    return _detail_pemilik(request, pk)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def jadwal_ulang(request, pk):
    pesanan = get_object_or_404(_pesanan_pemilik(request), pk=pk)
    serializer = JadwalUlangSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    _jalankan(lambda: ajukan_jadwal_ulang(
        pesanan, request.user, data['tanggal'], data['sesi'], data['alasan'],
    ))
    return _detail_pemilik(request, pk)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsPetugas])
def daftar_tugas(request):
    """Pesanan yang ditugasin ke petugas ini. Filter sama kayak web:
    ?status=terjadwal, dikerjakan, selesai, atau dibatalkan."""
    tugas = tugas_petugas(request.user)
    daftar_status = FILTER_TUGAS.get(request.query_params.get('status', ''), (None, None))[1]
    if daftar_status:
        tugas = tugas.filter(status__in=daftar_status)
    # Jadwal terdekat di atas, yang belum punya jadwal di bawah
    tugas = tugas.order_by(F('tanggal_final').asc(nulls_last=True), '-dibuat_pada')
    return Response(TugasSerializer(tugas, many=True).data)


def _detail_tugas(request, pk):
    pesanan = get_object_or_404(
        tugas_petugas(request.user).prefetch_related('riwayat__oleh'), pk=pk,
    )
    return Response(TugasDetailSerializer(pesanan).data)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsPetugas])
def detail_tugas(request, pk):
    return _detail_tugas(request, pk)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPetugas])
def lanjut_tugas(request, pk):
    """Majuin status satu langkah: Dijadwalkan → Sampel diambil → Diproses.

    HP ngirim status tujuan (`ke`). Kalau udah nggak cocok (dobel tap atau halaman basi),
    dibalas 409 biar nggak ada langkah yang kelewat.
    """
    pesanan = get_object_or_404(tugas_petugas(request.user), pk=pk)
    berikut = LANGKAH_BERIKUTNYA.get(pesanan.status)
    if berikut is None or request.data.get('ke') != berikut[0].value:
        return Response(
            {'detail': 'Status pesanan sudah berubah. Muat ulang, lalu coba lagi.'},
            status=status.HTTP_409_CONFLICT,
        )
    _jalankan(lambda: ubah_status(pesanan, berikut[0], oleh=request.user))
    return _detail_tugas(request, pk)
