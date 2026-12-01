import {Meta, StoryObj} from '@storybook/react-vite';

import WarningIcon from './WarningIcon';

type Story = StoryObj<typeof WarningIcon>;

export default {
  title: 'Admin / Custom / Icons / Warning',
  component: WarningIcon,
  args: {
    text: 'The hover text',
  },
} satisfies Meta<typeof WarningIcon>;

export const Warning: Story = {};
