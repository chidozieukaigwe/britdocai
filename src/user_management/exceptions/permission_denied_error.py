# user_management/exceptions/permission_denied_error.py
class PermissionDeniedError(Exception):
    """Exception raised when user lacks required permissions"""

    def __init__(self, message="Permission denied"):
        self.message = message
        super().__init__(self.message)
