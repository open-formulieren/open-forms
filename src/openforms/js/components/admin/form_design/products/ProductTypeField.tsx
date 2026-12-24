import React from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import {useImmerReducer} from 'use-immer';
import type {ImmerReducer} from 'use-immer';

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
  payload: ProductTypeData;
}

type ProductTypeAction =
  | ProductTypeModalOpenAction
  | ProductTypeModalClosedAction
  | ProductTypeModifiedAction;

export interface ProductTypeFieldProps {
  name: string;
  apiUrl: string;
  productSourceType: 'local' | 'open_product';
  productTypeSelectDisabled: boolean;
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

const reducer: ImmerReducer<ProductTypeState, ProductTypeAction> = (draft, action) => {
  switch (action.type) {
    case 'MODAL_OPEN':
      draft.modalOpen = true;
      break;
    case 'MODAL_CLOSED':
      draft.modalOpen = false;
      break;
    case 'PRODUCT_TYPE_MODIFIED':
      draft.productTypeData = action.payload;
      break;
  }
};

export const ProductTypeField: React.FC<ProductTypeFieldProps> = ({
  name,
  apiUrl,
  productSourceType,
  productTypeSelectDisabled,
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

  const isExternal = productSourceType !== 'local';

  const selectProductTypeButtonDisabled = productTypeSelectDisabled || !isExternal;

  return (
    <Field name={name}>
      <>
        <input type="hidden" name={name} value={state.productTypeData.productTypeUuid} />
        <div className="product-type-buttons">
          <button
            type="button"
            title={intl.formatMessage({
              description: 'Button title text to open the product type selection modal',
              defaultMessage: 'Select product type',
            })}
            className="button button-product-type-select"
            disabled={selectProductTypeButtonDisabled}
            onClick={e => {
              e.preventDefault();
              dispatch({type: 'MODAL_OPEN'});
            }}
          >
            <FormattedMessage
              description="Button label text to open the product type selection modal"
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
                e.preventDefault();
                dispatch({
                  type: 'PRODUCT_TYPE_MODIFIED',
                  payload: {productTypeUuid: '', productTypeName: ''},
                });
                onResetProductFields();
              }}
            >
              <span className="sr-only">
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
              const payload = {productTypeUuid, productTypeName};
              dispatch({
                type: 'PRODUCT_TYPE_MODIFIED',
                payload,
              });
              dispatch({type: 'MODAL_CLOSED'});
              onPopulateExternalProductFields(payload);
              onClearServerFieldErrors();
            }}
          />
        )}
      </>
    </Field>
  );
};
