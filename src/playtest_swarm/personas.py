from dataclasses import dataclass


@dataclass(frozen=True)
class Persona:
    name: str
    goal: str
    patience: int
    memory: int = 8


PERSONAS = {
    "speedrunner": Persona(
        "⚡ 速通党 / Speedrunner", "Reach an ending quickly · 尽快通关", 68, 5
    ),
    "completionist": Persona(
        "🧭 全收集强迫症 / Completionist", "Try every path · 试遍分支", 100, 16
    ),
    "chaos": Persona("🐒 手残乱点狂 / Chaos", "Repeat and vary choices · 乱序尝试", 94),
    "story_reader": Persona(
        "📖 剧情沉浸党 / Story reader", "Follow clues · 跟随线索", 74
    ),
    "optimizer": Persona(
        "🧮 数值精算师 / Optimizer", "Increase resources · 积累资源", 85, 12
    ),
}
