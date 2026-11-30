from collections.abc import Sequence

import msgspec
from openproduct_client.structs.product_type import ContentParams, NestedContentElement

from openforms.products.client import get_open_product_client
from openforms.products.constants import ProductSourceChoices
from openforms.products.models import Product, ProductConfiguration


class ProductDetails(msgspec.Struct):
    name: str
    content: str


def get_product_details(product: Product) -> ProductDetails:
    """
    Return product details based on the product source.
    """
    # for now we only have to do with Open Product APIs so we base our results
    # only on this integration when we have an external product
    is_local = product.product_source == ProductSourceChoices.local
    if is_local:
        product_details = ProductDetails(
            name=product.name,
            content=product.information,
        )
    else:
        product_config = ProductConfiguration.get_solo()
        with get_open_product_client() as client:
            # make type checker happy
            assert isinstance(product_config.content_labels, list)

            product_type_content_list: Sequence[NestedContentElement] = (
                client.product_type.list_content(
                    product.uuid,
                    params=ContentParams(labels=product_config.content_labels),
                )
            )

            content = [element.content for element in product_type_content_list]

            product_details = ProductDetails(
                name=product.name,
                content="".join(f"<p>{c}</p>" for c in content),
            )

    return product_details
