import type {Meta, StoryObj} from '@storybook/react-vite';

import {AdminChangeFormDecorator} from 'components/admin/form_design/story-decorators';

import {
  Checkbox,
  DateInput,
  DateTimeInput,
  Input,
  NumberInput,
  Radio,
  TextArea,
  TextInput,
} from './Inputs';

export default {
  title: 'Admin/Django/Inputs',
  component: Input,
} satisfies Meta<typeof Input>;

export const CheckboxStory: StoryObj<typeof Checkbox> = {
  name: 'Checkbox',
  render: args => <Checkbox {...args} />,

  decorators: [AdminChangeFormDecorator],
  parameters: {
    adminChangeForm: {
      wrapFieldset: true,
    },
  },

  args: {
    name: 'Checkbox',
    label: 'Checkbox',
    helpText: 'Foo bar baz',
    disabled: false,
  },
};

export const DateInputStory: StoryObj<typeof DateInput> = {
  name: 'DateInput',
  render: args => <DateInput {...args} />,

  args: {
    name: 'DateInput',
  },
};

export const DateTimeInputStory: StoryObj<typeof DateTimeInput> = {
  name: 'DateTimeInput',
  render: args => <DateTimeInput {...args} />,

  args: {
    name: 'DateTimeInput',
    value: '2022-01-01T12:00:00',
  },
};

export const InputStory: StoryObj<typeof Input> = {
  name: 'Input',
  render: args => <Input {...args} />,

  args: {
    name: 'Input',
    type: 'text',
  },
};

export const NumberInputStory: StoryObj<typeof NumberInput> = {
  name: 'NumberInput',
  render: args => <NumberInput {...args} />,

  args: {
    name: 'NumberInput',
  },
};

export const RadioStory: StoryObj<typeof Radio> = {
  name: 'Radio',
  render: args => <Radio {...args} />,

  args: {
    name: 'Radio',
    idFor: 'foo',
    label: 'Radio',
  },
};

export const TextAreaStory: StoryObj<typeof TextArea> = {
  name: 'TextArea',
  render: args => <TextArea {...args} />,

  args: {
    name: 'TextArea',
    rows: 5,
    cols: 20,
  },
};

export const TextInputStory: StoryObj<typeof TextInput> = {
  name: 'TextInput',
  render: args => <TextInput {...args} />,

  args: {
    name: 'TextInput',
    noVTextField: true,
  },
};
