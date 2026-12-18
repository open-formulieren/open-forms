from django.urls import path

from .views import ProductTypeResultsView

app_name = "products"

urlpatterns = [
    path(
        "product-types",
        ProductTypeResultsView.as_view(),
        name="product-type-list",
    ),
]
