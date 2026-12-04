import type {Meta, StoryObj} from '@storybook/react-vite';
import {expect, fn, userEvent, within} from 'storybook/test';

import {FormDecorator} from '@/components/admin/form_design/story-decorators';

import PriceLogic from './PriceLogic';

type Story = StoryObj<typeof PriceLogic>;

export default {
  title: 'Form design / Products / PriceLogic',
  decorators: [FormDecorator],
  component: PriceLogic,
  args: {
    variableKey: '',
    onFieldChange: fn(),
    isExternalProduct: false,
  },
} satisfies Meta<typeof PriceLogic>;

export const LocalProduct: Story = {
  play: async ({canvasElement}) => {
    const canvas = within(canvasElement);
    const input = canvas.getByRole('combobox', {name: 'Modus'});

    await userEvent.click(input);
    expect(await canvas.findByText('Gebruik gekoppelde productprijs')).toBeVisible();
    expect(await canvas.findByText('Gebruik een variabele voor de prijs')).toBeVisible();
  },
};

export const ExternalProduct: Story = {
  args: {
    isExternalProduct: true,
  },
  play: async ({canvasElement}) => {
    const canvas = within(canvasElement);
    const input = canvas.getByRole('combobox', {name: 'Modus'});

    await userEvent.click(input);
    expect(await canvas.findByText('Gebruik gekoppelde productprijs')).toBeVisible();
    expect(canvas.queryByText('Gebruik een variabele voor de prijs')).toBeNull();

    // Note that the warning text is only shown when the icon is hovered over hence the
    // the .not.toBeVisible usage.
    expect(
      await canvas.findByText(
        'Alleen de "Gebruik gekoppelde productprijs"-modus is toegestaan wanneer een extern product is geselecteerd.'
      )
    ).not.toBeVisible();
  },
};
