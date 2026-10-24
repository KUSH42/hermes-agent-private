from app.users import get_user_name


def header(user):
    return f"Report for {get_user_name(user)}"


def footer(user):
    return f"End of report for {get_user_name(user)}"
