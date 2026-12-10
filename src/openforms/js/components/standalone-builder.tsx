import type {AnyComponentSchema} from '@open-formulieren/types';
import {createRoot} from 'react-dom/client';
import ReactModal from 'react-modal';

import AppWrapper, {getWrapperProps} from 'components/admin/AppWrapper';

import {FormContext} from '@/components/admin/form_design/Context';
import FormBuilder from '@/components/admin/form_design/FormBuilder';
import {onLoaded} from '@/utils/dom';

const FORM_TYPES = ['regular', 'appointment', 'single_step'] as const;

const isKnownFormType = (value: string): value is (typeof FORM_TYPES)[number] =>
  // @ts-expect-error the type guard provides the narrowing
  FORM_TYPES.includes(value);

interface FormSchema {
  display: 'form';
  components: AnyComponentSchema[];
}

onLoaded(async () => {
  const nodes = document.querySelectorAll<HTMLDivElement>('.form-builder');
  if (!nodes.length) return;

  // outermost container in the django admin that includes headers etc.
  const container = document.getElementById('container')!;
  ReactModal.setAppElement(container);

  const wrapperProps = await getWrapperProps();

  for (const node of nodes) {
    // TODO: parse dom values with zod for type-safety & runtime validation
    const {formType: _formType = 'regular'} = node.dataset;
    const formType = isKnownFormType(_formType) ? _formType : 'regular';

    const configurationInput = node.querySelector<HTMLInputElement>(
      '.form-builder__configuration-input'
    )!;
    const components: AnyComponentSchema[] =
      (JSON.parse(configurationInput.value) || {}).components ?? [];

    // declared outside of the component tree so that it has a stable identity without
    // needing useCallback
    const onChange = (newConfiguration: FormSchema) => {
      configurationInput.value = JSON.stringify(newConfiguration);
    };

    const root = createRoot(node.querySelector('.form-builder__container')!);
    root.render(
      <AppWrapper {...wrapperProps}>
        {/* Set up mock context for the standalone editors */}
        <FormContext.Provider
          value={{
            form: {
              url: '',
              uuid: '',
              type: formType,
              payment: {backend: '', options: {}},
              product: null,
              showProductDetails: false,
              authBackends: [],
            },
            components: {},
            formSteps: [],
            formDefinitions: [],
            reusableFormDefinitionsLoaded: true,
            formVariables: [],
            staticVariables: [],
            registrationPluginsVariables: [],
            registrationBackends: [],
            plugins: {},
            languages: [],
            translationEnabled: false,
            updateComponents: () => {},
          }}
        >
          <FormBuilder initialComponents={components} onChange={onChange} />
        </FormContext.Provider>
      </AppWrapper>
    );
  }
});
