from pathlib import Path
from .cutscene_adapter import CutsceneAdapter
from .narrative_adapter import NarrativeAdapter

REGISTRY = {"cutscene": CutsceneAdapter, "narrative": NarrativeAdapter}


def register(name, factory):
    REGISTRY[name] = factory


def create(target, adapter="auto", media=None):
    if adapter == "auto":
        if isinstance(target, dict):
            adapter = "narrative"
        elif str(target).startswith(("http://", "https://")):
            adapter = "browser"
        else:
            p = Path(target)
            if p.is_dir() and not (p / "story.json").is_file():
                adapter = "browser"
            elif p.name == "story.json" or p.suffix.lower() == ".md":
                adapter = "cutscene"
            else:
                adapter = "narrative"
    if adapter == "browser":
        from .browser_adapter import BrowserAdapter

        return BrowserAdapter(target, media)
    return REGISTRY[adapter](target)
