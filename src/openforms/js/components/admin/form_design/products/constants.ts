import type {IntlShape} from 'react-intl';

// TODO
// Open product, our only current integration for external products does not support yet
// a combination of searching for a name and keywords, so for now we only support names
export const SEARCH_QUERY_PARAM = 'naam__icontains';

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
        {value: 'true', label: 'Yes'},
        {value: 'false', label: 'No'},
      ],
    },
    {
      field: 'doelgroep',
      title: intl.formatMessage({
        description: 'Filter product types based on their target group',
        defaultMessage: 'By target group',
      }),
      choices: [
        {value: 'burgers', label: 'Burgers'},
        {value: 'interne_organisatie', label: 'Internal organization'},
        {value: 'samenwerkingspartners', label: 'Collaboration partners'},
        {value: 'bedrijven_en_instellingen', label: 'Companies and institutions'},
      ],
    },
  ];
};
