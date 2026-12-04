import {useField} from 'formik';
import {FormattedMessage} from 'react-intl';

import Field from 'components/admin/forms/Field';
import FormRow from 'components/admin/forms/FormRow';
import {TextInput} from 'components/admin/forms/Inputs';

const CaseDescription = () => {
  const [fieldProps] = useField('zdsZaakomschrijving');
  return (
    <FormRow>
      <Field
        name="zdsZaakomschrijving"
        label={
          <FormattedMessage
            description="StUF-ZDS registration options 'zdsZaakomschrijving' label"
            defaultMessage="Case description"
          />
        }
        helpText={
          <FormattedMessage
            description="StUF-ZDS registration options 'zdsZaakomschrijving' help text"
            defaultMessage={`Description of the case. You can use the expressions like '{{ form_name }}'
            or other variables here. If empty, the form name is used.`}
          />
        }
      >
        <TextInput id="id_zdsZaakomschrijving" {...fieldProps} />
      </Field>
    </FormRow>
  );
};

CaseDescription.propTypes = {};

export default CaseDescription;
