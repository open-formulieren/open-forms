import {ErrorIcon} from '@/components/admin/icons';

interface ErrorMessageProps {
  children: React.ReactNode;
}

const ErrorMessage: React.FC<ErrorMessageProps> = ({children}) => {
  if (!children) return null;
  return (
    <div className="error-message" role="alert">
      <span className="error-message__icon icon icon--danger icon--as-lead">
        <ErrorIcon text="error" />
      </span>
      <div className="error-message__children">{children}</div>
    </div>
  );
};

export default ErrorMessage;
