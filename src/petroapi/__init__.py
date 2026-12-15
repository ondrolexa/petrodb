import logging
from contextlib import asynccontextmanager
from math import isfinite
from os.path import dirname, join

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError

from petroapi.config import init_db
from petroapi.routers.analyses import router as analyses_router
from petroapi.routers.files import router as files_router
from petroapi.routers.grains import router as grains_router
from petroapi.routers.imports import router as imports_router
from petroapi.routers.profiles import router as profiles_router
from petroapi.routers.projects import router as projects_router
from petroapi.routers.samples import router as samples_router
from petroapi.routers.search import router as search_router
from petroapi.routers.sessions import router as sessions_router
from petroapi.routers.token import router as token_router
from petroapi.routers.users import router as users_router

logger = logging.getLogger("petroapi")

templates = Jinja2Templates(directory=join(dirname(__file__), "templates"))

tags_metadata = [
    {
        "name": "Users",
        "description": "Manage users - only admin",
    },
    {
        "name": "Projects",
        "description": "Manage projects",
    },
    {
        "name": "Sessions",
        "description": "Manage analytical sessions",
    },
    {
        "name": "Samples",
        "description": "Manage samples",
    },
    {
        "name": "Grains",
        "description": "Manage grains and their textural positions",
    },
    {
        "name": "Profiles",
        "description": "Manage profiles",
    },
    {
        "name": "Files",
        "description": "Images, X-ray maps and reports",
    },
    {
        "name": "Imports",
        "description": "Files the analyses were read from",
    },
    {
        "name": "Analyses",
        "description": "Spots, profile points and bulk analyses",
    },
    {
        "name": "Search",
        "description": "Search interface",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema is managed by Alembic migrations (see alembic/), applied via
    # entrypoint.sh before the app starts - not created here.
    init_db()
    yield


app = FastAPI(openapi_tags=tags_metadata, lifespan=lifespan)


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    logger.warning(
        "Integrity error on %s %s: %s", request.method, request.url.path, exc
    )
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": "Resource already exists or violates a database constraint"},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    # Same as FastAPI's handler, but NaN or infinity echoed back from the
    # request body would make the response itself fail with a 500.
    errors = jsonable_encoder(
        exc.errors(),
        custom_encoder={float: lambda v: v if isfinite(v) else str(v)},
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": errors},
    )


app.include_router(token_router)
API = "/api/v2"
app.include_router(users_router, prefix=API, tags=["Users"])
app.include_router(projects_router, prefix=API, tags=["Projects"])
app.include_router(sessions_router, prefix=API, tags=["Sessions"])
app.include_router(samples_router, prefix=API, tags=["Samples"])
app.include_router(grains_router, prefix=API, tags=["Grains"])
app.include_router(profiles_router, prefix=API, tags=["Profiles"])
app.include_router(imports_router, prefix=API, tags=["Imports"])
app.include_router(files_router, prefix=API, tags=["Files"])
app.include_router(analyses_router, prefix=API, tags=["Analyses"])
app.include_router(search_router, prefix=API, tags=["Search"])


@app.get("/", include_in_schema=False)
async def root(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")
