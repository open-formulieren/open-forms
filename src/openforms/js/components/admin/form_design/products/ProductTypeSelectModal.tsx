import React, {useMemo} from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import useAsync from 'react-use/esm/useAsync';
import type {ImmerReducer} from 'use-immer';
import {useImmerReducer} from 'use-immer';

import ErrorMessage from 'components/errors/ErrorMessage';

import Loader from '@/components/admin/Loader';
import Field from '@/components/admin/forms/Field';
import FilterSection from '@/components/admin/forms/FilterSection';
import FormRow from '@/components/admin/forms/FormRow';
import {TextInput} from '@/components/admin/forms/Inputs';
import {Modal} from '@/components/admin/modals';
import {ChangelistColumn, ChangelistTable} from '@/components/admin/tables';
import {useDebouncedValue} from '@/hooks/useDebouncedValue';
import {get} from '@/utils/fetch';

import {getFilterGroups} from './FilterGroups';
import {SEARCH_QUERY_PARAM} from './constants';

interface ProductTypeFilters {
  search: string;
  filters: Record<string, string>;
}

interface ProductTypeResponseData {
  value: string;
  label: string;
}

interface ProductTypeSelectModalProps {
  productTypeApiUrl: string;
  setModalOpen: (modalOpen: boolean) => void;
  onProductTypeSelect: (productTypeUuid: string, productTypeName: string) => void;
}

interface ProductTypeResultsProps {
  hasError: boolean;
  productTypes: ProductTypeResponseData[];
  onProductTypeSelect: (productTypeUuid: string, productTypeName: string) => void;
}

type Action =
  | {
      type: 'UPDATE_FILTER';
      payload: {name: string; value: string | null};
    }
  | {
      type: 'RESET';
    };

const ProductTypeResults: React.FC<ProductTypeResultsProps> = ({
  hasError,
  productTypes,
  onProductTypeSelect,
}) => {
  return (
    <>
      {hasError ? (
        <ErrorMessage>
          <FormattedMessage
            description="External product type API error"
            defaultMessage="There was an unknown problem retrieving the product type from the external source. Please check the service configuration"
          />
        </ErrorMessage>
      ) : (
        // TODO
        // This can be fixed when TS conversion is done for the ChangelistTable component
        // @ts-expect-error
        <ChangelistTable data={productTypes} onSelectRow={onProductTypeSelect}>
          <ChangelistColumn objProp="label">
            <FormattedMessage
              description="Product type list 'name' column header"
              defaultMessage="Name"
            />
          </ChangelistColumn>
        </ChangelistTable>
      )}
    </>
  );
};

const INITIAL_STATE: ProductTypeFilters = {search: '', filters: {}};

const reducer: ImmerReducer<ProductTypeFilters, Action> = (draft, action) => {
  switch (action.type) {
    case 'UPDATE_FILTER': {
      const {name, value} = action.payload;
      if (value === null) {
        delete draft.filters[name];
      } else {
        draft.filters[name] = value;
      }
      return draft;
    }
    case 'RESET': {
      return INITIAL_STATE;
    }
    default: {
      const exhaustiveCheck: never = action;
      throw new Error(`Unhandled action: ${exhaustiveCheck}`);
    }
  }
};

const ProductTypeSelectModal: React.FC<ProductTypeSelectModalProps> = ({
  productTypeApiUrl,
  setModalOpen,
  onProductTypeSelect,
}) => {
  const intl = useIntl();
  const [filters, dispatch] = useImmerReducer<ProductTypeFilters, Action>(reducer, INITIAL_STATE);

  const debouncedSearch = useDebouncedValue(filters.search, 700);

  const queryString = useMemo(() => {
    const params = new URLSearchParams(filters.filters);

    const search = debouncedSearch.trim();
    if (search) {
      params.set(SEARCH_QUERY_PARAM, search);
    }

    return params.toString();
  }, [filters.filters, filters.search, debouncedSearch]);

  const {
    loading,
    error,
    value: productTypes = [],
  } = useAsync(async (): Promise<ProductTypeResponseData[]> => {
    const response = await get(`${productTypeApiUrl}?${queryString}`, {}, true);
    return response.data;
  }, [queryString]);

  const hasError = error !== undefined;

  return (
    <Modal
      isOpen
      title={
        <FormattedMessage
          description="Select a product type modal title"
          defaultMessage="Select a product type"
        />
      }
      contentModifiers={['large']}
      closeModal={() => setModalOpen(false)}
    >
      <div className="react-modal__filter-section">
        <div className="react-modal__filter-section-data">
          <FormRow>
            <Field
              name="search"
              helpText={
                <FormattedMessage
                  description="Search product type title"
                  defaultMessage="Search based on product type names (case insensitive results)"
                />
              }
            >
              <>
                <TextInput
                  name="search"
                  value={filters.search}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) =>
                    dispatch({
                      type: 'UPDATE_FILTER',
                      payload: {name: 'search', value: e.target.value},
                    })
                  }
                  noVTextField
                />
              </>
            </Field>
          </FormRow>

          <FormRow>
            {loading ? (
              <Loader />
            ) : (
              <ProductTypeResults
                hasError={hasError}
                productTypes={productTypes}
                onProductTypeSelect={onProductTypeSelect}
              />
            )}
          </FormRow>
        </div>
        <nav className="react-modal__filter-section-filters">
          <FilterSection
            title={<FormattedMessage description="Filters label" defaultMessage="Filters" />}
            groups={getFilterGroups(intl)}
            filters={filters.filters}
            onChange={(field, value) =>
              dispatch({type: 'UPDATE_FILTER', payload: {name: field, value: value}})
            }
            onClear={() => dispatch({type: 'RESET'})}
          />
        </nav>
      </div>
    </Modal>
  );
};

export default ProductTypeSelectModal;
