from urllib.error import HTTPError, URLError

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.permissions import API_AUTH, IsPemilik

from .models import Lahan, ManagementGoal
from .serializers import LahanSerializer, TujuanPengelolaanSerializer
from .services import nominatim


def _lahan_pemilik(request):
    return Lahan.objects.filter(owner=request.user).prefetch_related('tujuan')


def _draf_filter():
    draf_filter = Q()
    for field_name in Lahan.REQUIRED_FIELDS:
        field = Lahan._meta.get_field(field_name)
        kosong = Q(**{f'{field_name}__isnull': True})
        if field.get_internal_type() in ('CharField', 'TextField'):
            kosong |= Q(**{field_name: ''})
        draf_filter |= kosong
    return draf_filter


@api_view(['GET', 'POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def daftar_lahan(request):
    if request.method == 'POST':
        serializer = LahanSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        lahan = serializer.save()
        return Response(
            LahanSerializer(lahan, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )

    lahan = _lahan_pemilik(request)
    status_filter = request.query_params.get('status', '').strip()
    if status_filter == 'active':
        lahan = lahan.filter(diarsipkan=False).exclude(_draf_filter())
    elif status_filter == 'archived':
        lahan = lahan.filter(diarsipkan=True)
    elif status_filter == 'draft':
        lahan = lahan.filter(diarsipkan=False).filter(_draf_filter())

    query = request.query_params.get('q', '').strip()
    if query:
        lahan = lahan.filter(nama__icontains=query)
    return Response(LahanSerializer(lahan, many=True, context={'request': request}).data)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def daftar_tujuan(request):
    tujuan = ManagementGoal.objects.filter(aktif=True)
    return Response(TujuanPengelolaanSerializer(tujuan, many=True).data)


@api_view(['GET', 'PATCH', 'DELETE'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def detail_lahan(request, pk):
    lahan = get_object_or_404(_lahan_pemilik(request), pk=pk)

    if request.method == 'GET':
        return Response(LahanSerializer(lahan, context={'request': request}).data)

    if request.method == 'DELETE':
        if not lahan.adalah_draf:
            return Response(
                {'detail': 'Lahan aktif tidak dapat dihapus permanen. Gunakan aksi arsip.'},
                status=status.HTTP_409_CONFLICT,
            )
        if not lahan.dapat_dihapus:
            return Response(
                {'detail': 'Lahan draft ini punya riwayat dan tidak dapat dihapus.'},
                status=status.HTTP_409_CONFLICT,
            )
        lahan.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = LahanSerializer(
        lahan,
        data=request.data,
        partial=True,
        context={'request': request},
    )
    serializer.is_valid(raise_exception=True)
    lahan = serializer.save()
    return Response(LahanSerializer(lahan, context={'request': request}).data)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def arsip_lahan(request, pk):
    lahan = get_object_or_404(_lahan_pemilik(request), pk=pk)
    if lahan.diarsipkan:
        return Response(
            {'detail': 'Lahan ini sudah diarsipkan.'},
            status=status.HTTP_409_CONFLICT,
        )
    if lahan.adalah_draf:
        raise ValidationError({'detail': 'Lengkapi data wajib sebelum mengarsipkan lahan.'})
    if lahan.punya_pesanan_aktif():
        raise ValidationError(
            {'detail': 'Lahan masih punya pesanan aktif. Batalkan pesanan dulu.'}
        )
    lahan.arsipkan()
    return Response(LahanSerializer(lahan, context={'request': request}).data)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def pulihkan_lahan(request, pk):
    lahan = get_object_or_404(_lahan_pemilik(request), pk=pk)
    if not lahan.diarsipkan:
        return Response(
            {'detail': 'Lahan ini tidak sedang diarsipkan.'},
            status=status.HTTP_409_CONFLICT,
        )
    lahan.pulihkan()
    return Response(LahanSerializer(lahan, context={'request': request}).data)


@api_view(['DELETE'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def hapus_lahan(request, pk):
    lahan = get_object_or_404(_lahan_pemilik(request), pk=pk)
    if not lahan.adalah_draf:
        return Response(
            {'detail': 'Lahan aktif tidak dapat dihapus permanen. Gunakan aksi arsip.'},
            status=status.HTTP_409_CONFLICT,
        )
    if not lahan.dapat_dihapus:
        return Response(
            {'detail': 'Lahan draft ini punya riwayat dan tidak dapat dihapus.'},
            status=status.HTTP_409_CONFLICT,
        )
    lahan.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def cari_lokasi(request):
    query = request.query_params.get('q', '').strip()
    if len(query) < 3:
        raise ValidationError({'detail': 'Kata kunci minimal 3 karakter.'})
    try:
        data = nominatim('search', {
            'q': query,
            'addressdetails': 1,
            'limit': 5,
            'countrycodes': 'id',
        })
    except (HTTPError, URLError, TimeoutError, DjangoValidationError):
        return Response(
            {'detail': 'Layanan pencarian lokasi sedang tidak tersedia.'},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response([
        {
            'display_name': item.get('display_name', ''),
            'lat': item.get('lat'),
            'lon': item.get('lon'),
            'type': item.get('type', ''),
        }
        for item in data
    ])


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def reverse_lokasi(request):
    try:
        latitude = float(request.query_params.get('lat', ''))
        longitude = float(request.query_params.get('lon', ''))
    except (TypeError, ValueError):
        raise ValidationError({'detail': 'Koordinat tidak valid.'})
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValidationError({'detail': 'Koordinat di luar jangkauan.'})
    try:
        data = nominatim('reverse', {
            'lat': latitude,
            'lon': longitude,
            'zoom': 18,
        })
    except (HTTPError, URLError, TimeoutError, DjangoValidationError):
        return Response(
            {'detail': 'Layanan pencarian lokasi sedang tidak tersedia.'},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response({
        'display_name': data.get('display_name', ''),
        'lat': data.get('lat', latitude),
        'lon': data.get('lon', longitude),
    })
