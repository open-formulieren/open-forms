import {Meta, StoryObj} from '@storybook/react-vite';

import InfoIcon from './InfoIcon';

type Story = StoryObj<typeof InfoIcon>;

export default {
  title: 'Admin / Custom / Icons / Info',
  component: InfoIcon,
  args: {
    text: 'The hover text',
  },
} satisfies Meta<typeof InfoIcon>;

export const Info: Story = {};
