import json
import sys
import types
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
fastmcp_stub = types.ModuleType("fastmcp")
fastmcp_stub.FastMCP = object
sys.modules.setdefault("fastmcp", fastmcp_stub)

from mcp_fairygui.tools import editor_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(func):
            self.tools[func.__name__] = func
            return func

        return decorator


def register_editor_tools(tmp_path: Path):
    mcp = FakeMCP()
    editor_tools.register(mcp, tmp_path / "bridge")
    return mcp.tools


def test_capture_state_opens_component_switches_controller_and_returns_screenshot(monkeypatch, tmp_path):
    tools = register_editor_tools(tmp_path)
    screenshot_path = tmp_path / "bridge" / "screenshots" / "state_empty.png"
    calls = []

    def fake_send_command(action, params, timeout_ms=5000):
        calls.append((action, params, timeout_ms))
        if action == "open_component":
            return {"status": "success", "data": {"url": "ui://pkg/MainPage"}}
        if action == "start_test":
            return {"status": "success", "data": {"item_name": "MainPage"}}
        if action == "switch_controller":
            return {"status": "success", "data": {"oldIndex": 0, "newIndex": 1, "totalPages": 2}}
        if action == "capture_preview":
            return {
                "status": "success",
                "data": {
                    "path": str(screenshot_path),
                    "screenshot": "state_empty.png",
                    "capture_source": "preview_root",
                },
            }
        raise AssertionError(f"unexpected action: {action}")

    monkeypatch.setattr(editor_tools, "_send_command", fake_send_command)

    result = json.loads(
        tools["fg_editor_capture_state"](
            "Pkg",
            "MainPage",
            controller_name="state",
            page_index=1,
            save_name="state_empty",
            device_name="iPhone X",
        )
    )

    assert result["status"] == "success"
    assert result["package_name"] == "Pkg"
    assert result["component_name"] == "MainPage"
    assert result["controller_name"] == "state"
    assert result["page_index"] == 1
    assert result["device_name"] == "iPhone X"
    assert result["screenshot_path"] == str(screenshot_path)
    assert result["screenshot"] == "state_empty.png"
    assert result["capture_source"] == "preview_root"
    assert [step["action"] for step in result["steps"]] == [
        "open_component",
        "start_test",
        "switch_controller",
        "capture_preview",
    ]
    assert calls == [
        ("open_component", {"package_name": "Pkg", "component_name": "MainPage"}, 5000),
        ("start_test", {"package_name": "Pkg", "component_name": "MainPage", "device_name": "iPhone X"}, 10000),
        ("switch_controller", {"controller_name": "state", "page_index": 1}, 5000),
        ("capture_preview", {"save_name": "state_empty", "device_name": "iPhone X"}, 10000),
    ]


def test_capture_state_stops_when_controller_switch_fails(monkeypatch, tmp_path):
    tools = register_editor_tools(tmp_path)
    calls = []

    def fake_send_command(action, params, timeout_ms=5000):
        calls.append(action)
        if action in {"open_component", "start_test"}:
            return {"status": "success", "data": {}}
        if action == "switch_controller":
            return {"status": "error", "error": "controller not found"}
        if action == "capture_preview":
            raise AssertionError("capture_preview should not run after controller failure")
        raise AssertionError(f"unexpected action: {action}")

    monkeypatch.setattr(editor_tools, "_send_command", fake_send_command)

    result = json.loads(
        tools["fg_editor_capture_state"](
            "Pkg",
            "MainPage",
            controller_name="missing",
            page_index=0,
        )
    )

    assert result["status"] == "error"
    assert result["code"] == "SWITCH_CONTROLLER_FAILED"
    assert result["failed_step"] == "switch_controller"
    assert result["message"] == "controller not found"
    assert calls == ["open_component", "start_test", "switch_controller"]


