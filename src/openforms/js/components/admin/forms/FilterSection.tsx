import React from 'react';
import {FormattedMessage} from 'react-intl';

import Fieldset from 'components/admin/forms/Fieldset';

interface ChoiceProps {
  value: string;
  label: string;
}

interface GroupProps {
  field: string;
  title: string;
  choices: ChoiceProps[];
}

interface FilterSectionProps {
  title: React.ReactNode;
  groups: GroupProps[];
  filters: Record<string, string>;
  onChange: (field: string, value: string | null) => void;
  onClear: () => void;
}

const FilterSection: React.FC<FilterSectionProps> = ({
  title,
  groups,
  filters,
  onChange,
  onClear,
}) => {
  const filtersAmount = Object.keys(filters).length;

  return (
    <>
      <Fieldset
        key={`filters-${title}`}
        title={title}
        extraClassName="filter-section-body"
        collapsible={false}
      >
        <div className="filter-section-title selected">
          {filtersAmount > 0 && (
            <button className="filter-button-link" onClick={onClear}>
              <FormattedMessage
                description="Clear filters help label"
                defaultMessage="Clear all filters"
              />
            </button>
          )}
        </div>
      </Fieldset>

      {groups.map(group => (
        <Fieldset
          key={group.field}
          title={group.title}
          extraClassName="openforms-fieldset"
          collapsible
          initialCollapsed={false}
        >
          <ul className="filter-section-list">
            <li className={filters[group.field] === undefined ? 'selected' : ''}>
              <button className="filter-button-link" onClick={() => onChange(group.field, null)}>
                All
              </button>
            </li>

            {group.choices.map(choice => (
              <li
                key={choice.value}
                className={filters[group.field] === String(choice.value) ? 'selected' : ''}
              >
                <button
                  className="filter-button-link"
                  onClick={() => onChange(group.field, choice.value)}
                >
                  {choice.label}
                </button>
              </li>
            ))}
          </ul>
        </Fieldset>
      ))}
    </>
  );
};

export default FilterSection;
