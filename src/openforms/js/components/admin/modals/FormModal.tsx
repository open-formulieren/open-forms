import React, {ReactNode} from 'react';

import Modal from './Modal';

type Modifier = 'small' | 'large';

interface FormModalProps {
  title: ReactNode;
  isOpen?: boolean;
  closeModal: () => void;
  onFormSubmit?: (event: React.FormEvent<HTMLFormElement>) => void;
  children?: ReactNode;
  extraModifiers?: Modifier[];
}

const FormModal: React.FC<FormModalProps> = ({
  isOpen = false,
  title,
  closeModal,
  onFormSubmit,
  children,
  extraModifiers = [],
  ...props
}) => (
  <Modal
    isOpen={isOpen}
    title={title}
    closeModal={closeModal}
    contentModifiers={['with-form', ...extraModifiers]}
    {...props}
  >
    <form
      className="aligned react-modal__form"
      onSubmit={(event: React.FormEvent<HTMLFormElement>) => onFormSubmit && onFormSubmit(event)}
      data-testid="modal-form"
    >
      {children}
    </form>
  </Modal>
);

export default FormModal;
