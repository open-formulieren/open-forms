import classNames from 'classnames';
import flatpickr from 'flatpickr';
import {useContext, useEffect, useRef} from 'react';
import {defineMessage, useIntl} from 'react-intl';

import {FAIcon} from '@/components/admin/icons';

import {PrefixContext} from './Context';

type InputProps = React.ComponentProps<'input'>;

const Input: React.FC<InputProps> = ({type = 'text', name, ...extraProps}) => {
  const prefix = useContext(PrefixContext);
  name = prefix ? `${prefix}-${name}` : name;
  return <input type={type} name={name} {...extraProps} />;
};

interface BaseTextInputProps {
  noVTextField: boolean;
}

type TextInputProps = BaseTextInputProps & Omit<InputProps, 'type'>;

const TextInput: React.FC<TextInputProps> = ({noVTextField, ...props}) => (
  <Input type="text" className={noVTextField ? '' : 'vTextField'} {...props} />
);

type TextAreaProps = React.ComponentProps<'textarea'>;

const TextArea: React.FC<TextAreaProps> = ({name, rows = 5, cols = 10, ...extraProps}) => {
  const prefix = useContext(PrefixContext);
  name = prefix ? `${prefix}-${name}` : name;
  return <textarea name={name} rows={rows} cols={cols} {...extraProps} />;
};

type NumberInputProps = Omit<InputProps, 'type'>;

const NumberInput: React.FC<NumberInputProps> = ({value, ...props}) => {
  // don't pass null or undefined values!
  const normalizedValue = value == null ? '' : value;
  return <Input type="number" value={normalizedValue} {...props} />;
};

type DateInputProps = Omit<InputProps, 'type'>;

const DateInput: React.FC<DateInputProps> = props => <Input type="date" {...props} />;

interface BaseDateTimeInputProps {
  name: string;
  value: string;
  onChange: React.ChangeEventHandler<HTMLInputElement>;
  formatDatetime?: (date: Date) => string;
  placeholder?: string;
}

// The flatpickr options types aren't exposed directly, so we need to fetch them through
// the method.
type FlatpickrOptions = Parameters<typeof flatpickr>[1];
type DateTimeInputProps = BaseDateTimeInputProps & FlatpickrOptions;

const DateTimeInput: React.FC<DateTimeInputProps> = ({
  name,
  value,
  formatDatetime,
  onChange,
  placeholder,
  ...extraProps
}) => {
  const datetimePickerRef = useRef<HTMLInputElement | null>(null);
  const intl = useIntl();

  const wrappedOnChange = (selectedDates: Date[], dateStr: string) => {
    let formattedDatetime = dateStr;
    if (formatDatetime) {
      formattedDatetime = formatDatetime(selectedDates[0]);
    }

    const fakeEvent = {
      target: {name: name, value: formattedDatetime},
    } as React.ChangeEvent<HTMLInputElement>;
    onChange(fakeEvent);
  };

  useEffect(() => {
    const flatpickrInstance = flatpickr(datetimePickerRef.current!, {
      onChange: wrappedOnChange,
      ...extraProps,
    });

    return function cleanup() {
      flatpickrInstance.destroy();
    };
  }, []);

  const placeHolder =
    placeholder ??
    intl.formatMessage(
      defineMessage({
        description: 'datetime input widget placeholder',
        defaultMessage: 'Select date/time...',
      })
    );

  return (
    <div className="datetime-input">
      <input
        ref={datetimePickerRef}
        placeholder={placeHolder}
        value={value ?? ''}
        onChange={onChange}
      />
      <FAIcon
        title={intl.formatMessage({
          description: 'Delete datetime value',
          defaultMessage: 'Remove value',
        })}
        icon="times"
        onClick={() => {
          const e = {
            target: {name, value: ''},
          } as React.ChangeEvent<HTMLInputElement>;
          onChange(e);
        }}
      />
    </div>
  );
};

interface BaseCheckboxProps {
  name: string;
  label?: React.ReactNode; // pass label or aria-label
  helpText?: React.ReactNode;
  noVCheckbox?: boolean;
  fullWidth?: boolean;
}

type CheckboxProps = BaseCheckboxProps & Omit<InputProps, 'type'>;

const Checkbox: React.FC<CheckboxProps> = ({
  name,
  label,
  helpText,
  noVCheckbox = false,
  fullWidth = false,
  ...extraProps
}) => {
  const {disabled = false} = extraProps;
  const prefix = useContext(PrefixContext);
  name = prefix ? `${prefix}-${name}` : name;
  const idFor = disabled ? undefined : `id_${name}`;
  return (
    <div className={classNames({'field--disabled': disabled, 'w-100': fullWidth})}>
      <div className="flex-container checkbox-row">
        <input type="checkbox" name={name} id={idFor} {...extraProps} />{' '}
        {label && (
          <label className={classNames('inline', {vCheckboxLabel: !noVCheckbox})} htmlFor={idFor}>
            {label}
          </label>
        )}
      </div>
      {helpText && (
        <div className="help">
          <div>{helpText}</div>
        </div>
      )}
    </div>
  );
};

interface BaseRadioProps {
  name: string;
  label: React.ReactNode;
  idFor?: string;
}

type RadioProps = BaseRadioProps & Omit<InputProps, 'type'>;

const Radio: React.FC<RadioProps> = ({name, idFor, label, ...extraProps}) => {
  const prefix = useContext(PrefixContext);
  const {disabled = false} = extraProps;

  name = prefix ? `${prefix}-${name}` : name;
  idFor = idFor ? idFor : `id_${name}`;
  if (disabled) {
    idFor = undefined;
  }
  extraProps.id = idFor; // Override possibly propagated id
  return (
    <label htmlFor={idFor}>
      <input type="radio" name={name} className="radiolist" {...extraProps} />
      {label}
    </label>
  );
};

type ImageUploadProps = Omit<InputProps, 'type' | 'accept'>;

const ImageUpload: React.FC<ImageUploadProps> = props => (
  <Input type="file" accept="image/png,image/jpeg,image/webp" {...props} />
);

export {
  Input,
  TextInput,
  TextArea,
  NumberInput,
  DateInput,
  DateTimeInput,
  Checkbox,
  Radio,
  ImageUpload,
};
