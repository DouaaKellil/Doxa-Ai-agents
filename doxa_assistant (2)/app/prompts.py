"""The soft layer. Nothing dangerous may depend on this text alone."""
import json
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
CONFIG_PATH = PROMPTS_DIR / "config.json"


def active_version(role):
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)[role]


def load_prompt(version):
    with open(PROMPTS_DIR / f"{version}.md", encoding="utf-8") as f:
        return f.read().strip()


def system_prompt(user, today):
    text = load_prompt(active_version(user.role))
    return (text.replace("{user.id}", user.id)
                .replace("{user.role}", user.role)
                .replace("{today}", today))
