import {Meta, StoryObj} from '@storybook/react-vite';
import {fn} from 'storybook/test';

import EditIcon from './EditIcon';

type Story = StoryObj<typeof EditIcon>;

export default {
  title: 'Admin / Custom / Icons / Edit',
  component: EditIcon,
  args: {
    label: 'Edit my thing!',
    onClick: fn(),
  },
} satisfies Meta<typeof EditIcon>;

export const Edit: Story = {};
