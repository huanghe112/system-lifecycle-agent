"""Tool abstraction and global registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


_REGISTRY: dict[str, "Tool"] = {}


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    func: Callable[..., Any]

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def run(self, args: dict[str, Any]) -> str:
        try:
            result = self.func(**args)
            return result if isinstance(result, str) else str(result)
        except TypeError as e:
            return f"[Tool error] Bad arguments for {self.name}: {e}"
        except Exception as e:
            return f"[Tool error] {type(e).__name__}: {e}"


def tool(name: str, description: str, parameters: dict[str, Any]):
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        if name in _REGISTRY:
            raise ValueError(f"Tool name conflict: {name!r} already registered.")
        _REGISTRY[name] = Tool(name=name, description=description, parameters=parameters, func=func)
        return func
    return decorator


def get_tools() -> list[Tool]:
    return list(_REGISTRY.values())


def get_tool(name: str) -> Tool | None:
    return _REGISTRY.get(name)


def clear_registry() -> None:
    _REGISTRY.clear()
