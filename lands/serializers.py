from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Lahan, ManagementGoal


class TujuanPengelolaanSerializer(serializers.ModelSerializer):
    class Meta:
        model = ManagementGoal
        fields = ['id', 'nama', 'slug', 'deskripsi']


class TujuanLahanRelatedField(serializers.PrimaryKeyRelatedField):
    def to_representation(self, value):
        return {
            'id': value.pk,
            'nama': value.nama,
            'slug': value.slug,
            'deskripsi': value.deskripsi,
        }


class CariLokasiQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=3, max_length=200, trim_whitespace=True)


class KoordinatQuerySerializer(serializers.Serializer):
    lat = serializers.DecimalField(
        max_digits=11,
        decimal_places=8,
        min_value=-90,
        max_value=90,
    )
    lon = serializers.DecimalField(
        max_digits=11,
        decimal_places=8,
        min_value=-180,
        max_value=180,
    )


class LahanSerializer(serializers.ModelSerializer):
    tujuan = TujuanLahanRelatedField(
        many=True,
        queryset=ManagementGoal.objects.filter(aktif=True),
        required=False,
    )
    penggunaan_label = serializers.CharField(
        source='get_penggunaan_display',
        read_only=True,
    )
    foto_url = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    punya_koordinat = serializers.BooleanField(read_only=True)
    adalah_draf = serializers.BooleanField(read_only=True)
    dapat_dihapus = serializers.BooleanField(read_only=True)
    dapat_diarsipkan = serializers.BooleanField(read_only=True)

    class Meta:
        model = Lahan
        fields = [
            'id',
            'nama',
            'alamat',
            'latitude',
            'longitude',
            'luas_m2',
            'penggunaan',
            'penggunaan_label',
            'kondisi',
            'foto',
            'foto_url',
            'tujuan',
            'punya_koordinat',
            'adalah_draf',
            'status',
            'diarsipkan',
            'diarsipkan_pada',
            'dapat_dihapus',
            'dapat_diarsipkan',
            'dibuat_pada',
            'diperbarui_pada',
        ]
        read_only_fields = [
            'id',
            'diarsipkan',
            'diarsipkan_pada',
            'dibuat_pada',
            'diperbarui_pada',
        ]
        extra_kwargs = {
            'nama': {'required': False, 'allow_null': True, 'allow_blank': True},
            'alamat': {'required': False, 'allow_null': True, 'allow_blank': True},
            'latitude': {'required': False, 'allow_null': True},
            'longitude': {'required': False, 'allow_null': True},
            'luas_m2': {'required': False, 'allow_null': True},
            'penggunaan': {'required': False, 'allow_null': True, 'allow_blank': True},
            'kondisi': {'required': False, 'allow_blank': True},
            'foto': {'required': False, 'allow_null': True},
        }

    def get_foto_url(self, obj):
        request = self.context.get('request')
        if not obj.foto:
            return None
        url = obj.foto.url
        return request.build_absolute_uri(url) if request else url

    def get_status(self, obj):
        if obj.diarsipkan:
            return 'archived'
        return 'draft' if obj.adalah_draf else 'active'

    def validate_foto(self, foto):
        if foto is None:
            return foto
        if getattr(foto, '_committed', False):
            return foto
        if foto.size > 5 * 1024 * 1024:
            raise serializers.ValidationError('Ukuran foto maksimal 5 MB.')
        content_type = getattr(foto, 'content_type', None)
        if content_type and not content_type.startswith('image/'):
            raise serializers.ValidationError('File harus berupa gambar.')
        return foto

    def validate(self, attrs):
        instance = getattr(self, 'instance', None)
        latitude = attrs.get('latitude', getattr(instance, 'latitude', None))
        longitude = attrs.get('longitude', getattr(instance, 'longitude', None))
        if (latitude is None) != (longitude is None):
            raise serializers.ValidationError(
                'Latitude dan longitude harus diisi berdua atau dikosongkan berdua.'
            )

        luas_m2 = attrs.get('luas_m2', getattr(instance, 'luas_m2', None))
        if luas_m2 is not None and luas_m2 <= 0:
            raise serializers.ValidationError({'luas_m2': 'Luas lahan harus lebih dari 0.'})
        return attrs

    def create(self, validated_data):
        tujuan = validated_data.pop('tujuan', [])
        lahan = Lahan.objects.create(owner=self.context['request'].user, **validated_data)
        lahan.tujuan.set(tujuan)
        return lahan

    def update(self, instance, validated_data):
        tujuan = validated_data.pop('tujuan', None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        instance.save()
        if tujuan is not None:
            instance.tujuan.set(tujuan)
        return instance
