# user_management/exceptions/user_validation_error.py
class UserValidationError(Exception):
    """Exception raised for user validation errors"""

    def __init__(self, message="User validation failed"):
        self.message = message
        super().__init__(self.message)
