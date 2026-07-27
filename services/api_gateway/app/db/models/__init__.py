from app.db.base import Base
from app.db.models.user import User

metadata = Base.metadata

__all__ = ["User", "metadata"]
