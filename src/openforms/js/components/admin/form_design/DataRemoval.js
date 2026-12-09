import PropTypes from 'prop-types';
import React from 'react';
import {FormattedMessage, defineMessage, useIntl} from 'react-intl';

import Field from 'components/admin/forms/Field';
import Fieldset from 'components/admin/forms/Fieldset';
import FormRow from 'components/admin/forms/FormRow';
import {NumberInput} from 'components/admin/forms/Inputs';
import Select from 'components/admin/forms/Select';
import {getTranslatedChoices} from 'utils/i18n';

const REMOVAL_METHODS = [
  [
    'delete_permanently',
    defineMessage({
      description: 'delete_permanently removal method option label',
      defaultMessage: 'Submissions will be deleted',
    }),
  ],
  [
    'make_anonymous',
    defineMessage({
      description: 'make_anonymous removal method option label',
      defaultMessage: 'Sensitive data within the submissions will be deleted',
    }),
  ],
];

const DataRemoval = ({submissionsRemovalOptions, onChange}) => {
  const intl = useIntl();
  const removalMethods = getTranslatedChoices(intl, REMOVAL_METHODS);

  const {
    successfulSubmissionsRemovalLimit = '',
    successfulSubmissionsRemovalMethod = '',
    incompleteSubmissionsRemovalLimit = '',
    incompleteSubmissionsRemovalMethod = '',
    erroredSubmissionsRemovalLimit = '',
    erroredSubmissionsRemovalMethod = '',
    allSubmissionsRemovalLimit = '',
  } = submissionsRemovalOptions;

  return (
    <Fieldset>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.successfulSubmissionsRemovalLimit"
          label={
            <FormattedMessage
              description="Successful submissions removal limit field label"
              defaultMessage="Successful submissions removal limit"
            />
          }
          helpText={
            <FormattedMessage
              description="Successful submissions removal limit help text"
              defaultMessage="Amount of days successful submissions of this form will remain before being removed. Leave blank to use value in General Configuration."
            />
          }
        >
          <NumberInput
            value={successfulSubmissionsRemovalLimit || ''}
            onChange={onChange}
            min="0"
          />
        </Field>
      </FormRow>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.successfulSubmissionsRemovalMethod"
          label={
            <FormattedMessage
              description="Successful submissions removal method field label"
              defaultMessage="Successful submissions removal method"
            />
          }
          helpText={
            <FormattedMessage
              description="Successful submissions removal method help text"
              defaultMessage="How successful submissions of this form will be removed after the limit. Leave blank to use value in General Configuration."
            />
          }
        >
          <Select
            name="form.submissionsRemovalOptions.successfulSubmissionsRemovalMethod"
            choices={removalMethods}
            value={successfulSubmissionsRemovalMethod || ''}
            onChange={onChange}
            allowBlank
          />
        </Field>
      </FormRow>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.incompleteSubmissionsRemovalLimit"
          label={
            <FormattedMessage
              description="Incomplete submissions removal limit field label"
              defaultMessage="Incomplete submissions removal limit"
            />
          }
          helpText={
            <FormattedMessage
              description="Incomplete submissions removal limit help text"
              defaultMessage="Amount of days incomplete submissions of this form will remain before being removed. Leave blank to use value in General Configuration."
            />
          }
        >
          <NumberInput
            value={incompleteSubmissionsRemovalLimit || ''}
            onChange={onChange}
            min="0"
          />
        </Field>
      </FormRow>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.incompleteSubmissionsRemovalMethod"
          label={
            <FormattedMessage
              description="Incomplete submissions removal method field label"
              defaultMessage="Incomplete submissions removal method"
            />
          }
          helpText={
            <FormattedMessage
              description="Incomplete submissions removal method help text"
              defaultMessage="How incomplete submissions of this form will be removed after the limit. Leave blank to use value in General Configuration."
            />
          }
        >
          <Select
            name="form.submissionsRemovalOptions.incompleteSubmissionsRemovalMethod"
            choices={removalMethods}
            value={incompleteSubmissionsRemovalMethod || ''}
            onChange={onChange}
            allowBlank
          />
        </Field>
      </FormRow>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.erroredSubmissionsRemovalLimit"
          label={
            <FormattedMessage
              description="Errored submissions removal limit field label"
              defaultMessage="Errored submissions removal limit"
            />
          }
          helpText={
            <FormattedMessage
              description="Errored submissions removal limit help text"
              defaultMessage="Amount of days errored submissions of this form will remain before being removed. Leave blank to use value in General Configuration."
            />
          }
        >
          <NumberInput value={erroredSubmissionsRemovalLimit || ''} onChange={onChange} min="0" />
        </Field>
      </FormRow>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.erroredSubmissionsRemovalMethod"
          label={
            <FormattedMessage
              description="Errored submissions removal method field label"
              defaultMessage="Errored submissions removal method"
            />
          }
          helpText={
            <FormattedMessage
              description="Errored submissions removal method help text"
              defaultMessage="How errored submissions of this form will be removed after the limit. Leave blank to use value in General Configuration."
            />
          }
        >
          <Select
            name="form.submissionsRemovalOptions.erroredSubmissionsRemovalMethod"
            choices={removalMethods}
            value={erroredSubmissionsRemovalMethod || ''}
            onChange={onChange}
            allowBlank
          />
        </Field>
      </FormRow>
      <FormRow>
        <Field
          name="form.submissionsRemovalOptions.allSubmissionsRemovalLimit"
          label={
            <FormattedMessage
              description="All submissions removal limit field label"
              defaultMessage="All submissions removal limit"
            />
          }
          helpText={
            <FormattedMessage
              description="All submissions removal limit help text"
              defaultMessage="Amount of days when all submissions of this form will be permanently deleted. Leave blank to use value in General Configuration."
            />
          }
        >
          <NumberInput value={allSubmissionsRemovalLimit || ''} onChange={onChange} min="0" />
        </Field>
      </FormRow>
    </Fieldset>
  );
};

DataRemoval.propTypes = {
  submissionsRemovalOptions: PropTypes.shape({
    successfulSubmissionsRemovalLimit: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    successfulSubmissionsRemovalMethod: PropTypes.string,
    incompleteSubmissionsRemovalLimit: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    incompleteSubmissionsRemovalMethod: PropTypes.string,
    erroredSubmissionsRemovalLimit: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    erroredSubmissionsRemovalMethod: PropTypes.string,
    allSubmissionsRemovalLimit: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  }).isRequired,
  onChange: PropTypes.func.isRequired,
};

export default DataRemoval;
