import {debounce} from 'lodash-es';
import {createState} from 'state-pool';

export interface SessionExpiryState {
  date: Date | null;
  numSeconds: number | null;
  authFailure: boolean;
}

const SessionExpiresInHeader = 'X-Session-Expires-In';

const sessionExpiresAt = createState<SessionExpiryState>({
  date: null,
  numSeconds: null,
  authFailure: false,
});

const updateSessionExpiry = (seconds: number, authFailed: boolean = false): void => {
  const newExpiry = new Date();
  newExpiry.setSeconds(newExpiry.getSeconds() + seconds);
  sessionExpiresAt.setValue({
    date: newExpiry,
    numSeconds: seconds,
    authFailure: authFailed,
  });
};

const debouncedUpdate = debounce(updateSessionExpiry, 200);

const onResponseHook = (response: Response): void => {
  const sessionExpiry = response.headers.get(SessionExpiresInHeader);
  if (sessionExpiry) {
    const numSeconds = parseInt(sessionExpiry, 10);
    const authFailed = response.status === 401;
    debouncedUpdate.cancel();
    debouncedUpdate(numSeconds, authFailed);
  }
};

export {SessionExpiresInHeader, sessionExpiresAt, onResponseHook};
