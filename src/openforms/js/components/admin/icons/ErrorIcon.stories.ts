import {Meta, StoryObj} from '@storybook/react-vite';

import ErrorIcon from './ErrorIcon';

type Story = StoryObj<typeof ErrorIcon>;

export default {
  title: 'Admin / Custom / Icons / Error',
  component: ErrorIcon,
  args: {
    text: 'Something is wrong.',
  },
} satisfies Meta<typeof ErrorIcon>;

export const Default: Story = {name: 'Error'};
