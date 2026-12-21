import React, {useEffect, useState} from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import type {Editor} from 'tinymce';
import {useImmer} from 'use-immer';

import Field from '@/components/admin/forms/Field';
import {InfoIcon} from '@/components/admin/icons';

import ProductTypeSelectModal from './ProductTypeSelectModal';

// the value property of the HTMLInputElement interface represents the current value of
// the element as a string. So, if we want to be specific about our available values we
// have to cast the value where it's used.
type ProductSource = 'local' | 'open_product';

const INPUT_NAMES = ['uuid', 'product_source', 'producttype_uuid', 'name', 'price'] as const;

interface ProductTypeData {
  productTypeUuid: string;
  productTypeName: string;
}

interface ProductTypeFieldProps {
  name: string;
  externalProductDisabled: boolean;
  productTypeApiUrl: string;
}

export const ProductTypeField: React.FC<ProductTypeFieldProps> = ({
  name,
  externalProductDisabled,
  productTypeApiUrl,
}) => {
  const intl = useIntl();

  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [productSource, setProductSource] = useState<ProductSource | undefined>(undefined);
  const [productTypeData, updateProductTypeData] = useImmer<ProductTypeData>({
    productTypeUuid: '',
    productTypeName: '',
  });

  const externalProductInfoText = intl.formatMessage({
    description: 'External product type info text.',
    defaultMessage: 'Open Product service must be configured.',
  });

  const updateExternalProductTypeData = (productTypeUuid: string, productTypeName: string) =>
    updateProductTypeData(draft => {
      draft.productTypeUuid = productTypeUuid;
      draft.productTypeName = productTypeName;
    });

  const clearServerFieldErrors = () => {
    // input fields
    for (const field of INPUT_NAMES) {
      const row = document.querySelector(`.field-${field}`);
      if (!row) continue;

      row.classList.remove('errors');
      for (const error of row.querySelectorAll('.errorlist')) {
        error.remove();
      }
    }

    // generic error messages
    for (const genericErrorElement of [
      document.querySelector('.nonfield'),
      document.querySelector('.errornote'),
    ])
      genericErrorElement?.remove();
  };

  const getFormElements = () => {
    const inputs = {} as Record<(typeof INPUT_NAMES)[number], HTMLInputElement>;
    for (const name of INPUT_NAMES) {
      inputs[name] = document.querySelector(`#id_${name}`)!;
    }
    return {
      ...inputs,
      information: window.tinymce?.get('id_information') ?? null,
    };
  };

  const populateExternalProductFields = (
    elements: Record<(typeof INPUT_NAMES)[number], HTMLInputElement> & {
      information: Editor | null;
    }
  ) => {
    // update the values according to the external product's retrieved data
    elements.uuid.value = productTypeData.productTypeUuid;
    elements.producttype_uuid.value = productTypeData.productTypeUuid;
    elements.name.value = productTypeData.productTypeName;
    elements.information?.setContent('');
    // TODO
    // update the price accordingly when we handle the product type price
    elements.price.value = '';
  };

  const setFieldsReadonly = (
    isExternal: boolean,
    elements: Record<(typeof INPUT_NAMES)[number], HTMLInputElement> & {
      information: Editor | null;
    }
  ) => {
    // set autopopulated fields
    elements.name.readOnly = isExternal;
    elements.price.readOnly = isExternal;
    elements.information?.mode.set(isExternal ? 'readonly' : 'design');
    // toggle readonly style
    elements.price.classList.toggle('field-readonly', isExternal);
    elements.name.classList.toggle('field-readonly', isExternal);
    elements.information?.getContainer().classList.toggle('field-readonly', isExternal);
  };

  const resetLocalProductFields = () => {
    clearServerFieldErrors();
    updateExternalProductTypeData('', '');
    setProductSource('local');

    const elements = getFormElements();

    // update form fields values for local products
    elements.product_source.value = 'local';
    elements.uuid.value = window.crypto.randomUUID();
    elements.producttype_uuid.value = '';
    elements.name.value = '';
    elements.price.value = '';
    elements.information?.setContent('');

    setFieldsReadonly(false, elements);
  };

  useEffect(() => {
    const productSourceElement = document.querySelector<HTMLInputElement>('#id_product_source')!;
    setProductSource(productSourceElement.value as ProductSource);
  });

  useEffect(() => {
    const elements = getFormElements();

    // make uuid and producctype uuid readonly in terms of style (the input element has
    // already the readonly from the backend-this to avoid fast user typing)
    elements.uuid.classList.add('field-readonly');
    elements.producttype_uuid.classList.add('field-readonly');

    setFieldsReadonly(productSource !== 'local', elements);

    const handleProductSourceChange = (event: Event) => {
      const newProductSource = (event.currentTarget as HTMLSelectElement).value;
      const isExternal = newProductSource !== 'local';

      setProductSource(newProductSource as ProductSource);

      if (isExternal) {
        populateExternalProductFields(elements);
      } else {
        resetLocalProductFields();
      }

      setFieldsReadonly(isExternal, elements);
      clearServerFieldErrors();
    };

    elements.product_source?.addEventListener('change', handleProductSourceChange);

    if (productTypeData.productTypeUuid) {
      if (elements.producttype_uuid.value !== productTypeData.productTypeUuid) {
        clearServerFieldErrors();
      }

      populateExternalProductFields(elements);
    }

    return () => {
      elements.product_source?.removeEventListener('change', handleProductSourceChange);
    };
  }, [productSource, productTypeData]);

  return (
    <Field name={name}>
      <>
        <input type="hidden" name={name} value={productTypeData.productTypeUuid} />
        <div className="product-type-buttons">
          <button
            type="button"
            title={intl.formatMessage({
              description: 'Select product type button title',
              defaultMessage: 'Select from external source if service configured',
            })}
            className="button button-product-type-select"
            disabled={externalProductDisabled || productSource === 'local'}
            onClick={e => {
              e.preventDefault();
              setModalOpen(true);
            }}
          >
            <FormattedMessage
              description="Product type choices modal"
              defaultMessage="Select from external source"
            />
          </button>
          {externalProductDisabled && <InfoIcon text={externalProductInfoText} />}

          {productSource !== 'local' && (
            <button
              type="button"
              title={intl.formatMessage({
                description: 'Reset form fields icon title',
                defaultMessage: 'Reset form fields',
              })}
              className="button remove-product-type"
              onClick={e => {
                e.preventDefault();
                resetLocalProductFields();
              }}
            />
          )}
        </div>

        {modalOpen && (
          <ProductTypeSelectModal
            productTypeApiUrl={productTypeApiUrl}
            modalOpen={modalOpen}
            setModalOpen={setModalOpen}
            onProductTypeSelect={(productTypeUuid, productTypeName) => {
              updateExternalProductTypeData(productTypeUuid, productTypeName);
              setModalOpen(false);
            }}
          />
        )}
      </>
    </Field>
  );
};
