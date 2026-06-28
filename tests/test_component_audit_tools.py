import json
import sys
import types
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
fastmcp_stub = types.ModuleType("fastmcp")
fastmcp_stub.FastMCP = object
sys.modules.setdefault("fastmcp", fastmcp_stub)

from mcp_fairygui.tools import component_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(func):
            self.tools[func.__name__] = func
            return func

        return decorator


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def make_project(tmp_path: Path):
    ui_project = tmp_path / "FGUIProject"
    package = ui_project / "assets" / "PackageA"
    package.mkdir(parents=True)

    write_text(
        package / "package.xml",
        """
        <?xml version="1.0" encoding="utf-8"?>
        <packageDescription id="pkgA">
          <resources>
            <component id="main01" name="MainPage.xml" path="/" exported="true"/>
            <component id="broken01" name="BrokenPage.xml" path="/" exported="true"/>
            <component id="item01" name="Item.xml" path="/Com/"/>
            <image id="imgbg" name="bg.png" path="/res/" width="100" height="100" scale9grid="10,10,80,80"/>
            <image id="imgplain" name="plain.png" path="/res/" width="20" height="20"/>
            <font id="font01" name="main.ttf" path="/font/"/>
          </resources>
        </packageDescription>
        """,
    )

    write_text(
        package / "MainPage.xml",
        """
        <?xml version="1.0" encoding="utf-8"?>
        <component size="800,600">
          <controller name="state" pages="0,normal,1,empty" selected="0"/>
          <displayList>
            <image id="n1" name="img_bg" src="imgbg" xy="0,0" size="800,600"/>
            <component id="n2" name="com_item" src="item01" xy="20,30" size="200,80">
              <gearDisplay controller="state" pages="0,1"/>
            </component>
            <loader id="n3" name="loader_icon" url="ui://pkgA/imgbg" xy="40,50" size="64,64"/>
            <text id="n4" name="txt_title" text="Hello" font="font01" xy="10,10" size="160,40"/>
          </displayList>
          <transition name="intro" frameRate="24">
            <item time="0" type="XY" target="n2" tween="true" duration="12"/>
          </transition>
        </component>
        """,
    )

    write_text(
        package / "BrokenPage.xml",
        """
        <?xml version="1.0" encoding="utf-8"?>
        <component size="300,200">
          <controller name="state" pages="0,normal,1,empty" selected="2"/>
          <displayList>
            <image id="b1" name="badName" src="missing_img" xy="0,0" size="100,100"/>
            <image id="b2" name="img_plain" src="imgplain" xy="0,0" size="120,120"/>
            <component id="b3" name="com_missing" src="missing_component" xy="0,0" size="50,50"/>
          </displayList>
        </component>
        """,
    )

    write_text(
        package / "Com" / "Item.xml",
        """
        <?xml version="1.0" encoding="utf-8"?>
        <component size="200,80">
          <displayList/>
        </component>
        """,
    )

    mcp = FakeMCP()
    component_tools.register(mcp, tmp_path, ui_project)
    return mcp.tools


def test_component_tree_returns_machine_readable_ui_tree(tmp_path):
    tools = make_project(tmp_path)

    tree = json.loads(tools["fg_component_tree"]("PackageA", "MainPage"))

    assert tree["package"] == "PackageA"
    assert tree["component"] == "MainPage"
    assert tree["size"] == [800, 600]
    assert tree["nodes"][0]["name"] == "img_bg"
    assert tree["nodes"][1]["type"] == "component"
    assert tree["nodes"][1]["resource"]["id"] == "item01"
    assert tree["nodes"][2]["type"] == "loader"
    assert tree["nodes"][2]["resource"]["id"] == "imgbg"
    assert tree["transitions"][0]["name"] == "intro"


def test_component_controllers_include_pages_defaults_and_gear_bindings(tmp_path):
    tools = make_project(tmp_path)

    controllers = json.loads(tools["fg_component_controllers"]("PackageA", "MainPage"))

    assert controllers["controllers"][0]["name"] == "state"
    assert controllers["controllers"][0]["selected"] == 0
    assert controllers["controllers"][0]["pages"][1]["name"] == "empty"
    assert controllers["gear_bindings"] == [
        {
            "element_id": "n2",
            "element_name": "com_item",
            "gear_type": "gearDisplay",
            "controller": "state",
            "pages": ["0", "1"],
            "values": [],
            "default": "",
        }
    ]


def test_component_refs_resolves_assets_and_reports_missing_references(tmp_path):
    tools = make_project(tmp_path)

    refs = json.loads(tools["fg_component_refs"]("PackageA", "BrokenPage"))

    assert refs["references"]["images"][0]["id"] == "missing_img"
    assert refs["references"]["components"][0]["id"] == "missing_component"
    assert refs["missing_references"] == [
        {
            "kind": "image",
            "id": "missing_img",
            "node": "badName",
            "source": "src",
        },
        {
            "kind": "component",
            "id": "missing_component",
            "node": "com_missing",
            "source": "src",
        },
    ]


def test_validate_component_reports_missing_refs_names_scale9_and_controller_state(tmp_path):
    tools = make_project(tmp_path)

    report = tools["fg_validate_component"]("PackageA", "BrokenPage")

    assert "缺失资源: image missing_img" in report
    assert "缺失资源: component missing_component" in report
    assert "命名不规范: badName" in report
    assert "九宫格缺失: img_plain" in report
    assert "控制器默认页越界: state selected=2" in report


def test_validate_package_and_batch_check_report_multiple_components(tmp_path):
    tools = make_project(tmp_path)

    package_report = tools["fg_validate_package"]("PackageA")
    batch_report = tools["fg_batch_check"]("PackageA", "MainPage,BrokenPage")

    assert "PackageA/MainPage" in package_report
    assert "PackageA/BrokenPage" in package_report
    assert "发现 5 个问题" in package_report
    assert "Batch Check: PackageA" in batch_report
    assert "BrokenPage" in batch_report
