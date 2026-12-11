import React, {useMemo} from 'react';
import {FormattedMessage, useIntl} from 'react-intl';
import useAsync from 'react-use/esm/useAsync';
import {useImmer} from 'use-immer';

import Loader from 'components/admin/Loader';
import Field from 'components/admin/forms/Field';
import FormRow from 'components/admin/forms/FormRow';
import {TextInput} from 'components/admin/forms/Inputs';
import {Modal} from 'components/admin/modals';
import {ChangelistColumn, ChangelistTable} from 'components/admin/tables';
import ErrorMessage from 'components/errors/ErrorMessage';
import {get} from 'utils/fetch';

import FilterSection from '../../forms/FilterSection';
import {SEARCH_QUERY_PARAM, getFilterGroups} from './constants';
import {useDebouncedValue} from './hooks';

interface ProducttypeFiltersProps {
  search: string;
  filters: Record<string, string>;
}

interface ProducttypeSelectModalProps {
  producttypeApiUrl: string;
  modalOpen: boolean;
  setModalOpen: (modalOpen: boolean) => void;
  onProducttypeSelect: (producttypeUuid: string, producttypeName: string) => void;
}

interface ProducttypeFormChoicesProps {
  value: string;
  label: string;
}

interface ProducttypeResponseDataProps {
  results: ProducttypeFormChoicesProps[];
  errors: string[];
}

const ProducttypeSelectModal: React.FC<ProducttypeSelectModalProps> = ({
  producttypeApiUrl,
  modalOpen,
  setModalOpen,
  onProducttypeSelect,
}) => {
  const intl = useIntl();

  const [producttypeFilters, updateProducttypeFilters] = useImmer<ProducttypeFiltersProps>({
    search: '',
    filters: {},
  });

  const debouncedSearch = useDebouncedValue(producttypeFilters.search, 700);

  const queryString = useMemo(() => {
    const params = new URLSearchParams(producttypeFilters.filters);

    const search = debouncedSearch.trim();
    if (search) {
      params.set(SEARCH_QUERY_PARAM, search);
    }

    return params.toString();
  }, [producttypeFilters.filters, producttypeFilters.search, debouncedSearch]);

  const {loading, value: producttypes = {results: [], errors: []}} =
    useAsync(async (): Promise<ProducttypeResponseDataProps> => {
      const response = await get(`${producttypeApiUrl}?${queryString}`);
      if (!response.ok) {
        throw new Error('Error loading product types');
      }
      return response.data;
    }, [queryString]);

  if (loading && !producttypes) {
    return <Loader />;
  }

  const setSearch = (value: string) =>
    updateProducttypeFilters(draft => {
      draft.search = value;
    });

  const setfilters = (field: string, value: string | null) =>
    updateProducttypeFilters(draft => {
      if (value === null) delete draft.filters[field];
      else draft.filters[field] = value;
    });

  const handleClear = () =>
    updateProducttypeFilters(draft => {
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
                  description="Search producttype title"
                  defaultMessage="Search based on product type names (case insensitive results)"
                />
              }
            >
              <>
                <TextInput
                  name="search"
                  value={producttypeFilters.search}
                  onChange={(e: React.ChangeEvent<HTMLInputElement>) => setSearch(e.target.value)}
                  noVTextField
                />
              </>
            </Field>
          </FormRow>

          <FormRow>
            {producttypes.errors?.length ? (
              producttypes.errors.map((error, i) => (
                <ErrorMessage key={`producttypes-error-${i}`}>{error}</ErrorMessage>
              ))
            ) : (
              // TODO
              // This can be fixed when TS conversion is done for the ChangelistTable component
              // @ts-expect-error
              <ChangelistTable data={producttypes.results} onSelectRow={onProducttypeSelect}>
                <ChangelistColumn objProp="label">
                  <FormattedMessage
                    description="Producttype list 'name' column header"
                    defaultMessage="Name"
                  />
                </ChangelistColumn>
              </ChangelistTable>
            )}
          </FormRow>
        </div>
        <nav className="react-modal__filter-section-filters">
          <FilterSection
            title={<FormattedMessage description="Filters label" defaultMessage="Filters" />}
            groups={getFilterGroups(intl)}
            filters={producttypeFilters.filters}
            onChange={setfilters}
            onClear={handleClear}
          />
        </nav>
      </div>
    </Modal>
  );
};

export default ProducttypeSelectModal;
