import React from 'react';
import {FormattedMessage} from 'react-intl';

import type {FilterGroup} from '@/components/admin/form_design/products/FilterGroups';
import Fieldset from '@/components/admin/forms/Fieldset';

interface FilterSectionProps {
  title: React.ReactNode;
  groups: FilterGroup[];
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
      <Fieldset title={title} extraClassName="filter-section-body" collapsible={false}>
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
                <FormattedMessage description="Show all the results label" defaultMessage="All" />
              </button>
            </li>

            {group.choices.map(choice => (
              <li
                key={choice.value}
                className={filters[group.field] === choice.value ? 'selected' : ''}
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
