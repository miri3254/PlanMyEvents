"""A required display name: surrounding spaces are dropped, and a blank one is refused."""
from typing import Annotated

from pydantic import StringConstraints

RequiredName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
