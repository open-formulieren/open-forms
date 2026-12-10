import {Formik} from 'formik';
import {useContext} from 'react';
import {FormattedMessage, useIntl} from 'react-intl';

import {FormContext} from '@/components/admin/form_design/Context';
import {SubmitAction} from '@/components/admin/forms/ActionButton';
import Fieldset from '@/components/admin/forms/Fieldset';
import FormRow from '@/components/admin/forms/FormRow';
import SubmitRow from '@/components/admin/forms/SubmitRow';
import {FormModal} from '@/components/admin/modals';

import AdditionalFormConfigurationField from './AdditionalFormConfigurationField';
import FormConfigurationField from './FormConfigurationField';
import RemoveSensitiveContentField from './RemoveSensitiveContentField';
import type {AdditionalFormConfigurationTypes, FormConfigurationTypes} from './types';
import {
  useAdditionalFormConfigurationOptions,
  useFormConfigurationOptions,
} from './useExportOptions';

type FormExportOptions = {
  removeSensitiveContent: boolean;
  formConfiguration: FormConfigurationTypes[];
  additionalFormConfiguration: AdditionalFormConfigurationTypes[];
};

interface ExportOptionsModalProps {
  isOpen: boolean;
  onSubmit: (exportOptions: FormExportOptions) => void;
  onCloseModal: () => void;
}

const ExportOptionsModal: React.FC<ExportOptionsModalProps> = ({
  isOpen,
  onSubmit,
  onCloseModal,
}) => {
  const {form, registrationBackends, components, formVariables} = useContext(FormContext);
  const intl = useIntl();
  const formConfigurationOptions = useFormConfigurationOptions(
    form,
    registrationBackends,
    formVariables
  );
  const additionalFormConfigurationOptions = useAdditionalFormConfigurationOptions(
    form,
    components
  );

  const hasFormConfigurationOptions = formConfigurationOptions.length > 0;
  const hasAdditionalFormConfigurationOptions = additionalFormConfigurationOptions.length > 0;

  return (
    <FormModal
      isOpen={isOpen}
      title={
        <FormattedMessage
          defaultMessage="Export options"
          description="Form export options modal title"
        />
      }
      closeModal={onCloseModal}
      extraModifiers={['large']}
    >
      <Formik<FormExportOptions>
        initialValues={{
          removeSensitiveContent: true,
          formConfiguration: formConfigurationOptions,
          additionalFormConfiguration: [],
        }}
        onSubmit={(values, actions) => {
          onSubmit(values);
          actions.setSubmitting(false);
          onCloseModal();
        }}
      >
        {({handleSubmit}) => (
          <>
            <Fieldset
              title={
                <FormattedMessage
                  defaultMessage="Organisation specific"
                  description="Form export 'organisation specific' options fieldset title"
                />
              }
            >
              <FormRow>
                <RemoveSensitiveContentField name="removeSensitiveContent" />
              </FormRow>
            </Fieldset>

            {hasFormConfigurationOptions || hasAdditionalFormConfigurationOptions ? (
              <Fieldset
                title={
                  <FormattedMessage
                    defaultMessage="Export file content"
                    description="Form export 'export file content' options fieldset title"
                  />
                }
              >
                {hasFormConfigurationOptions && (
                  <FormRow>
                    <FormConfigurationField
                      name="formConfiguration"
                      options={formConfigurationOptions}
                    />
                  </FormRow>
                )}
                {hasAdditionalFormConfigurationOptions && (
                  <FormRow>
                    <AdditionalFormConfigurationField
                      name="additionalFormConfiguration"
                      options={additionalFormConfigurationOptions}
                    />
                  </FormRow>
                )}
              </Fieldset>
            ) : null}

            <SubmitRow isDefault>
              <SubmitAction
                text={intl.formatMessage({
                  defaultMessage: 'Export form',
                  description: 'Form export options modal submit button text',
                })}
                onClick={event => {
                  event.preventDefault();
                  handleSubmit(event);
                }}
              />
            </SubmitRow>
          </>
        )}
      </Formik>
    </FormModal>
  );
};

export default ExportOptionsModal;
