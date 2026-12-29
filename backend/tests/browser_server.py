"""Run the browser suite with the same isolated database guard as pytest."""

import uvicorn

from backend.tests import conftest  # noqa: F401

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="127.0.0.1", port=45892, access_log=False)
