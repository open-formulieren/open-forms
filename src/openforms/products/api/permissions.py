from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

if TYPE_CHECKING:
    from .views import ProductTypeListView


class CanModifyProduct(BasePermission):
    def has_permission(self, request: Request, view: ProductTypeListView) -> bool:
        return request.user.has_perm("products.change_product")
