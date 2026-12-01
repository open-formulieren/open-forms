import React, {useId} from 'react';

interface FAIconProps extends React.HTMLAttributes<HTMLElement> {
  icon: string;
  title?: string;
  accessibleLabel?: string;
  extraClassname?: string;
}

const FAIcon: React.FC<FAIconProps> = ({
  icon,
  title,
  accessibleLabel,
  extraClassname = '',
  ...props
}) => {
  const id = useId();

  let className = `fa-solid fa-${icon}`;
  if (extraClassname) {
    className += ` ${extraClassname}`;
  }

  return (
    <>
      {accessibleLabel && (
        <span className="hidden" id={id}>
          {accessibleLabel}
        </span>
      )}
      <i
        className={className}
        title={title || accessibleLabel}
        aria-labelledby={accessibleLabel ? id : undefined}
        {...props}
      />
    </>
  );
};

export default FAIcon;
