import {useEffect, useState} from 'react';
import {
  FormattedDate,
  FormattedMessage,
  FormattedRelativeTime,
  FormattedTime,
  useIntl,
} from 'react-intl';
import useTimeout from 'react-use/esm/useTimeout';
import useTimeoutFn from 'react-use/esm/useTimeoutFn';
import {useState as useGlobalState} from 'state-pool';

import {apiCall} from 'utils/fetch';

import {FormModal} from '@/components/admin/modals';
import {sessionExpiresAt} from '@/utils/session-expiry';

import ActionButton, {SubmitAction} from './forms/ActionButton';
import SubmitRow from './forms/SubmitRow';

const WARN_SESSION_TIMEOUT_SECONDS = 2 * 60; // 2 minutes, in seconds
const WARN_SESSION_TIMEOUT_FACTOR = 0.9; // once 90% of the session expiry time has passed, show a warning
const TEN_HOURS_MS: number = 10 * 3600 * 1000; // ten hours in miliseconds

interface RelativeTimeToExpiryProps {
  numSeconds: number;
}

const RelativeTimeToExpiry: React.FC<RelativeTimeToExpiryProps> = ({numSeconds}) => {
  // more than 24 hours -> don't bother
  if (numSeconds >= 3600 * 24) return null;
  return <FormattedRelativeTime value={numSeconds} numeric="auto" updateIntervalInSeconds={1} />;
};

interface SessionStatusModalProps {
  title: React.ReactNode;
  submitRowContent: React.ReactNode;
  onCloseModal: () => void;
  children: React.ReactNode;
}

/**
 * An opened modal displaying session expiry information.
 */
const SessionStatusModal: React.FC<SessionStatusModalProps> = ({
  title,
  submitRowContent,
  onCloseModal,
  children,
}) => (
  <FormModal
    isOpen
    title={title}
    closeModal={onCloseModal}
    onFormSubmit={event => {
      event.preventDefault();
      onCloseModal();
    }}
    extraModifiers={['small']}
  >
    <div className="session-status-wrapper session-status-wrapper--modal">{children}</div>
    <SubmitRow isDefault>{submitRowContent}</SubmitRow>
  </FormModal>
);

type UseTriggerWarning = [boolean, () => void];

const useTriggerWarning = (ms: number): UseTriggerWarning => {
  const [showWarning, setShowWarning] = useState<boolean>(false);

  // re-render WARN_SESSION_TIMEOUT_FACTOR before the session expires to show a warning
  const timeToWarningFromFactorInMS = WARN_SESSION_TIMEOUT_FACTOR * ms;
  // re-render WARN_SESSION_TIMEOUT_SECONDS before the expiry timestamp
  const timeToWarningFromFixedOffsetInMS = ms - WARN_SESSION_TIMEOUT_SECONDS * 1000;

  // grab whichever is soonest, but keep in mind timeToWarningFromFixedOffsetInMS can be
  // negative if the session duration is shorter than  WARN_SESSION_TIMEOUT_SECONDS.
  const timeout =
    timeToWarningFromFixedOffsetInMS <= 0
      ? timeToWarningFromFactorInMS
      : Math.min(timeToWarningFromFactorInMS, timeToWarningFromFixedOffsetInMS);
  const [, , reset] = useTimeoutFn(() => setShowWarning(true), timeout);
  return [
    showWarning,
    () => {
      setShowWarning(false);
      reset();
    },
  ];
};

const loginToContinue: React.ReactNode = (
  <FormattedMessage
    description="Call to action to log in again"
    defaultMessage="Please log in again to continue."
  />
);

const BackToLoginButton: React.FC = () => {
  const intl = useIntl();
  return (
    <SubmitAction
      text={intl.formatMessage({
        description: 'Session status modal close button',
        defaultMessage: 'Back to login',
      })}
    />
  );
};

const redirectToLogin = () => {
  const params = new URLSearchParams({next: window.location.pathname});
  window.location.href = `/admin/login/?${params}`;
};

