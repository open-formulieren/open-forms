import React, {useEffect, useState} from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import {useImmer} from 'use-immer';

import Field from 'components/admin/forms/Field';

import {InfoIcon} from '@/components/admin/icons';

import ProducttypeSelectModal from './ProducttypeSelectModal';

interface ProducttypeDataProps {
  producttypeUuid: string;
  producttypeName: string;
}

interface ProducttypeFormProps {
  name: string;
  externalProductDisabled: boolean;
  producttypeApiUrl: string;
}

export const ProducttypeForm: React.FC<ProducttypeFormProps> = ({
  name,
  externalProductDisabled,
  producttypeApiUrl,
}) => {
  const intl = useIntl();

  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [productSource, setProductSource] = useState<string>('local');
  const [producttypeData, updateProducttypeData] = useImmer<ProducttypeDataProps>({
    producttypeUuid: '',
    producttypeName: '',
  });

  const externalProductInfoText = intl.formatMessage({
    description:
      'Info message that informs the user can only select a producctype when OpenProduct is configured.',
    defaultMessage: 'Open Product service must be configured.',
  });

  const updateExternalProducttypeData = (producttypeUuid: string, producttypeName: string) =>
    updateProducttypeData(draft => {
      draft.producttypeUuid = producttypeUuid;
      draft.producttypeName = producttypeName;
    });

  const clearServerFieldErrors = () => {
    // input fields
    const fields = ['uuid', 'price', 'name', 'producttype_uuid'];
    for (const field of fields) {
      const row = document.querySelector(`.field-${field}`);
      if (!row) continue;

      row.classList.remove('errors');
      for (const error of row.querySelectorAll('.errorlist')) {
        error.remove();
      }
    }

    // generic error messages
    for (const genericErrorClass of [
      document.querySelector('.nonfield'),
      document.querySelector('.errornote'),
    ])
      genericErrorClass?.remove();
  };

  useEffect(() => {
    // get all the form fields/elements
    const uuidElement = (document.getElementById('id_uuid') as HTMLInputElement) || null;
    const productSourceElement =
      (document.getElementById('id_product_source') as HTMLSelectElement) || null;
    const producttypeUuidElement =
      (document.getElementById('id_producttype_uuid') as HTMLInputElement) || null;
    const nameElement = (document.getElementById('id_name') as HTMLInputElement) || null;
    const priceElement = (document.getElementById('id_price') as HTMLInputElement) || null;
    // @ts-expect-error
    const informationEditor = window.tinymce?.get('id_information');

    setProductSource(productSourceElement.value);

    // make uuid and producctype uuid readonly in terms of style (the input element has
    // already the readonly from the backend-this to avoid fast user typing)
    uuidElement.classList.add('field-readonly');
    producttypeUuidElement.classList.add('field-readonly');

    // name, price and information should not be set by the user when product is external
    if (productSource !== 'local') {
      nameElement.readOnly = true;
      priceElement.readOnly = true;
      informationEditor.mode.set('readonly');
      priceElement.classList.add('field-readonly');
      nameElement.classList.add('field-readonly');
      informationEditor.getContainer().classList.add('field-readonly');
    }

    const handleUpdateForProduct = (productSourceValue: string) => {
      setProductSource(productSourceValue);

      if (productSourceValue !== 'local') {
        // update the values according to the external product's retrieved data
        uuidElement.value = producttypeData.producttypeUuid;
        producttypeUuidElement.value = producttypeData.producttypeUuid;
        nameElement.value = producttypeData.producttypeName;
        informationEditor.setContent('');
        // TODO
        // update the price accordingly when we handle the producttype price
        priceElement.value = '';

        // set auto populated fields to readonly
        nameElement.readOnly = true;
        priceElement.readOnly = true;
        informationEditor.mode.set('readonly');

        // add readonly style
        priceElement.classList.add('field-readonly');
        nameElement.classList.add('field-readonly');
        informationEditor.getContainer().classList.add('field-readonly');
      } else {
        // update the values for local products
        uuidElement.value = window.crypto.randomUUID();
        producttypeUuidElement.value = '';
        nameElement.value = '';
        priceElement.value = '';

        // reset readonly mode
        nameElement.readOnly = false;
        priceElement.readOnly = false;
        informationEditor.mode.set('design');

        // remove readonly style
        priceElement.classList.remove('field-readonly');
        nameElement.classList.remove('field-readonly');
        informationEditor.getContainer().classList.remove('field-readonly');
      }
    };

    productSourceElement?.addEventListener('change', event => {
      // update the rest of the fields according to the type of product
      const value = (event.currentTarget as HTMLSelectElement).value;
      handleUpdateForProduct(value);
      // clear the errors since the user will update the form fields when the product
      // source type is changed
      clearServerFieldErrors();
    });

    if (producttypeData.producttypeUuid) {
      // clear the errors from previous producttype selection
      if (producttypeUuidElement.value !== producttypeData.producttypeUuid) {
        clearServerFieldErrors();
      }

      handleUpdateForProduct(productSource);
    }
  }, [productSource, producttypeData]);

  const resetFormFields = () => {
    setProductSource('local');
    clearServerFieldErrors();

    const uuidElement = (document.getElementById('id_uuid') as HTMLInputElement) || null;
    const productSourceElement =
      (document.getElementById('id_product_source') as HTMLSelectElement) || null;
    const producttypeUuidElement =
      (document.getElementById('id_producttype_uuid') as HTMLInputElement) || null;
    const nameElement = (document.getElementById('id_name') as HTMLInputElement) || null;
    const priceElement = (document.getElementById('id_price') as HTMLInputElement) || null;
    // @ts-expect-error
    const informationEditor = window.tinymce?.get('id_information');

    // update the values according to the external product's retrieved data
    productSourceElement.value = 'local';
    uuidElement.value = window.crypto.randomUUID();
    producttypeUuidElement.value = '';
    nameElement.value = '';
    priceElement.value = '';
    informationEditor.setContent('');

    // reset readonly mode
    nameElement.readOnly = false;
    priceElement.readOnly = false;
    informationEditor.mode.set('design');

    // remove readonly style
    priceElement.classList.remove('field-readonly');
    nameElement.classList.remove('field-readonly');
    informationEditor.getContainer().classList.remove('field-readonly');
  };

  return (
    <Field name={name}>
      <>
        <input type="hidden" name={name} value={producttypeData.producttypeUuid} />
        <div className="producttype-buttons">
          <button
            type="button"
            className="button button-producttype-select"
            disabled={externalProductDisabled || productSource === 'local'}
            onClick={e => {
              e.preventDefault();
              setModalOpen(true);
            }}
          >
            <FormattedMessage
              description="Producttype choices modal"
              defaultMessage="Select from external source"
            />
          </button>
          {!!externalProductDisabled && <InfoIcon text={externalProductInfoText} />}

          <button
            type="button"
            className="button remove-producttype"
            onClick={e => {
              e.preventDefault();
              resetFormFields();
            }}
          />
        </div>

        {modalOpen && (
          <ProducttypeSelectModal
            producttypeApiUrl={producttypeApiUrl}
            modalOpen={modalOpen}
            setModalOpen={setModalOpen}
            onProducttypeSelect={(producttypeUuid, producttypeName) => {
              updateExternalProducttypeData(producttypeUuid, producttypeName);
              setModalOpen(false);
            }}
          />
        )}
      </>
    </Field>
  );
};
