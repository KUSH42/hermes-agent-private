from service.net.policy import RETRY_LIMIT


def attempts():
    return range(RETRY_LIMIT)