def test_capture_state_falls_back_to_editor_screenshot_when_preview_capture_fails(monkeypatch, tmp_path):
    tools = register_editor_tools(tmp_path)
    calls = []
    captured_paths = []

    def fake_send_command(action, params, timeout_ms=5000):
        calls.append(action)
        if action in {"open_component", "start_test"}:
            return {"status": "success", "data": {}}
        if action == "capture_preview":
            return {"status": "error", "error": "Texture2D.GetPixels out of bounds"}
        raise AssertionError(f"unexpected action: {action}")

    def fake_capture_editor_screenshot(path):
        captured_paths.append(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"png")
        return True

    monkeypatch.setattr(editor_tools, "_send_command", fake_send_command)
    monkeypatch.setattr(editor_tools, "ensure_editor_active", lambda: True)
    monkeypatch.setattr(editor_tools, "capture_editor_screenshot", fake_capture_editor_screenshot)

    result = json.loads(
        tools["fg_editor_capture_state"](
            "Pkg",
            "MainPage",
            save_name="fallback_capture",
        )
    )

    assert result["status"] == "success"
    assert result["fallback"] is True
    assert result["capture_source"] == "editor_window_fallback"
    assert result["screenshot"] == "fallback_capture.png"
    assert result["screenshot_path"].endswith("fallback_capture.png")
    assert result["preview_capture_error"] == "Texture2D.GetPixels out of bounds"
    assert captured_paths == [result["screenshot_path"]]
    assert [step["action"] for step in result["steps"]] == [
        "open_component",
        "start_test",
        "capture_preview",
        "editor_screenshot_fallback",
    ]
    assert calls == ["open_component", "start_test", "capture_preview"]


def test_select_node_supports_path_selector(monkeypatch, tmp_path):
    tools = register_editor_tools(tmp_path)
    calls = []

    def fake_send_command(action, params, timeout_ms=5000):
        calls.append((action, params, timeout_ms))
        assert action == "select_node"
        return {
            "status": "success",
            "data": {
                "selected": True,
                "selector": "Com/title",
                "by": "path",
                "node": {
                    "id": "n42",
                    "name": "title",
                    "path": "Com/title",
                    "type": "text",
                },
                "selection_verified": True,
                "inspector_synced": False,
                "note": "selection updated",
            },
        }

    monkeypatch.setattr(editor_tools, "_send_command", fake_send_command)

    result = json.loads(tools["fg_editor_select_node"]("Com/title", by="path"))

    assert result["status"] == "success"
    assert result["selector"] == "Com/title"
    assert result["by"] == "path"
    assert result["node"]["id"] == "n42"
    assert result["selection_verified"] is True
    assert calls == [
        ("select_node", {"selector": "Com/title", "by": "path"}, 5000),
    ]


def test_jump_resource_by_id_returns_resource_and_warning(monkeypatch, tmp_path):
    tools = register_editor_tools(tmp_path)
    calls = []

    def fake_send_command(action, params, timeout_ms=5000):
        calls.append((action, params, timeout_ms))
        assert action == "jump_resource"
        return {
            "status": "success",
            "data": {
                "jumped": True,
                "package_name": "Pkg",
                "resource": {
                    "id": "imgbg",
                    "name": "bg.png",
                    "path": "/res/",
                    "type": "image",
                    "url": "ui://pkg/imgbg",
                },
                "method": "docView:OpenDocument",
                "warning": "non-component resource open depends on FairyEditor",
            },
        }

    monkeypatch.setattr(editor_tools, "_send_command", fake_send_command)

    result = json.loads(tools["fg_editor_jump_resource"]("Pkg", resource_id="imgbg"))

    assert result["status"] == "success"
    assert result["jumped"] is True
    assert result["package_name"] == "Pkg"
    assert result["resource"]["id"] == "imgbg"
    assert result["warning"] == "non-component resource open depends on FairyEditor"
    assert calls == [
        ("jump_resource", {"package_name": "Pkg", "resource_id": "imgbg"}, 5000),
    ]
