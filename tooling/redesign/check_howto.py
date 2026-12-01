"""Validate the bundled R1 how-to cards and references against the artwork manifest."""

from pathlib import Path

from tooling.redesign.check_assets import RESOURCES, read_json

CATALOG_NAME = "LioHowTo.v1.json"


def validate_howto(resources: Path = RESOURCES) -> tuple[int, int]:
    cards = read_json(resources / CATALOG_NAME)
    if not isinstance(cards, list):
        raise ValueError("how-to cards must be an array")
    artwork = {row["asset"] for row in read_json(resources / "assets.v1.json") if row["kind"] == "howto"}
    seen_topics = set()
    used_assets = set()
    for card in cards:
        topic = card["id"]
        if not isinstance(topic, str) or not topic.strip() or topic in seen_topics:
            raise ValueError(f"invalid or duplicate how-to id {topic!r}")
        seen_topics.add(topic)
        require_copy(card, topic, "title_zh", "title_en")
        steps = card["steps"]
        if not isinstance(steps, list) or not 3 <= len(steps) <= 4:
            raise ValueError(f"{topic}: expected three or four steps")
        for step in steps:
            require_copy(step, topic, "text_zh", "text_en")
            asset = step["asset"]
            if asset not in artwork or asset in used_assets:
                raise ValueError(f"{topic}: unknown or repeated step asset {asset}")
            used_assets.add(asset)
    if extra := artwork - used_assets:
        raise ValueError(f"unreferenced how-to artwork: {', '.join(sorted(extra))}")
    return len(cards), len(used_assets)


def require_copy(row, topic, *fields):
    for field in fields:
        value = row[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{topic}: missing {field}")


if __name__ == "__main__":
    topics, steps = validate_howto()
    print(f"PASS: {topics} topics and {steps} bilingual steps")
