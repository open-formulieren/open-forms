import {Meta, StoryObj} from '@storybook/react-vite';
import {fn} from 'storybook/test';

import DeleteIcon from './DeleteIcon';

type Story = StoryObj<typeof DeleteIcon>;

export default {
  title: 'Admin / Custom / Icons / Delete',
  component: DeleteIcon,
  args: {
    onConfirm: fn(),
  },
} satisfies Meta<typeof DeleteIcon>;

export const Delete: Story = {};
