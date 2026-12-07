"""Bentuk JSON Modul B buat API DRF (/api/v1/), dipakai aplikasi mobile.

Validasi pesanan baru sengaja manggil aturan yang sama dengan web (pemesanan.py),
jadi pesanan dari HP dan dari web dicek dengan cara yang persis sama.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from lands.models import Lahan

from .models import JenisPemeriksaan, PesananPemeriksaan, RiwayatPesanan
from .pemesanan import (
    STATUS_BISA_BATAL,
    STATUS_BISA_JADWAL_ULANG,
    buat_pesanan,
    validasi_lahan_bisa_dipesan,
    validasi_tanggal_usulan,
)
from .views_petugas import LANGKAH_BERIKUTNYA


def _pesan_django(error):
    """Aturan di pemesanan.py ngelempar ValidationError Django, DRF butuh versinya sendiri."""
    return serializers.ValidationError(error.messages)


class JenisPemeriksaanSerializer(serializers.ModelSerializer):
    class Meta:
        model = JenisPemeriksaan
        fields = ['id', 'nama', 'slug', 'deskripsi', 'tingkat']


class LahanRingkasSerializer(serializers.ModelSerializer):
    """Cuma id sama nama. Detail lahan lengkap ada di API Modul A."""

    class Meta:
        model = Lahan
        fields = ['id', 'nama']


class RiwayatPesananSerializer(serializers.ModelSerializer):
    jenis_label = serializers.CharField(source='get_jenis_display', read_only=True)
    oleh = serializers.SerializerMethodField()

    class Meta:
        model = RiwayatPesanan
        fields = [
            'jenis', 'jenis_label', 'status_sebelum', 'status_sesudah', 'oleh',
            'catatan', 'tanggal_lama', 'tanggal_baru', 'dibuat_pada',
        ]

    def get_oleh(self, riwayat):
        # Nama yang tampil aja, akun lengkapnya nggak dikirim
        return riwayat.oleh.display_name if riwayat.oleh else None


class PesananSerializer(serializers.ModelSerializer):
    """Buat daftar pesanan. Semua field cuma dibaca."""

    kode = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    lahan = LahanRingkasSerializer(read_only=True)
    jenis = JenisPemeriksaanSerializer(read_only=True)
    petugas = serializers.SerializerMethodField()

    class Meta:
        model = PesananPemeriksaan
        fields = [
            'id', 'kode', 'status', 'status_label', 'lahan', 'jenis', 'petugas',
            'tanggal_usulan', 'sesi_usulan', 'tanggal_final', 'sesi_final', 'catatan',
            'dibuat_pada', 'diperbarui_pada',
        ]
        read_only_fields = fields

    def get_petugas(self, pesanan):
        return pesanan.petugas.display_name if pesanan.petugas else None


class PesananDetailSerializer(PesananSerializer):
    """Sama kayak daftar, plus riwayat buat linimasa dan tombol apa aja yang boleh muncul.

    Tombolnya ditentuin server pakai aturan yang sama kayak web, jadi HP nggak perlu nebak.
    """

    riwayat = RiwayatPesananSerializer(many=True, read_only=True)
    bisa_ubah_usulan = serializers.SerializerMethodField()
    bisa_batal = serializers.SerializerMethodField()
    bisa_jadwal_ulang = serializers.SerializerMethodField()

    class Meta(PesananSerializer.Meta):
        fields = PesananSerializer.Meta.fields + [
            'riwayat', 'bisa_ubah_usulan', 'bisa_batal', 'bisa_jadwal_ulang',
        ]
        read_only_fields = fields

    def get_bisa_ubah_usulan(self, pesanan):
        return pesanan.status == PesananPemeriksaan.Status.DIAJUKAN

    def get_bisa_batal(self, pesanan):
        return pesanan.status in STATUS_BISA_BATAL

    def get_bisa_jadwal_ulang(self, pesanan):
        return pesanan.status in STATUS_BISA_JADWAL_ULANG


class LahanPilihanSerializer(serializers.ModelSerializer):
    """Lahan di langkah pertama form pesan. Yang belum bisa dipesan tetap dikirim plus alasannya,
    biar pemilik tahu kenapa lahannya nggak bisa dipilih."""

    nama = serializers.CharField(source='__str__', read_only=True)
    bisa_dipesan = serializers.SerializerMethodField()
    alasan = serializers.SerializerMethodField()

    class Meta:
        model = Lahan
        fields = ['id', 'nama', 'alamat', 'luas_m2', 'bisa_dipesan', 'alasan']

    def get_bisa_dipesan(self, lahan):
        return self.get_alasan(lahan) is None

    def get_alasan(self, lahan):
        if lahan.punya_pesanan_aktif():
            return 'Masih ada pesanan yang berjalan'
        if lahan.adalah_draf or not lahan.punya_koordinat:
            return 'Data lahan belum lengkap, termasuk titik lokasinya'
        return None


class PesananBaruSerializer(serializers.Serializer):
    """Isian pas pemilik mesen pemeriksaan dari HP.

    Status, petugas, sama jadwal final sengaja nggak ada di sini, jadi nggak bisa diisi dari luar.
    """

    lahan = serializers.PrimaryKeyRelatedField(
        queryset=Lahan.objects.none(),
        error_messages={'does_not_exist': 'Lahan nggak ketemu atau bukan milikmu.'},
    )
    jenis = serializers.PrimaryKeyRelatedField(
        queryset=JenisPemeriksaan.objects.filter(aktif=True),
        error_messages={'does_not_exist': 'Jenis pemeriksaan ini nggak tersedia.'},
    )
    tanggal_usulan = serializers.DateField()
    sesi_usulan = serializers.ChoiceField(choices=PesananPemeriksaan.Sesi.choices)
    catatan = serializers.CharField(required=False, allow_blank=True, default='')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Pilihan lahan cuma lahan milik yang login. Lahan orang lain dianggap nggak ada.
        self.fields['lahan'].queryset = Lahan.objects.filter(owner=self.context['request'].user)

    def validate_lahan(self, lahan):
        try:
            validasi_lahan_bisa_dipesan(lahan)
        except DjangoValidationError as e:
            raise _pesan_django(e)
        return lahan

    def validate_tanggal_usulan(self, tanggal):
        try:
            validasi_tanggal_usulan(tanggal)
        except DjangoValidationError as e:
            raise _pesan_django(e)
        return tanggal

    def create(self, validated_data):
        try:
            return buat_pesanan(pemilik=self.context['request'].user, **validated_data)
        except DjangoValidationError as e:
            # Misalnya dua request barengan buat lahan yang sama, dan salah satunya kalah duluan
            raise _pesan_django(e)


class UbahUsulanSerializer(serializers.Serializer):
    """Pemilik ngubah tanggal, sesi, atau catatan selama pesanan masih Diajukan."""

    tanggal_usulan = serializers.DateField()
    sesi_usulan = serializers.ChoiceField(choices=PesananPemeriksaan.Sesi.choices)
    catatan = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_tanggal_usulan(self, tanggal):
        try:
            validasi_tanggal_usulan(tanggal)
        except DjangoValidationError as e:
            raise _pesan_django(e)
        return tanggal


class BatalkanSerializer(serializers.Serializer):
    alasan = serializers.CharField(
        error_messages={
            'required': 'Alasan pembatalan wajib diisi.',
            'blank': 'Alasan pembatalan wajib diisi.',
        },
    )


class JadwalUlangSerializer(serializers.Serializer):
    tanggal = serializers.DateField()
    sesi = serializers.ChoiceField(choices=PesananPemeriksaan.Sesi.choices)
    alasan = serializers.CharField(
        error_messages={
            'required': 'Alasan jadwal ulang wajib diisi.',
            'blank': 'Alasan jadwal ulang wajib diisi.',
        },
    )

    def validate_tanggal(self, tanggal):
        try:
            validasi_tanggal_usulan(tanggal)
        except DjangoValidationError as e:
            raise _pesan_django(e)
        return tanggal


class LahanTugasSerializer(serializers.ModelSerializer):
    """Petugas butuh alamat sama titik lokasinya buat datang ke lahan."""

    nama = serializers.CharField(source='__str__', read_only=True)

    class Meta:
        model = Lahan
        fields = ['id', 'nama', 'alamat', 'latitude', 'longitude', 'luas_m2']


class TugasSerializer(PesananSerializer):
    """Pesanan dari sisi petugas: plus lokasi lahan, nama pemilik, dan langkah yang bisa diambil."""

    lahan = LahanTugasSerializer(read_only=True)
    pemilik = serializers.CharField(source='lahan.owner.display_name', read_only=True)
    langkah_berikut = serializers.SerializerMethodField()

    class Meta(PesananSerializer.Meta):
        fields = PesananSerializer.Meta.fields + ['pemilik', 'langkah_berikut']
        read_only_fields = fields

    def get_langkah_berikut(self, pesanan):
        berikut = LANGKAH_BERIKUTNYA.get(pesanan.status)
        return {'ke': berikut[0].value, 'label': berikut[1]} if berikut else None


class TugasDetailSerializer(TugasSerializer):
    riwayat = RiwayatPesananSerializer(many=True, read_only=True)

    class Meta(TugasSerializer.Meta):
        fields = TugasSerializer.Meta.fields + ['riwayat']
        read_only_fields = fields
