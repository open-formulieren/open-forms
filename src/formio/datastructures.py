"""
Datastructures tailored to work with Formio-shaped form definitions.
"""

from __future__ import annotations

from collections import UserDict

from .typing import ComponentValue


class FormioData(UserDict):
    """
    Handle formio (submission) data transparently.

    Form.io supports component keys in the format 'topLevel.nested' which get converted
    to deep-setting of object properties (using ``lodash.set`` internally). This
    datastructure mimicks that interface in Python so we can more naturally perform
    operations like:

    .. code-block:: python

        data = FormioData()
        for component in iter_components(...):
            data[component["key"]] = ...

    without having to worry about potential deep assignments or leak implementation
    details.

    .. warning::

        Internally, the data is saved in a nested dictionary structure, which means it
        is NOT useful to iterate over the values using ``FormioData.items()``. For
        nested keys ({"foo.bar": "baz"}), you will NOT get the complete key if you do
        this, but only the top-level key "foo" with value {"bar": "baz"}.

        Unfortunately, we cannot block ``.items()`` from being used completely, as
        serializers need to be able to iterate over the data.
    """

    data: dict[str, ComponentValue]

    def __getitem__(self, key: str) -> ComponentValue:
        """
        Get a value from the internal data dict.

        Keys are expected to be strings and can indicate nested data, e.g.
        ``variable.key``.
        """
        assert isinstance(key, str)

        if "." not in key:
            return self.data[key]

        value = self.data
        raise_error = False
        for k in key.split("."):
            if isinstance(value, dict):
                try:
                    value = value[k]
                except KeyError:
                    raise_error = True
            elif isinstance(value, list):
                try:
                    value = value[int(k)]
                except (ValueError, IndexError):
                    raise_error = True
            else:
                raise_error = True

            if raise_error:
                raise KeyError(f"Key '{key}' is not present in the data")

        return value

    def __setitem__(self, key: str, value: ComponentValue):
        """
        Set a value to the internal data dict.

        Keys are expected to be strings and can indicate nested data, e.g.
        ``variable.key``.
        """
        # TODO: fix type checker errors
        assert isinstance(key, str)

        if "." not in key:
            self.data[key] = value
            return

        data = self.data
        key_list = key.split(".")
        for k in key_list[:-1]:
            if isinstance(data, dict):
                child = data.get(k, None)
            elif isinstance(data, list):
                try:
                    k = int(k)
                    child = data[k]
                except (ValueError, IndexError):
                    raise KeyError(f"Cannot set an item in a list on index '{k}'")
            else:
                raise TypeError(f"Item '{data}' does not support '{k}' key access")

            if not isinstance(child, dict | list):
                data[k] = {}

            data = data[k]

        data[key_list[-1]] = value

    def __contains__(self, key: object) -> bool:
        """
        Check if the key is present in the data container.

        This gets called via ``formio_data.get(...)`` to check if the default needs to
        be returned or not. Keys are expected to be strings taken from ``variable.key``
        fields.
        """
        assert isinstance(key, str)

        if "." not in key:
            return key in self.data

        value = self.data
        for k in key.split("."):
            if isinstance(value, dict):
                try:
                    value = value[k]
                except KeyError:
                    return False
            elif isinstance(value, list):
                try:
                    value = value[int(k)]
                except (ValueError, IndexError):
                    return False
            else:
                return False

        return True

    def __delitem__(self, key: str) -> None:
        """
        Delete an item from the internal data dict.

        Keys are expected to be strings and can indicate nested data, e.g.
        ``variable.key``.
        """
        assert isinstance(key, str)

        if "." not in key:
            del self.data[key]
            return

        path, last = key.rsplit(".", 1)
        error = KeyError(f"Key '{key}' is not present in the data")
        try:
            container = self[path]
        except KeyError:
            raise error

        if isinstance(container, dict):
            try:
                del container[last]
            except KeyError:
                raise error
        elif isinstance(container, list):
            try:
                container.pop(int(last))
            except (ValueError, IndexError):
                raise error
        else:
            raise error
