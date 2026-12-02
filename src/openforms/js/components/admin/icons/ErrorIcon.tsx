import React from 'react';

import FAIcon from './FAIcon';

interface ErrorIconProps {
  text: string;
  extraClassname?: string;
}

const ErrorIcon: React.FC<ErrorIconProps> = ({text, extraClassname}) => (
  <FAIcon icon="exclamation-circle" extraClassname={extraClassname} accessibleLabel={text} />
);

export default ErrorIcon;
