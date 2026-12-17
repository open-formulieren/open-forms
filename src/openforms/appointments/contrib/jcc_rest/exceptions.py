from ...exceptions import AppointmentException, NoServiceConfiguredException


class NoJccRestServiceConfigured(NoServiceConfiguredException):
    pass


class JccRestException(AppointmentException):
    pass


class GracefulJccRestException(JccRestException):
    """
    Raise when the program execution can continue with a fallback error.
    """
