import React, {useMemo, useState} from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import useAsync from 'react-use/esm/useAsync';
import {useImmer} from 'use-immer';

import Loader from '@/components/admin/Loader';
import Field from '@/components/admin/forms/Field';
import FilterSection from '@/components/admin/forms/FilterSection';
import FormRow from '@/components/admin/forms/FormRow';
import {TextInput} from '@/components/admin/forms/Inputs';
import {Modal} from '@/components/admin/modals';
import {ChangelistColumn, ChangelistTable} from '@/components/admin/tables';
import ErrorMessage from '@/components/errors/ErrorMessage';
import {useDebouncedValue} from '@/hooks/useDebouncedValue';
import {get} from '@/utils/fetch';

import {SEARCH_QUERY_PARAM, getFilterGroups} from './constants';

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
  modalOpen: boolean;
  setModalOpen: (modalOpen: boolean) => void;
  onProductTypeSelect: (productTypeUuid: string, productTypeName: string) => void;
}

interface ProductTypeResultsProps {
  hasError: boolean;
  productTypes: ProductTypeResponseData[];
  onProductTypeSelect: (productTypeUuid: string, productTypeName: string) => void;
}

const ProductTypeResults: React.FC<ProductTypeResultsProps> = ({
  hasError,
  productTypes,
  onProductTypeSelect,
}) => {
  return (
    <>
      {hasError ? (
        <ErrorMessage key="product-types-error">
          {
            'There was an unknown problem retrieving the product type from the external source. Please check the service configuration.'
          }
        </ErrorMessage>
      ) : (
        // TODO
        // This can be fixed when TS conversion is done for the ChangelistTable component
        // @ts-expect-error */}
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

const ProductTypeSelectModal: React.FC<ProductTypeSelectModalProps> = ({
  productTypeApiUrl,
  modalOpen,
  setModalOpen,
  onProductTypeSelect,
}) => {
  const intl = useIntl();

  const [hasError, setHasError] = useState<boolean>(false);
  const [productTypeFilters, updateProductTypeFilters] = useImmer<ProductTypeFilters>({
    search: '',
    filters: {},
  });

  const debouncedSearch = useDebouncedValue(productTypeFilters.search, 700);

  const queryString = useMemo(() => {
    const params = new URLSearchParams(productTypeFilters.filters);

    const search = debouncedSearch.trim();
    if (search) {
      params.set(SEARCH_QUERY_PARAM, search);
    }

    return params.toString();
  }, [productTypeFilters.filters, productTypeFilters.search, debouncedSearch]);

  const {loading, value: productTypes = []} = useAsync(async (): Promise<
    ProductTypeResponseData[]
  > => {
    const response = await get(`${productTypeApiUrl}?${queryString}`);
    if (!response.ok) {
      setHasError(true);
      throw new Error('Failed to load the available product types');
    }
    return response.data;
  }, [queryString]);

  const setSearch = (value: string) =>
    updateProductTypeFilters(draft => {
      draft.search = value;
    });

  const setfilters = (field: string, value: string | null) =>
    updateProductTypeFilters(draft => {
      if (value === null) {
        delete draft.filters[field];
      } else {
        draft.filters[field] = value;
      }
    });

  const handleClear = () =>
    updateProductTypeFilters(draft => {
      draft.search = '';
      draft.filters = {};
    });

  return (
    <Modal
      isOpen={modalOpen}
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
                  value={productTypeFilters.search}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => setSearch(e.target.value)}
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
            filters={productTypeFilters.filters}
            onChange={setfilters}
            onClear={handleClear}
          />
        </nav>
      </div>
    </Modal>
  );
};

export default ProductTypeSelectModal;
