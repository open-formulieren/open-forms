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

  const PRODUCT_INPUT_NAMES = ['uuid', 'product_source', 'producttype_uuid', 'name', 'price'];

  const getFormElements = () => {
    const inputs = {};
    for (const name of PRODUCT_INPUT_NAMES) {
      inputs[name] = document.querySelector(`#id_${name}`);
    }
    return {
      ...inputs,
      information: window.tinymce?.get('id_information') ?? null,
    };
  };

  const elements = getFormElements();

  const initialProductSource = elements.product_source.value;
  // make uuid and producctype uuid readonly in terms of style (the input element has
  // already the readonly from the backend-this to avoid fast user typing)
  elements.uuid.classList.add('field-readonly');
  elements.producttype_uuid.classList.add('field-readonly');

  const setFieldsReadonly = currentSource => {
    const isExternal = currentSource !== 'local';

    // set readonly property
    elements.name.readOnly = isExternal;
    elements.price.readOnly = isExternal;
    elements.information?.mode.set(isExternal ? 'readonly' : 'design');
    // toggle readonly style
    elements.price.classList.toggle('field-readonly', isExternal);
    elements.name.classList.toggle('field-readonly', isExternal);
    elements.information.getContainer()?.classList.toggle('field-readonly', isExternal);
  };

  const onPopulateExternalProductFields = productTypeData => {
    // update the values according to the external product's retrieved data
    elements.uuid.value = productTypeData.productTypeUuid;
    elements.producttype_uuid.value = productTypeData.productTypeUuid;
    elements.name.value = productTypeData.productTypeName;
    elements.information?.setContent('');
    // TODO
    // update the price accordingly when we handle the product type price
    elements.price.value = '';
  };

  const onClearServerFieldErrors = () => {
    // input fields
    for (const field of PRODUCT_INPUT_NAMES) {
      const row = document.querySelector(`.field-${field}`);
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
    elements.product_source.value = currentSource;
    elements.uuid.value = window.crypto.randomUUID();
    elements.producttype_uuid.value = '';
    elements.name.value = '';
    elements.price.value = '';
    elements.information?.setContent('');

    const updatedFields = {...nodeProps, elements};
    renderReactWidget(updatedFields);
  };

  const onHandleProductSourceChange = event => {
    const currentSource = event.target.value;

    setFieldsReadonly(currentSource);
    onClearServerFieldErrors();
    onResetProductFields(currentSource);

    const updatedFields = {...nodeProps, elements};
    renderReactWidget(updatedFields);
  };

  const renderReactWidget = (props = {...nodeProps, elements}) => {
    root.render(
      <AppWrapper {...wrapperProps}>
        <ProductTypeField
          {...props}
          onPopulateExternalProductFields={productTypeData =>
            onPopulateExternalProductFields(productTypeData)
          }
          onResetProductFields={onResetProductFields}
          onClearServerFieldErrors={onClearServerFieldErrors}
        />
      </AppWrapper>
    );
  };

  elements.product_source?.addEventListener('change', onHandleProductSourceChange);

  setFieldsReadonly(initialProductSource);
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
