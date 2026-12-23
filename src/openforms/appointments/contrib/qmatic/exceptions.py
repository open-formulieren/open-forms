from ...exceptions import AppointmentException, NoServiceConfiguredException


class NoQmaticServiceConfigured(NoServiceConfiguredException):
    pass


class QmaticException(AppointmentException):
    pass


class GracefulQmaticException(QmaticException):
    """
    Raise when the program execution can continue with a fallback error.
    """
