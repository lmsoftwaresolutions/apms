from collections.abc import Callable
from typing import TypeVar

_F = TypeVar("_F", bound=Callable[..., object])

class _Conf:
    def update(self, **kwargs: object) -> None: ...

class Celery:
    conf: _Conf
    def __init__(self, *args: object, **kwargs: object) -> None: ...
    def task(self, *args: object, **kwargs: object) -> Callable[[_F], _F]: ...
