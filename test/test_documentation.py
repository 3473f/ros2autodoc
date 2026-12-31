from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rclpy.task import Future

from ros2autodoc import api
from ros2autodoc.api import node_interface_collector
from ros2autodoc.api.doc_writer import write_documentation_file


def interfaces():
    return {kind: {} for kind in api.INTERFACE_TYPES}


@pytest.mark.parametrize("as_future", [False, True])
def test_parameter_names(as_future):
    names = ["rate", "count"]
    result = names
    if as_future:
        result = Future()
        result.set_result(SimpleNamespace(result=SimpleNamespace(names=names)))

    collector = api.NodeInterfaceCollector(None, "talker")
    with (
        patch.object(
            node_interface_collector, "call_list_parameters", return_value=result
        ),
        patch.object(node_interface_collector, "call_describe_parameters") as describe,
    ):
        describe.return_value.descriptors = []
        assert collector._get_parameters()[0] == ["count", "rate"]
        describe.assert_called_once_with(
            node=None, node_name="talker", parameter_names=["count", "rate"]
        )


@pytest.mark.parametrize("result", [None, Future()])
def test_parameter_service_unavailable(result):
    collector = api.NodeInterfaceCollector(None, "talker")
    with patch.object(
        node_interface_collector, "call_list_parameters", return_value=result
    ):
        with pytest.raises(RuntimeError, match="talker"):
            collector._get_parameters()


def test_generate_and_check(tmp_path):
    path = str(tmp_path / "README.md")
    live = interfaces()
    for kind in live:
        live[kind][kind + "_example"] = {"type": "String", "description": kind}

    with patch.object(api, "NodeInterfaceCollector", autospec=True) as collector:
        collector.return_value.get_interfaces.return_value = live
        api.document_node(None, "demo", "talker", path)
        parser = api.DocParser(path)
        parser.parse()
        assert parser.get_nodes() == {"talker": live}
        assert api.check_node_documentation(None, "talker", path)
        assert not api.check_node_documentation(None, "missing", path)
        live["parameters"]["parameters_example"]["type"] = "Integer"
        assert not api.check_node_documentation(None, "talker", path)


def test_update_preserves_descriptions_and_other_nodes(tmp_path):
    path = tmp_path / "README.md"
    preamble = ["# Custom overview\n", "## Nodes\n"]
    talker = interfaces()
    talker["parameters"]["rate"] = {"type": "int", "description": "Rate in Hz"}
    talker["publishers"]["old"] = {"type": "String", "description": "Obsolete"}
    listener = interfaces()
    listener["subscribers"]["msg"] = {"type": "String", "description": "Input"}
    write_documentation_file(
        str(path), "demo", preamble, {"talker": talker, "listener": listener}
    )

    live = interfaces()
    live["parameters"]["rate"] = {"type": "double", "description": api.TODO}
    live["publishers"]["msg"] = {"type": "String", "description": "Output"}
    with patch.object(api, "NodeInterfaceCollector", autospec=True) as collector:
        collector.return_value.get_interfaces.return_value = live
        for _ in range(2):
            parser = api.DocParser(path)
            parser.parse()
            api.update_node_interface(
                None, "talker", parser.get_node_interface("talker")
            )
            write_documentation_file(
                str(path), "demo", parser.text_to_keep, parser.nodes
            )

    result = api.DocParser(path)
    result.parse()
    assert result.text_to_keep == preamble
    assert result.get_node_interface("listener") == listener
    assert path.read_text().count("### talker\n") == 1
    updated = result.get_node_interface("talker")
    assert updated["parameters"]["rate"] == {
        "type": "double",
        "description": "Rate in Hz",
    }
    assert updated["publishers"] == live["publishers"]
