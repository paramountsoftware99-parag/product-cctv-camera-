from fastapi import HTTPException


def not_found(what: str = "Resource") -> HTTPException:
    return HTTPException(404, f"{what} not found")


def bad_request(msg: str) -> HTTPException:
    return HTTPException(400, msg)


def forbidden(msg: str = "You do not have permission to perform this action") -> HTTPException:
    return HTTPException(403, msg)


def conflict(msg: str) -> HTTPException:
    return HTTPException(409, msg)
