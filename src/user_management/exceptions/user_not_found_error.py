# user_management/exceptions/user_not_found_error.py
class UserNotFoundError(Exception):
    """Exception raised when user is not found"""

    def __init__(self, message="User not found"):
        self.message = message
        super().__init__(self.message)
