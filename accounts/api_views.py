"""API DRF Bersama: masuk, daftar, keluar, sama data akun buat HP di /api/v1/auth/.

Masuk dan daftar balikin token. HP nyimpen token itu terus ngirimnya di header
`Authorization: Token <token>` buat semua endpoint lain.
"""
from django.contrib.auth import logout
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import API_AUTH

from .serializers import AkunSerializer, DaftarSerializer, MasukSerializer


def _token_dan_akun(user):
    # Satu akun satu token. Masuk lagi di HP lain dapet token yang sama.
    token, _ = Token.objects.get_or_create(user=user)
    return {'token': token.key, 'akun': AkunSerializer(user).data}


# Masuk dan daftar nggak pakai autentikasi apa pun, biar nggak kena cek CSRF sesi web.
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def masuk(request):
    serializer = MasukSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    return Response(_token_dan_akun(serializer.validated_data['user']))


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def daftar(request):
    serializer = DaftarSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    return Response(_token_dan_akun(user), status=status.HTTP_201_CREATED)


@api_view(['POST'])
@authentication_classes(API_AUTH)
@permission_classes([IsAuthenticated])
def keluar(request):
    """Hapus token-nya, jadi token lama nggak bisa dipakai lagi. Kalau lewat sesi web, sesinya ikut ditutup."""
    Token.objects.filter(user=request.user).delete()
    logout(request)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
@authentication_classes(API_AUTH)
@permission_classes([IsAuthenticated])
def akun_saya(request):
    """Dipanggil HP pas baru dibuka buat ngecek token yang kesimpen masih berlaku."""
    return Response(AkunSerializer(request.user).data)
