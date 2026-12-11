import {createRoot} from 'react-dom/client';
import ReactModal from 'react-modal';

import SessionStatus from '@/components/admin/SessionStatus';
import {TinyMceContext} from '@/components/admin/form_design/Context';

import AppWrapper, {getWrapperProps} from './AppWrapper';
import './design_token_values';
import setE2EMarker from './e2e-marker';
import './form-category';
import {FormCreationForm} from './form_design/form-creation-form';
import {ProducttypeForm} from './form_design/products/ProducttypeForm';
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
  const producttypeSelectNodes = document.getElementsByClassName('producttype-select-widget');
  if (!producttypeSelectNodes.length) return;

  for (const producttypeSelectNode of producttypeSelectNodes) {
    const {name, value, externalproductdisabled, apiurl} = producttypeSelectNode.dataset;
    const root = createRoot(producttypeSelectNode);

    ReactModal.setAppElement(producttypeSelectNode);

    root.render(
      <AppWrapper {...wrapperProps}>
        <ProducttypeForm
          name={name}
          value={value}
          externalProductDisabled={
            typeof externalproductdisabled === 'string'
              ? String(externalproductdisabled).trim().toLowerCase() === 'true'
              : true
          }
          producttypeApiUrl={apiurl}
        />
      </AppWrapper>
    );
  }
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
