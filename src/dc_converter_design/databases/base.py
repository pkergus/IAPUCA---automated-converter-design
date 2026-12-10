from pydantic import BaseModel
from datetime import date


class MetaData(BaseModel):
    description: str
    date: date
