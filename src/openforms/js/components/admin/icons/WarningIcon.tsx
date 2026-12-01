import classNames from 'classnames';
import React from 'react';

import FAIcon from './FAIcon';

interface WarningIconProps {
  text: string;
  asLead?: boolean;
}

const WarningIcon: React.FC<WarningIconProps> = ({asLead = false, text}) => (
  <FAIcon
    icon="exclamation-triangle"
    extraClassname={classNames('icon', 'icon--warning', 'icon--no-pointer', {
      'icon--as-lead': asLead,
    })}
    accessibleLabel={text}
  />
);

export default WarningIcon;
