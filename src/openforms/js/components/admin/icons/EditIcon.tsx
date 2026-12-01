import React from 'react';

import FAIcon from './FAIcon';

interface EditIconProps {
  label: string;
  onClick: () => void;
}

const EditIcon: React.FC<EditIconProps> = ({label, onClick}) => (
  <button
    type="button"
    onClick={onClick}
    className="button button--plain actions__action"
    aria-label={label}
    title={label}
  >
    <FAIcon icon="edit" extraClassname="fa-lg" />
  </button>
);

export default EditIcon;
