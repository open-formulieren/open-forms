import {useField} from 'formik';
import {FormattedMessage} from 'react-intl';

import FormRow from 'components/admin/forms/FormRow';
import {TextInput} from 'components/admin/forms/Inputs';

import Field from '@/components/admin/forms/Field';

const CaseDescription: React.FC = () => {
  const [fieldProps] = useField<string>('zdsZaakomschrijving');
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
        <TextInput id="id_zdsZaakomschrijving" noVTextField={false} {...fieldProps} />
      </Field>
    </FormRow>
  );
};

export default CaseDescription;
