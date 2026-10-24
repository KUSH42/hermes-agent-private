from app import users


def greet(user):
    print(f"Hello, {users.get_user_name(user)}!")
