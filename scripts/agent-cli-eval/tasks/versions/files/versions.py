"""Compare version strings such as "1.4.2", "v2.0", "1.0.0-rc1" and "1.2.0+build.5"."""


def _key(version):
    version = version.split("+", 1)[0]  # build metadata does not change the order
    base, _, pre = version.partition("-")
    # A release sorts after its pre-releases: "1.0.0-rc1" < "1.0.0".
    return (base, pre == "", pre)


def compare(a, b):
    """Return -1 if a < b, 0 if they are equal, 1 if a > b."""
    ka, kb = _key(a), _key(b)
    return (ka > kb) - (ka < kb)
