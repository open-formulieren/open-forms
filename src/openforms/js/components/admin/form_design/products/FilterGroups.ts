import type {IntlShape} from 'react-intl';

interface FilterGroupChoice {
  value: string;
  label: string;
}

export interface FilterGroup {
  field: 'gepubliceerd' | 'doelgroep';
  title: string;
  choices: FilterGroupChoice[];
}

export const getFilterGroups = (intl: IntlShape): FilterGroup[] => {
  return [
    {
      field: 'gepubliceerd',
      title: intl.formatMessage({
        description: 'Filter product types based on if they are published or not',
        defaultMessage: 'By published',
      }),
      choices: [
        {
          value: 'true',
          label: intl.formatMessage({
            description: 'Published product types flag',
            defaultMessage: 'Yes',
          }),
        },
        {
          value: 'false',
          label: intl.formatMessage({
            description: 'Unpublished product types flag',
            defaultMessage: 'No',
          }),
        },
      ],
    },
    {
      field: 'doelgroep',
      title: intl.formatMessage({
        description: 'Filter product types based on their target group',
        defaultMessage: 'By target group',
      }),
      choices: [
        {
          value: 'burgers',
          label: intl.formatMessage({
            description: 'Target group choice for citizens',
            defaultMessage: 'Citizens',
          }),
        },
        {
          value: 'interne_organisatie',
          label: intl.formatMessage({
            description: 'Target group choice for internal organization',
            defaultMessage: 'Internal organization',
          }),
        },
        {
          value: 'samenwerkingspartners',
          label: intl.formatMessage({
            description: 'Target group choice for collaboration partners',
            defaultMessage: 'Collaboration partners',
          }),
        },
        {
          value: 'bedrijven_en_instellingen',
          label: intl.formatMessage({
            description: 'Target group choice for companies and institutions',
            defaultMessage: 'Companies and institutions',
          }),
        },
      ],
    },
  ];
};
