"""Serializer DRF buat login, daftar, dan data akun dari HP."""
from django.contrib.auth import authenticate
from rest_framework import serializers

from .forms import OwnerRegistrationForm
from .models import User


class AkunSerializer(serializers.ModelSerializer):
    """Data akun yang dipakai HP buat nyapa pengguna dan nyaring menu sesuai peran."""

    nama = serializers.CharField(source='display_name', read_only=True)
    peran = serializers.SerializerMethodField()
    peran_label = serializers.CharField(source='role_label', read_only=True)
    inisial = serializers.CharField(source='initials', read_only=True)

    class Meta:
        model = User
        fields = ['id', 'username', 'nama', 'email', 'peran', 'peran_label', 'inisial']

    def get_peran(self, user):
        # Admin itu akun staf, kolom role-nya nggak dipakai (sama kayak di web).
        if user.is_staff:
            return 'admin'
        return 'petugas' if user.is_officer else 'pemilik'


class MasukSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False, write_only=True)

    def validate(self, data):
        user = authenticate(
            request=self.context.get('request'),
            username=data['username'],
            password=data['password'],
        )
        # Pesannya sama kayak web, dan sengaja nggak bilang yang salah username atau password.
        if user is None:
            raise serializers.ValidationError('Nama pengguna atau kata sandi salah. Coba lagi.')
        data['user'] = user
        return data


class DaftarSerializer(serializers.Serializer):
    """Daftar akun pemilik lahan dari HP.

    Aturannya dioper ke OwnerRegistrationForm punya web, jadi syarat password, email dobel,
    dan pesan error-nya sama persis kayak daftar di web. Peran selalu pemilik.
    """

    first_name = serializers.CharField()
    username = serializers.CharField()
    email = serializers.CharField()
    password1 = serializers.CharField(trim_whitespace=False, write_only=True)
    password2 = serializers.CharField(trim_whitespace=False, write_only=True)

    def validate(self, data):
        self._form = OwnerRegistrationForm(data=data)
        if not self._form.is_valid():
            errors = {
                ('non_field_errors' if field == '__all__' else field): list(pesan)
                for field, pesan in self._form.errors.items()
            }
            raise serializers.ValidationError(errors)
        return data

    def create(self, validated_data):
        return self._form.save()
