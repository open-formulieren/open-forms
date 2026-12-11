import React from 'react';
import {FormattedMessage} from 'react-intl';

import ErrorMessage from './ErrorMessage';
import type {AnyError} from './types';

interface Props {
  children: React.ReactNode;
  errorMessage: React.ReactNode;
}

interface StateWithoutError {
  hasError: false;
  error: null;
}

interface StateWithError {
  hasError: true;
  error: AnyError;
}

type ErrorBoundaryState = StateWithError | StateWithoutError;

class ErrorBoundary extends React.Component<Props, ErrorBoundaryState> {
  public state: ErrorBoundaryState = {
    hasError: false,
    error: null,
  };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {hasError: true, error};
  }

  // public componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
  //  TODO Log to sentry?
  // }

  public render() {
    const {errorMessage, children} = this.props;
    const {hasError} = this.state;
    if (!hasError) {
      return children;
    }
    return (
      <ErrorMessage>
        {errorMessage || (
          <FormattedMessage
            description="Unexpected error message"
            defaultMessage="Oh no! Something went wrong."
          />
        )}
      </ErrorMessage>
    );
  }
}

export default ErrorBoundary;
