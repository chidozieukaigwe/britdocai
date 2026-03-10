# user_management/exceptions/user_already_exists_error.py
class UserAlreadyExistsError(Exception):
    """Exception raised when trying to create a user that already exists"""

    def __init__(self, message="User already exists"):
        self.message = message
        super().__init__(self.message)
