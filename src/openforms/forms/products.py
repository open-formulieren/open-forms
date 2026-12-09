from collections.abc import Sequence

import msgspec
from markdown_it import MarkdownIt
from maykin_api_clients.contrib.open_product.product_types import ContentParams
from maykin_api_clients.contrib.open_product.product_types.product_types import (
    ProductTypeContent,
)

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

            product_type_content_list: Sequence[ProductTypeContent] = (
                client.ProductType.list_content(
                    uuid=product.uuid,
                    params=ContentParams(labels=product_config.content_labels),
                )
            )
            # external content may be markdown (like in Open Product integration) so we
            # convert that to html but we use the strict mode and we also do not allow
            # html from external sources. Simple text (not markdown) is also rendered as
            # html. Tables and more complicated stuff are not supported by commonmark,
            # we have to move to another one if/when needed
            md = MarkdownIt("commonmark", {"breaks": True, "html": False})

            html = (md.render(element.content) for element in product_type_content_list)
            product_details = ProductDetails(
                name=product.name, content="\n\n".join(html)
            )

    return product_details
