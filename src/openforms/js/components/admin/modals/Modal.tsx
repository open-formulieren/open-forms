import classNames from 'classnames';
import React, {ReactNode, createContext, useContext} from 'react';
import {useIntl} from 'react-intl';
import ReactModal from 'react-modal';

import {FAIcon} from 'components/admin/icons';

export const CONTENT_MODIFIERS = ['small', 'confirmation', 'large', 'with-form'] as const;
export type ContentModifier = (typeof CONTENT_MODIFIERS)[number];

interface ModalContextValue {
  ariaHideApp?: boolean;
  parentSelector?: () => HTMLElement;
}

interface ModalProps {
  isOpen?: boolean;
  title?: ReactNode;
  children?: ReactNode;
  contentModifiers?: ContentModifier[];
  closeModal: () => void;
}

export const ModalContext = createContext<ModalContextValue>({});
ModalContext.displayName = 'ModalContext';

const CONTENT_CLASS_NAME = 'react-modal__content';

const Modal: React.FC<ModalProps> = ({
  isOpen = false,
  title = '',
  closeModal,
  children,
  contentModifiers = [],
  ...props
}) => {
  const intl = useIntl();
  const {parentSelector, ariaHideApp} = useContext(ModalContext);
  const modifiedClassNames = contentModifiers.map(modifier => `${CONTENT_CLASS_NAME}--${modifier}`);
  const className = classNames(CONTENT_CLASS_NAME, ...modifiedClassNames);
  return (
    <ReactModal
      isOpen={isOpen}
      onRequestClose={closeModal}
      className={className}
      overlayClassName="react-modal__overlay"
      parentSelector={parentSelector}
      ariaHideApp={ariaHideApp}
      {...props}
    >
      <header className="react-modal__header">
        {title ? <h2 className="react-modal__title">{title}</h2> : null}
        <button
          className="react-modal__close"
          aria-label={intl.formatMessage({
            description: 'Modal close button accessible label',
            defaultMessage: 'Close',
          })}
          onClick={closeModal}
        >
          <FAIcon icon="close" extraClassname="fa-lg" aria-hidden="true" />
        </button>
      </header>
      {children}
    </ReactModal>
  );
};

export default Modal;
