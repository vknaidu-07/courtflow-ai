from fastapi import Request
from fastapi.responses import JSONResponse


class AuthenticationError(Exception):
    pass


class AuthorizationError(Exception):
    pass


async def authentication_error_handler(_: Request, __: AuthenticationError) -> JSONResponse:
    return JSONResponse(status_code=401, content={"detail": "Authentication required"})


async def authorization_error_handler(_: Request, __: AuthorizationError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": "Not authorized"})
