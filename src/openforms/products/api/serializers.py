from django.utils.translation import gettext_lazy as _

from rest_framework import serializers

from ..models import Product


class ProductSerializer(serializers.HyperlinkedModelSerializer):
    class Meta:
        model = Product
        fields = (
            "url",
            "uuid",
            "name",
            "url",
            "price",
            "information",
            "product_source",
        )
        extra_kwargs = {
            "uuid": {
                "read_only": True,
            },
            "url": {
                "view_name": "api:product-detail",
                "lookup_field": "uuid",
            },
        }


class ProductTypeSerializer(serializers.Serializer):
    value = serializers.UUIDField(
        label=_("ID"),
        source="uuid",
        read_only=True,
        help_text=_("The value (UUID) of the product type."),
    )
    label = serializers.CharField(
        label=_("Name"),
        source="naam",
        read_only=True,
        help_text=_("The label (name) of the product type."),
    )
