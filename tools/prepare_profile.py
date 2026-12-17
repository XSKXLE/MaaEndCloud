"""Prepare review artifacts only. Does not change MXU config or run game tasks."""

from pathlib import Path
import copy
import json
import re

from jsonc import loads

ROOT = Path(__file__).resolve().parents[1]
INSTALLED = Path("/Applications/MaaEnd.app/Contents/MacOS")
OUT = ROOT / "outputs"


def definitions():
    tasks, options = {}, {}
    for path in sorted((INSTALLED / "tasks").rglob("*.json")):
        document = loads(path.read_text())
        tasks.update({task["name"]: task for task in document.get("task", [])})
        options.update(document.get("option", {}))
    return tasks, options


def resolved_options(roots, explicit, definitions):
    result = {}

    def visit(key):
        if key in result:
            return
        option = definitions[key]
        kind = option.get("type", "select")
        if kind in ("input", "hotkey"):
            fields = option.get("inputs", option.get("hotkeys", []))
            value = {field["name"]: field.get("default", "") for field in fields}
            given = explicit.get(key, {})
            assert isinstance(given, dict) and set(given) <= set(value), key
            value.update(given)
            for field in fields:
                if field.get("verify"):
                    assert re.fullmatch(field["verify"], value[field["name"]]), key
            result[key] = value
            return
        cases = option.get("cases", [])
        default = option.get("default_case", [] if kind == "checkbox" else cases[0]["name"])
        value = copy.deepcopy(explicit.get(key, default))
        selected = value if isinstance(value, list) else [value]
        names = {case["name"] for case in cases}
        assert set(selected) <= names, (key, selected)
        result[key] = value
        for case in cases:
            if case["name"] in selected:
                for child in case.get("option", []):
                    visit(child)

    for root in roots:
        visit(root)
    assert set(explicit) <= set(result), f"Unreachable explicit options: {set(explicit) - set(result)}"
    return result


def main():
    tasks, options = definitions()
    original = loads((INSTALLED / "tasks/preset/DailyFull.json").read_text())["preset"][0]
    preset = copy.deepcopy(original)
    preset["name"] = "DailyFullCloudV1"
    preset["label"] = "云终末地日常（开发验收）"
    preset["description"] = "开发评审配置，13 项尚待实机验收。"
    preset["pretask"] = []
    changes = {
        "DijiangRewards": {
            "AutoExtractSeed": "No", "ClueSetting": "Yes", "ClueSend": {"MaxClueSend": "0"},
            "SendCluesDirect": "No", "QuickGiveDuplicateClues": "No",
        },
        "CreditShoppingN2": {
            "CreditShoppingClueSend": {"MaxClueSendWhenInsufficient": "0"},
            "CreditShoppingQuickGiveDuplicateClues": "No",
            "CreditShoppingPriority1AutoGetCredits": "No", "CreditShoppingPriority2AutoGetCredits": "No",
        },
        "AutoStockpile": {"AutoStockpileAllowDataUpload": "No"},
        "ProtocolSpace": {"ProtocolSpaceUseSpMedication": "EndTask", "ProtocolSpaceFailedCount": "ProtocolSpaceFailedCount1"},
    }
    records = []
    for item in preset["task"]:
        name = item["name"]
        if name in changes:
            item.setdefault("option", {}).update(changes[name])
        task = tasks[name]
        effective = resolved_options(task.get("option", []), item.get("option", {}), options)
        records.append({
            "task": name, "entry": task["entry"],
            "upstream_mac_controller_allowed": all(
                name in task.get("controller", []) for name in ["MacOS-Front", "MacOS-Background"]
            ),
            "native_capture": "not_verified", "recognition": "not_verified", "input": "not_verified",
            "end_to_end": "not_verified", "effective_options": effective,
        })
    assert len(records) == 13
    outputs = {
        "DailyFullCloudV1.json": {"preset": [preset]},
        "acceptance-matrix.json": {
            "definition_source": str(INSTALLED), "definition_version": "v2.34.0",
            "execution_enabled": False, "records": records,
        },
    }
    OUT.mkdir(exist_ok=True)
    for name, document in outputs.items():
        path = OUT / name
        path.write_text(json.dumps(document, ensure_ascii=False, indent=4) + "\n")
        assert json.loads(path.read_text()) == document
    saved = json.loads((OUT / "DailyFullCloudV1.json").read_text())["preset"][0]
    saved_options = {item["name"]: item.get("option", {}) for item in saved["task"]}
    assert not saved["pretask"]
    for task, required in changes.items():
        for key, value in required.items():
            assert saved_options[task][key] == value
    unsupported = [record["task"] for record in records if not record["upstream_mac_controller_allowed"]]
    print(f"Prepared and reread {len(records)} tasks; unchanged upstream Mac restrictions: {', '.join(unsupported)}")


if __name__ == "__main__":
    main()
