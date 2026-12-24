from django.urls import path

from .views import ProductTypeListView

app_name = "products"

urlpatterns = [
    path(
        "product-types",
        ProductTypeListView.as_view(),
        name="product-type-list",
    ),
]
