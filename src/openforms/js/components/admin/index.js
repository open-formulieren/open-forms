import {createRoot} from 'react-dom/client';
import ReactModal from 'react-modal';

import SessionStatus from '@/components/admin/SessionStatus';
import {TinyMceContext} from '@/components/admin/form_design/Context';

import AppWrapper, {getWrapperProps} from './AppWrapper';
import './design_token_values';
import setE2EMarker from './e2e-marker';
import './form-category';
import {FormCreationForm} from './form_design/form-creation-form';
import {ProductTypeField} from './form_design/products/ProductTypeField';
import FormVersionsTable from './form_versions/FormVersionsTable';
import './plugin_configuration';

const mountForm = wrapperProps => {
  const formCreationFormNodes = document.getElementsByClassName('react-form-create');
  if (!formCreationFormNodes.length) return;

  ReactModal.setAppElement(formCreationFormNodes);
  for (const formCreationFormNode of formCreationFormNodes) {
    const {csrftoken, formUuid, formUrl, tinymceUrl, formHistoryUrl, outgoingRequestsUrl} =
      formCreationFormNode.dataset;

    const root = createRoot(formCreationFormNode);

    root.render(
      // Immer updates crash when using strict mode due to mutations being made by formio (?).
      // Strict mode is likely only viable once we've simplified the code substantially.
      <AppWrapper {...wrapperProps} csrftoken={csrftoken} strict={false}>
        <TinyMceContext.Provider value={tinymceUrl}>
          <FormCreationForm
            formUuid={formUuid}
            formUrl={formUrl}
            formHistoryUrl={formHistoryUrl}
            outgoingRequestsUrl={outgoingRequestsUrl}
          />
        </TinyMceContext.Provider>
      </AppWrapper>
    );
  }
};

const mountFormVersions = wrapperProps => {
  const formVersionsNodes = document.getElementsByClassName('react-form-versions-table');
  if (!formVersionsNodes.length) return;

  for (const formVersionsNode of formVersionsNodes) {
    const {formUuid, csrftoken, currentRelease} = formVersionsNode.dataset;
    const root = createRoot(formVersionsNode);

    root.render(
      <AppWrapper {...wrapperProps} csrftoken={csrftoken}>
        <FormVersionsTable formUuid={formUuid} currentRelease={currentRelease} />
      </AppWrapper>
    );
  }
};

const mountSessionStatus = wrapperProps => {
  const nodes = document.querySelectorAll('.react-session-status');
  for (const node of nodes) {
    const root = createRoot(node);
    root.render(
      <AppWrapper {...wrapperProps}>
        <SessionStatus />
      </AppWrapper>
    );
  }
};

const mountProductTypeSelectField = wrapperProps => {
  const productTypeSelectNode = document.querySelector(
    '.flex-container .product-type-select-widget'
  );
  if (!productTypeSelectNode) return;

  const nodeProps = productTypeSelectNode.dataset;
  const root = createRoot(productTypeSelectNode);

  const main = document.getElementById('content-main');
  ReactModal.setAppElement(main);

  const uuidInput = document.querySelector('[name="uuid"]');
  const productSourceSelect = document.querySelector('[name="product_source"]');
  const productTypeUuidInput = document.querySelector('[name="producttype_uuid"]');
  const nameInput = document.querySelector('[name="name"]');
  const priceInput = document.querySelector('[name="price"]');
  const informationInput = window.tinymce?.get('id_information');

  // make uuid and producctype uuid readonly in terms of style (the input element has
  // already the readonly from the backend-this to avoid fast user typing)
  uuidInput.classList.add('field-readonly');
  productTypeUuidInput.classList.add('field-readonly');

  // selecting an external product type should be disabled when no valid configuration
  // exists in the backend
  const productTypeSelectDisabled =
    typeof nodeProps.externalProductDisabled === 'string'
      ? String(nodeProps.externalProductDisabled).trim().toLowerCase() === 'true'
      : true;

  const setFieldsReadonly = currentSource => {
    const isExternal = currentSource !== 'local';

    // set readonly property
    nameInput.readOnly = isExternal;
    priceInput.readOnly = isExternal;
    informationInput?.mode.set(isExternal ? 'readonly' : 'design');
    // toggle readonly style
    priceInput.classList.toggle('field-readonly', isExternal);
    nameInput.classList.toggle('field-readonly', isExternal);
    informationInput.getContainer()?.classList.toggle('field-readonly', isExternal);
  };

  const onPopulateExternalProductFields = productTypeData => {
    // update the values according to the external product's retrieved data
    uuidInput.value = productTypeData.productTypeUuid;
    productTypeUuidInput.value = productTypeData.productTypeUuid;
    nameInput.value = productTypeData.productTypeName;
    informationInput?.setContent('');
    // TODO
    // update the price accordingly when we handle the product type price
    priceInput.value = '';
  };

  const onClearServerFieldErrors = () => {
    // input fields
    for (const field of [
      uuidInput,
      productSourceSelect,
      productTypeUuidInput,
      priceInput,
      nameInput,
    ]) {
      const row = field?.closest('.form-row');
      if (!row) continue;

      row.classList.remove('errors');
      for (const error of row.querySelectorAll('.errorlist')) {
        error.remove();
      }
    }

    // generic error messages
    for (const genericErrorElement of document.querySelectorAll('.nonfield, .errornote'))
      genericErrorElement.remove();
  };

  const onResetProductFields = (currentSource = 'local') => {
    onClearServerFieldErrors();

    // update form fields values for local products
    productSourceSelect.value = currentSource;
    uuidInput.value = window.crypto.randomUUID();
    productTypeUuidInput.value = '';
    nameInput.value = '';
    priceInput.value = '';
    informationInput?.setContent('');

    renderReactWidget();
  };

  const onHandleProductSourceChange = event => {
    const currentSource = event.target.value;

    setFieldsReadonly(currentSource);
    onClearServerFieldErrors();
    onResetProductFields(currentSource);

    renderReactWidget();
  };

  const renderReactWidget = (props = {...nodeProps}) => {
    root.render(
      <AppWrapper {...wrapperProps}>
        <ProductTypeField
          {...props}
          productSourceType={productSourceSelect.value}
          productTypeSelectDisabled={productTypeSelectDisabled}
          onPopulateExternalProductFields={productTypeData =>
            onPopulateExternalProductFields(productTypeData)
          }
          onResetProductFields={onResetProductFields}
          onClearServerFieldErrors={onClearServerFieldErrors}
        />
      </AppWrapper>
    );
  };

  productSourceSelect?.addEventListener('change', onHandleProductSourceChange);

  setFieldsReadonly(productSourceSelect.value);
  renderReactWidget();
};

const bootstrapApplication = async () => {
  const wrapperProps = await getWrapperProps();
  mountSessionStatus(wrapperProps);
  mountForm(wrapperProps);
  mountFormVersions(wrapperProps);
  mountProductTypeSelectField(wrapperProps);
};

bootstrapApplication();

// this must be the last call in the script, as we rely on the marker being absent
// to detect crashes in the JS via E2E integration tests
setE2EMarker();
