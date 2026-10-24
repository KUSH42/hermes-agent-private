def get_user_name(user):
    """Return the name to show for a user record."""
    return f"{user['first']} {user['last']}".strip()


def get_user_names(users):
    return [get_user_name(user) for user in users]
