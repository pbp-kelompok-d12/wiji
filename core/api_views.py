from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.permissions import API_AUTH, IsAdminWiji, IsAdminWijiOrReadOnly

from .models import ContaminantType, Tanaman
from .serializers import (
    DetailTanamanSerializer,
    JenisKontaminanSerializer,
    TanamanSerializer,
)
from .views import _ambil_tanaman, _saring, _tanaman_terlihat


def _detail_queryset():
    return Tanaman.objects.prefetch_related(
        'tujuan_pengelolaan',
        'referensi',
        'kemampuan_kontaminan__kontaminan',
    )


@api_view(['GET', 'POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsAdminWijiOrReadOnly])
def daftar_tanaman_api(request):
    if request.method == 'POST':
        serializer = DetailTanamanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tanaman = serializer.save()
        tanaman = _detail_queryset().get(pk=tanaman.pk)
        return Response(
            DetailTanamanSerializer(tanaman).data,
            status=status.HTTP_201_CREATED,
        )

    queryset = _saring(request, _tanaman_terlihat(request)).order_by('nama', 'id')
    return Response(TanamanSerializer(queryset, many=True).data)


@api_view(['GET', 'PATCH', 'DELETE'])
@authentication_classes(API_AUTH)
@permission_classes([IsAdminWijiOrReadOnly])
def detail_tanaman_api(request, pk):
    if request.method == 'GET':
        tanaman = _ambil_tanaman(request, pk)
        tanaman = _detail_queryset().get(pk=tanaman.pk)
        return Response(DetailTanamanSerializer(tanaman).data)

    tanaman = get_object_or_404(_detail_queryset(), pk=pk)

    if request.method == 'PATCH':
        serializer = DetailTanamanSerializer(tanaman, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        tanaman = serializer.save()
        tanaman = _detail_queryset().get(pk=tanaman.pk)
        return Response(DetailTanamanSerializer(tanaman).data)

    if tanaman.sudah_dipakai:
        return Response(
            {
                'detail': (
                    f'{tanaman.nama} sudah dipakai di rekomendasi, '
                    'jadi tidak bisa dihapus. Arsipkan saja.'
                ),
            },
            status=status.HTTP_409_CONFLICT,
        )
    tanaman.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsAdminWiji])
def arsip_tanaman_api(request, pk):
    tanaman = get_object_or_404(_detail_queryset(), pk=pk)
    if not tanaman.diarsipkan:
        tanaman.diarsipkan = True
        tanaman.diarsipkan_pada = timezone.now()
        tanaman.save(update_fields=['diarsipkan', 'diarsipkan_pada'])
    return Response(DetailTanamanSerializer(tanaman).data)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsAdminWiji])
def pulihkan_tanaman_api(request, pk):
    tanaman = get_object_or_404(_detail_queryset(), pk=pk)
    if tanaman.diarsipkan:
        tanaman.diarsipkan = False
        tanaman.diarsipkan_pada = None
        tanaman.save(update_fields=['diarsipkan', 'diarsipkan_pada'])
    return Response(DetailTanamanSerializer(tanaman).data)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([AllowAny])
def daftar_jenis_kontaminan_api(request):
    kontaminan = ContaminantType.objects.all().order_by('nama', 'id')
    return Response(JenisKontaminanSerializer(kontaminan, many=True).data)
