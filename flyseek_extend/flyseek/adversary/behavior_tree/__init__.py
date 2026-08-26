"""Small, dependency-free behavior-tree primitives for hard adversaries."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Protocol


class Status(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"
    RUNNING = "running"


class Node(Protocol):
    def tick(self, context: dict[str, Any]) -> Status: ...


@dataclass
class Condition:
    predicate: Callable[[dict[str, Any]], bool]

    def tick(self, context: dict[str, Any]) -> Status:
        return Status.SUCCESS if self.predicate(context) else Status.FAILURE


@dataclass
class Action:
    callback: Callable[[dict[str, Any]], Status | bool]

    def tick(self, context: dict[str, Any]) -> Status:
        result = self.callback(context)
        if isinstance(result, Status):
            return result
        return Status.SUCCESS if result else Status.FAILURE


@dataclass
class Sequence:
    children: list[Node]

    def tick(self, context: dict[str, Any]) -> Status:
        for child in self.children:
            status = child.tick(context)
            if status is not Status.SUCCESS:
                return status
        return Status.SUCCESS


@dataclass
class Selector:
    children: list[Node]

    def tick(self, context: dict[str, Any]) -> Status:
        for child in self.children:
            status = child.tick(context)
            if status is not Status.FAILURE:
                return status
        return Status.FAILURE


__all__ = ["Action", "Condition", "Node", "Selector", "Sequence", "Status"]
