"""Only register working implementations with the IBM _get_agent signature."""


def react():
    from .react.adapter import create

    return create


HARNESS = {"react": react}