const SessionStatus: React.FC = () => {
  const intl = useIntl();
  const [warningDismissed, setWarningDismissed] = useState<boolean>(false);
  const [{date: expiryDate, authFailure}] = useGlobalState(sessionExpiresAt);

  // re-render when the session is expired to show the error message
  const now = new Date();
  const _timeToExpiryInMS = expiryDate
    ? Math.max(Number(expiryDate) - Number(now), 0)
    : TEN_HOURS_MS; // 10 hour fallback in case there's no date
  // Limit to max 10 hours, because funny things happen once you go > 25 days where the
  // callback executes immediately which results in infinite render loops. Shouldn't
  // matter for prod environments where session timeouts are typically < 1 hour, but in
  // dev this can easily lead to a frozen browser.
  const timeToExpiryInMS = Math.min(_timeToExpiryInMS, TEN_HOURS_MS);
  const [, cancelExpiryTimeout, resetExpiryTimeout] = useTimeout(timeToExpiryInMS);
  const [warningTriggered, resetWarningTriggered] = useTriggerWarning(timeToExpiryInMS);

  // reset if a new timeout date is received
  useEffect(() => {
    if (!expiryDate) {
      cancelExpiryTimeout();
    } else {
      resetExpiryTimeout();
      resetWarningTriggered();
      setWarningDismissed(false);
    }
    return () => {
      cancelExpiryTimeout();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expiryDate]);

  // if we don't have any expiry date information, we can't show anything -> abort early.
  if (expiryDate == null) return null;

  const secondsToExpiry = Math.floor(timeToExpiryInMS / 1000);
  const isExpired = timeToExpiryInMS <= 0;

  if (authFailure) {
    return (
      <SessionStatusModal
        title={
          <FormattedMessage
            description="Modal title API call failed with HTTP 401"
            defaultMessage="Authentication failure"
          />
        }
        onCloseModal={redirectToLogin}
        submitRowContent={<BackToLoginButton />}
      >
        <div className="session-status session-status--in-modal session-status--auth-failed">
          <p>
            <FormattedMessage
              description="Session expiry notice - API call failed with 401"
              defaultMessage="Sorry, we couldn't do that because you are logged out - this may be because your session expired."
            />
          </p>
          <p>{loginToContinue}</p>
        </div>
      </SessionStatusModal>
    );
  }

  if (isExpired) {
    return (
      <SessionStatusModal
        title={
          <FormattedMessage
            description="Modal title session expired"
            defaultMessage="Session expired"
          />
        }
        onCloseModal={redirectToLogin}
        submitRowContent={<BackToLoginButton />}
      >
        <div className="session-status session-status--in-modal session-status--expired">
          <p>
            <FormattedMessage
              description="Session expiry notice - expired"
              defaultMessage="Your session has expired."
            />
          </p>
          <p>{loginToContinue}</p>
        </div>
      </SessionStatusModal>
    );
  }

  if (!warningDismissed && warningTriggered) {
    return (
      <SessionStatusModal
        title={
          <FormattedMessage
            description="Model title session expiry warning"
            defaultMessage="Session will expire"
          />
        }
        onCloseModal={() => setWarningDismissed(true)}
        submitRowContent={
          <>
            <ActionButton
              type="button"
              text={intl.formatMessage({
                description: 'Session expiry warning "do nothing" button',
                defaultMessage: 'Do nothing',
              })}
              onClick={(event: React.MouseEvent) => {
                event.preventDefault();
                setWarningDismissed(true);
              }}
            />
            <ActionButton
              type="button"
              className="default"
              text={intl.formatMessage({
                description: 'Extend session button',
                defaultMessage: 'Stay logged in',
              })}
              onClick={async (event: React.MouseEvent) => {
                event.preventDefault();
                await apiCall('/api/v2/ping');
              }}
            />
          </>
        }
      >
        <div className="session-status session-status--in-modal">
          <FormattedMessage
            description="Session expiry warning (in modal)"
            defaultMessage="Your session is about to expire {delta}. Extend your session if you wish to continue."
            values={{
              delta: <RelativeTimeToExpiry numSeconds={secondsToExpiry} />,
            }}
          />
        </div>
      </SessionStatusModal>
    );
  }

  // Nothing special going one - render a small note when the session will expire.
  const expiresToday =
    now.getFullYear() === expiryDate.getFullYear() &&
    now.getMonth() === expiryDate.getMonth() &&
    now.getDate() === expiryDate.getDate();
  return (
    <div className="session-status-wrapper session-status-wrapper--no-modal">
      <div className="session-status">
        <FormattedMessage
          description="Session expiry notice"
          defaultMessage="Session expires {expiresToday, select, true {{relativeTimeToExpiry}} other {on {expiryDate} at {expiryTime}}}"
          values={{
            expiresToday,
            relativeTimeToExpiry: <RelativeTimeToExpiry numSeconds={secondsToExpiry} />,
            expiryDate: <FormattedDate value={expiryDate} />,
            expiryTime: <FormattedTime value={expiryDate} />,
          }}
        />
      </div>
    </div>
  );
};

export default SessionStatus;
