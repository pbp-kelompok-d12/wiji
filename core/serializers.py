from rest_framework import serializers

from lands.models import ManagementGoal

from .models import (
    ContaminantType,
    PlantContaminantCapability,
    PlantReference,
    Tanaman,
)


class TujuanTanamanField(serializers.RelatedField):
    """Menerima slug atau ID ManagementGoal saat tulis, dan mengembalikan objek ringkas saat baca."""

    def to_representation(self, value):
        return {
            'id': value.pk,
            'nama': value.nama,
            'slug': value.slug,
            'deskripsi': value.deskripsi,
        }

    def to_internal_value(self, data):
        if isinstance(data, dict):
            data = data.get('slug') or data.get('id')

        queryset = self.get_queryset()
        if isinstance(data, int) and not isinstance(data, bool):
            tujuan = queryset.filter(pk=data).first()
        elif isinstance(data, str):
            nilai = data.strip()
            tujuan = queryset.filter(slug=nilai).first()
            if tujuan is None and nilai.isdigit():
                tujuan = queryset.filter(pk=int(nilai)).first()
        else:
            tujuan = None

        if tujuan is None:
            raise serializers.ValidationError(
                f'Tujuan pengelolaan "{data}" tidak ditemukan.'
            )
        return tujuan


class JenisKontaminanSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContaminantType
        fields = ['id', 'nama', 'deskripsi']
        read_only_fields = fields


class ReferensiTanamanSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlantReference
        fields = ['id', 'sumber_literatur', 'tautan']
        read_only_fields = fields


class KemampuanKontaminanSerializer(serializers.ModelSerializer):
    kontaminan_id = serializers.IntegerField(source='kontaminan.id', read_only=True)
    kontaminan = serializers.CharField(source='kontaminan.nama', read_only=True)

    class Meta:
        model = PlantContaminantCapability
        fields = [
            'id',
            'kontaminan_id',
            'kontaminan',
            'tingkat_efektivitas',
            'catatan_khusus',
        ]
        read_only_fields = fields


class TanamanSerializer(serializers.ModelSerializer):
    jenis = serializers.SerializerMethodField()
    fitoremediasi = serializers.SerializerMethodField()
    sudah_dipakai = serializers.BooleanField(read_only=True)
    tujuan_pengelolaan = TujuanTanamanField(
        many=True,
        queryset=ManagementGoal.objects.filter(aktif=True),
        required=False,
    )

    class Meta:
        model = Tanaman
        fields = [
            'id',
            'nama',
            'nama_latin',
            'jenis',
            'fitoremediasi',
            'fungsi',
            'tersedia_di_indonesia',
            'diarsipkan',
            'diarsipkan_pada',
            'sudah_dipakai',
            'tujuan_pengelolaan',
        ]
        read_only_fields = [
            'id',
            'jenis',
            'fitoremediasi',
            'diarsipkan',
            'diarsipkan_pada',
            'sudah_dipakai',
        ]

    def get_fitoremediasi(self, obj):
        return bool((obj.kontaminan_ditangani or '').strip())

    def get_jenis(self, obj):
        return 'fitoremediasi' if self.get_fitoremediasi(obj) else 'umum'


class DetailTanamanSerializer(TanamanSerializer):
    kemampuan_kontaminan = KemampuanKontaminanSerializer(many=True, read_only=True)
    referensi = ReferensiTanamanSerializer(many=True, read_only=True)

    class Meta(TanamanSerializer.Meta):
        fields = TanamanSerializer.Meta.fields + [
            'deskripsi',
            'kondisi_pertumbuhan',
            'kontaminan_ditangani',
            'risiko_penggunaan',
            'sumber_penelitian',
            'dibuat_pada',
            'kemampuan_kontaminan',
            'referensi',
        ]
        read_only_fields = TanamanSerializer.Meta.read_only_fields + [
            'dibuat_pada',
            'kemampuan_kontaminan',
            'referensi',
        ]
        extra_kwargs = {
            'nama': {
                'error_messages': {
                    'required': 'Nama tanaman wajib diisi.',
                    'blank': 'Nama tanaman tidak boleh kosong.',
                },
            },
            'fungsi': {
                'error_messages': {
                    'required': 'Fungsi tanaman wajib diisi.',
                    'blank': 'Fungsi tanaman tidak boleh kosong.',
                },
            },
            'deskripsi': {
                'error_messages': {
                    'required': 'Deskripsi tanaman wajib diisi.',
                    'blank': 'Deskripsi tanaman tidak boleh kosong.',
                },
            },
            'kondisi_pertumbuhan': {
                'error_messages': {
                    'required': 'Kondisi pertumbuhan wajib diisi.',
                    'blank': 'Kondisi pertumbuhan tidak boleh kosong.',
                },
            },
            'nama_latin': {'required': False, 'allow_blank': True, 'allow_null': True},
            'kontaminan_ditangani': {'required': False, 'allow_blank': True, 'allow_null': True},
            'risiko_penggunaan': {'required': False, 'allow_blank': True, 'allow_null': True},
            'sumber_penelitian': {'required': False, 'allow_blank': True, 'allow_null': True},
        }
