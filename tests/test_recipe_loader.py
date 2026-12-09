from pathlib import Path

import yaml


def test_americano_recipe():

    path = Path(
        "cobot1_ws/src/coffee_process/"
        "config/recipes/americano.yaml"
    )

    data = yaml.safe_load(
        path.read_text(
            encoding="utf-8"
        )
    )

    assert "recipe" in data

    recipe = data["recipe"]

    assert recipe["id"] == "americano"

    assert len(
        recipe["steps"]
    ) > 0


def test_recipes_have_cup_colors():
    colors = {}
    for menu in ("americano", "latte", "cappuccino"):
        steps = yaml.safe_load(Path(f"cobot1_ws/src/coffee_process/config/recipes/{menu}.yaml").read_text())["recipe"]["steps"]
        colors[menu] = next(s["cup_color"] for s in steps if s["action"] == "vision_pick")
    assert colors == {"americano": "blue", "latte": "yellow", "cappuccino": "red"}
