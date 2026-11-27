from secrets import compare_digest

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials

basic = HTTPBasic(realm="Mini-CDN", auto_error=False)


def require_admin(request: Request, credentials: HTTPBasicCredentials | None = Depends(basic)):
    settings = request.app.state.settings
    if credentials is None:
        raise HTTPException(401, "Informe as credenciais administrativas.",
                            headers={"WWW-Authenticate": 'Basic realm="Mini-CDN"'})
    user_ok = compare_digest(credentials.username.encode(), settings.user.encode())
    password_ok = compare_digest(credentials.password.encode(), settings.password.encode())
    if not (user_ok and password_ok):
        raise HTTPException(401, "Credenciais incorretas.",
                            headers={"WWW-Authenticate": 'Basic realm="Mini-CDN"'})


def require_mutation(request: Request, _admin: None = Depends(require_admin)):
    browser_origin = request.headers.get("origin")
    if (request.headers.get("x-minicdn-action") != "1" or
            browser_origin not in (None, request.app.state.settings.manager)):
        raise HTTPException(403, "Operação administrativa recusada para esta origem.")
