import json
import sys
import types
from pathlib import Path
import xml.etree.ElementTree as ET


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
fastmcp_stub = types.ModuleType("fastmcp")
fastmcp_stub.FastMCP = object
sys.modules.setdefault("fastmcp", fastmcp_stub)

from mcp_fairygui.tools import file_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(func):
            self.tools[func.__name__] = func
            return func

        return decorator


def make_project(tmp_path: Path):
    ui_project = tmp_path / "FGUIProject"
    (ui_project / "assets").mkdir(parents=True)
    (ui_project / "FGUIProject.fairy").write_text("{}", encoding="utf-8")
    bridge_path = ui_project / "plugins" / "MCPBridge" / "bridge"
    mcp = FakeMCP()
    file_tools.register(mcp, tmp_path, ui_project, bridge_path)
    return ui_project, bridge_path, mcp.tools


def test_create_package_builds_required_dirs_package_xml_and_reload_command(tmp_path):
    ui_project, bridge_path, tools = make_project(tmp_path)

    result = json.loads(
        tools["fg_create_package"](
            "SearchStreet",
            display_name="搜索街区",
            package_id="pkgsearch",
        )
    )

    package_dir = ui_project / "assets" / "SearchStreet"
    assert result["status"] == "success"
    assert result["package_name"] == "SearchStreet"
    assert result["package_id"] == "pkgsearch"
    assert result["package_dir"] == str(package_dir)
    assert result["created_dirs"] == [
        str(package_dir / "Com"),
        str(package_dir / "wm_res"),
        str(package_dir / "res"),
        str(package_dir / "old_res"),
    ]

    root = ET.parse(package_dir / "package.xml").getroot()
    assert root.tag == "packageDescription"
    assert root.get("id") == "pkgsearch"
    assert root.get("name") == "搜索街区"
    assert root.find("resources") is not None

    commands = list((bridge_path / "commands").glob("auto_reload_*.json"))
    assert len(commands) == 1
    command = json.loads(commands[0].read_text(encoding="utf-8"))
    assert command["action"] == "reload"
    assert command["params"] == {"package_name": "SearchStreet"}


def test_create_package_rejects_existing_package_without_overwrite(tmp_path):
    ui_project, _bridge_path, tools = make_project(tmp_path)
    package_dir = ui_project / "assets" / "SearchStreet"
    package_dir.mkdir()
    (package_dir / "package.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<packageDescription id="oldid"><resources/></packageDescription>\n',
        encoding="utf-8",
    )

    result = json.loads(tools["fg_create_package"]("SearchStreet"))

    assert result["status"] == "error"
    assert result["code"] == "PACKAGE_ALREADY_EXISTS"
    assert "SearchStreet" in result["message"]


def test_create_package_rejects_duplicate_package_id(tmp_path):
    ui_project, _bridge_path, tools = make_project(tmp_path)
    existing = ui_project / "assets" / "Existing"
    existing.mkdir()
    (existing / "package.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<packageDescription id="pkgdup"><resources/></packageDescription>\n',
        encoding="utf-8",
    )

    result = json.loads(
        tools["fg_create_package"](
            "SearchStreet",
            package_id="pkgdup",
        )
    )

    assert result["status"] == "error"
    assert result["code"] == "PACKAGE_ID_ALREADY_EXISTS"
    assert result["existing_package"] == "Existing"


def test_create_package_rejects_invalid_package_name(tmp_path):
    _ui_project, _bridge_path, tools = make_project(tmp_path)

    result = json.loads(tools["fg_create_package"]("搜索街区"))

    assert result["status"] == "error"
    assert result["code"] == "INVALID_PACKAGE_NAME"
