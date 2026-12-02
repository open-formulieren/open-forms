import classNames from 'classnames';

import FAIcon from './FAIcon';

interface InfoIconProps {
  text: string;
  asLead?: boolean;
}

const InfoIcon: React.FC<InfoIconProps> = ({asLead = false, text}) => (
  <FAIcon
    icon="circle-info"
    extraClassname={classNames('icon', 'icon--info', 'icon--no-pointer', {
      'icon--as-lead': asLead,
    })}
    accessibleLabel={text}
  />
);

export default InfoIcon;
