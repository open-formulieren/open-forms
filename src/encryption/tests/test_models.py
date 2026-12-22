from django.test import TestCase

from ..models import TestModel


class EncryptionTests(TestCase):
    def test_saving_and_loading_charfield(self):
        TestModel.objects.create(bsn="111222333")

        model = TestModel.objects.get()
        print(model.bsn)

    def test_saving_and_loading_json_field(self):
        TestModel.objects.create(data={"bsn": "111222333", "age": 50})

        model = TestModel.objects.get()
        print(model.data)
