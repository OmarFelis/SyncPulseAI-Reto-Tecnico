from typing import Annotated

from fastapi import Depends, HTTPException, Request
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase


def create_mongo_client(uri: str, *, min_pool_size: int = 0) -> AsyncMongoClient:
    return AsyncMongoClient(uri, serverSelectionTimeoutMS=5000, timeoutMS=5000, minPoolSize=min_pool_size)


def get_database(request: Request) -> AsyncDatabase:
    database = request.app.state.database
    if database is None:
        raise HTTPException(status_code=503, detail="MongoDB no disponible.")
    return database


Database = Annotated[AsyncDatabase, Depends(get_database)]
