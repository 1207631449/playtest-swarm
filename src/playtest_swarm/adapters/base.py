from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
import json


@dataclass(frozen=True)
class Action:
    id: str
    text: str
    clue_hint: str = ""
    noisy: bool = False
    default: bool = False
    auto: bool = False


@dataclass
class Observation:
    state_id: str
    text: str = ""
    actions: list[Action] = field(default_factory=list)
    vars: dict = field(default_factory=dict)
    ending: bool = False
    ending_title: str = ""
    error: str = ""
    dom_hash: str = ""
    screenshot: str = ""

    def key(self):
        return (
            self.state_id,
            json.dumps(self.vars, sort_keys=True, ensure_ascii=False),
            self.dom_hash,
        )


@dataclass
class StepResult:
    observation: Observation
    noop: bool = False


class BaseGameAdapter(ABC):
    supports_snapshot = False
    title = ""

    @abstractmethod
    def reset(self) -> Observation: ...
    @abstractmethod
    def observe(self) -> Observation: ...
    @abstractmethod
    def step(self, action_id: str) -> StepResult: ...
    def snapshot(self) -> Any:
        raise NotImplementedError

    def restore(self, snap: Any) -> None:
        raise NotImplementedError

    def graph_spec(self) -> dict:
        return {}

    def close(self) -> None:
        pass
