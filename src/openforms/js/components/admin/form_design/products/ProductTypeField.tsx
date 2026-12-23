import React from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import {useImmerReducer} from 'use-immer';

import Field from '@/components/admin/forms/Field';
import {InfoIcon} from '@/components/admin/icons';

import ProductTypeSelectModal from './ProductTypeSelectModal';

export interface ProductTypeData {
  productTypeUuid: string;
  productTypeName: string;
}

interface ProductTypeState {
  modalOpen: boolean;
  productTypeData: ProductTypeData;
}

interface ProductTypeModalOpenAction {
  type: 'MODAL_OPEN';
}

interface ProductTypeModalClosedAction {
  type: 'MODAL_CLOSED';
}

interface ProductTypeModifiedAction {
  type: 'PRODUCT_TYPE_MODIFIED';
  productTypeData: ProductTypeData;
}

type ProductTypeAction =
  | ProductTypeModalOpenAction
  | ProductTypeModalClosedAction
  | ProductTypeModifiedAction;

export interface ProductTypeFieldProps {
  name: string;
  apiUrl: string;
  externalProductDisabled: string;
  elements: Record<string, HTMLInputElement>;
  onPopulateExternalProductFields: (productTypeData: ProductTypeData) => void;
  onResetProductFields: () => void;
  onClearServerFieldErrors: () => void;
}

const initialProductTypeState: ProductTypeState = {
  modalOpen: false,
  productTypeData: {
    productTypeUuid: '',
    productTypeName: '',
  },
};

function reducer(draft: ProductTypeState, action: ProductTypeAction) {
  switch (action.type) {
    case 'MODAL_OPEN':
      draft.modalOpen = true;
      break;
    case 'MODAL_CLOSED':
      draft.modalOpen = false;
      break;
    case 'PRODUCT_TYPE_MODIFIED':
      draft.productTypeData = action.productTypeData;
      break;
  }
}

export const ProductTypeField: React.FC<ProductTypeFieldProps> = ({
  name,
  apiUrl,
  externalProductDisabled,
  elements,
  onPopulateExternalProductFields,
  onResetProductFields,
  onClearServerFieldErrors,
}) => {
  const intl = useIntl();
  const [state, dispatch] = useImmerReducer(reducer, initialProductTypeState);

  const missingOpenProductConfigurationText = intl.formatMessage({
    description: 'Missing Open Product configuration info.',
    defaultMessage: 'Open Product is not configured, contact your technical administrator.',
  });
  const localSourceSelectedText = intl.formatMessage({
    description: 'Wrong source type info.',
    defaultMessage: 'The product type source is set to "local" rather than external.',
  });

  const productSourceType = elements?.product_source.value;
  const isExternal = productSourceType !== 'local';
  const productTypeSelectDisabled =
    typeof externalProductDisabled === 'string'
      ? String(externalProductDisabled).trim().toLowerCase() === 'true'
      : true;

  const selectProductTypeButtonDisabled = productTypeSelectDisabled || !isExternal;

  return (
    <Field name={name}>
      <>
        <input type="hidden" name={name} value={state.productTypeData.productTypeUuid} />
        <div className="product-type-buttons">
          <button
            type="button"
            title={intl.formatMessage({
              description: 'Select product type button title',
              defaultMessage: 'Select from external source if service configured',
            })}
            className="button button-product-type-select"
            disabled={selectProductTypeButtonDisabled}
            onClick={e => {
              e.preventDefault();
              dispatch({type: 'MODAL_OPEN'});
            }}
          >
            <FormattedMessage
              description="Product type choices modal"
              defaultMessage="Select product type"
            />
          </button>

          {selectProductTypeButtonDisabled && (
            <InfoIcon
              text={
                productTypeSelectDisabled
                  ? missingOpenProductConfigurationText
                  : localSourceSelectedText
              }
            />
          )}

          {isExternal && (
            <button
              type="button"
              title={intl.formatMessage({
                description: 'Reset form fields icon title',
                defaultMessage: 'Reset form fields',
              })}
              className="button remove-product-type"
              onClick={e => {
                dispatch({
                  type: 'PRODUCT_TYPE_MODIFIED',
                  productTypeData: {productTypeUuid: '', productTypeName: ''},
                });
                e.preventDefault();
                onResetProductFields();
              }}
            >
              <span className="hidden">
                <FormattedMessage
                  description="Reset form fields icon title"
                  defaultMessage="Reset form fields"
                />
              </span>
            </button>
          )}
        </div>

        {state.modalOpen && (
          <ProductTypeSelectModal
            productTypeApiUrl={apiUrl}
            setModalOpen={(open: boolean) => dispatch({type: open ? 'MODAL_OPEN' : 'MODAL_CLOSED'})}
            onProductTypeSelect={(productTypeUuid, productTypeName) => {
              const productTypeData = {productTypeUuid, productTypeName};
              dispatch({
                type: 'PRODUCT_TYPE_MODIFIED',
                productTypeData,
              });
              dispatch({type: 'MODAL_CLOSED'});
              onPopulateExternalProductFields(productTypeData);
              onClearServerFieldErrors();
            }}
          />
        )}
      </>
    </Field>
  );
};
