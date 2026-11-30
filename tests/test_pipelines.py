import copy
import json
from unittest.mock import Mock

import pytest

from viafoundry.pipelines import (
    DEFAULT_PIPE_CONFIG,
    PipelineBuilder,
    PipelineGraphError,
    Pipelines,
    parse_edge,
    parse_nodes,
    validate_node_settings,
)


def _param(pid, name, file_type, qualifier, sname=None):
    return {"parameter_id": pid, "name": name, "file_type": file_type, "qualifier": qualifier, "sname": sname or name}


# Slot lists as GET /api/v1/process/{id} returned them on 2026-10-19.
PROCESSES = {
    3017: {"name": "gpu_smoke_check",
           "inputs": [_param(252, "text", "text", "val", "label")],
           "outputs": [_param(201, "outputFileTxt", "txt", "file", '"gpu_check.txt"')]},
    2357: {"name": "Xenium_Download_Dataset",
           "inputs": [_param(639, "samplesheet", "samplesheet", "set")],
           "outputs": [_param(131, "outputDir", "directory", "set")]},
    2356: {"name": "Xenium_Data_Analysis",
           "inputs": [_param(637, "inputDir", "directory", "set"),
                      _param(547, "inputFileTsv", "tsv", "file", "metadatasheet"),
                      _param(638, "inputFileTsv", "tsv", "set", "cellstats")],
           "outputs": [_param(385, "rdsFile", "RDS", "file"), _param(164, "outputHTML", "html", "file")]},
}

# Pipeline 1777 as the editor saved it.
DETAILS_1777 = {
    "updateAllowed": True,
    "pipeline": {"main_pipeline_1777": {
        "id": 1777, "name": "GPU smoke check (bootcamp)", "summary": "s", "description": "",
        "pipeline_group_id": 667, "pipeline_type": "ViaFoundry", "version": "1.0.0",
        "rev_comment": "Initial Version", "perms": 3, "pin": "false", "publicly_searchable": "false",
        "script_pipe_config": DEFAULT_PIPE_CONFIG, "script_pipe_header": "", "script_pipe_footer": "",
        "script_mode_header": "groovy", "script_mode_footer": "groovy",
        "publish_web_dir": "", "publish_web_app_dir": "", "publish_dmeta_dir": "",
        "nodes": json.dumps({"g-1": [354.6, 389, "3017", "gpu_smoke_check", {}],
                             "g-2": [82.3, 453.7, "inPro", "inputParam", {}],
                             "g-3": [768.0, 453.7, "outPro", "outputParam", {}]}),
        "edges": json.dumps({"edges": ["o-inPro-1-252-2_i-3017-0-252-1", "i-outPro-1-201-3_o-3017-0-201-1"]}),
        "mainG": json.dumps({"mainG": [61.9, 72.4, 0.7]}),
    }},
}

EDGES_1545 = [
    "o-2357-0-131-5_i-2356-0-637-0", "o-inPro-1-639-7_i-2357-0-639-5", "o-inPro-1-638-9_i-2356-1-547-0",
    "o-inPro-1-638-9_i-2356-2-638-0", "i-outPro-1-164-4_o-2356-1-164-0", "i-outPro-1-385-3_o-2356-0-385-0",
]
NODES_1545 = {"g-0": [0, 0, "2356", "Xenium_Data_Analysis", {}], "g-3": [0, 0, "outPro", "Analysis_Results_RDS", {"pubWeb": "rdata"}],
              "g-4": [0, 0, "outPro", "HTML_Report", {"pubWeb": "html"}], "g-5": [0, 0, "2357", "Xenium_Download_Dataset", {}],
              "g-7": [0, 0, "inPro", "samplesheet", {}], "g-9": [0, 0, "inPro", "metadatasheet", {}]}


@pytest.fixture
def builder():
    return PipelineBuilder(lambda pid: PROCESSES[pid])


def _shape(nodes, edges):
    """Edges with node keys replaced by node names, so graphs numbered differently compare equal."""
    name = {k: n["nodeName"] for k, n in nodes.items()}
    shaped = set()
    for edge in edges:
        src, dst = parse_edge(edge)
        shaped.add((name[src["node"]], src["param"], src["slot"], src["parameterId"],
                    name[dst["node"]], dst["param"], dst["slot"], dst["parameterId"]))
    return shaped


def test_builder_reproduces_1777_exactly(builder):
    proc = builder.add_process(3017)
    inp = builder.add_input("inputParam")
    out = builder.add_output("outputParam")
    builder.connect(inp, proc)
    builder.connect(proc, out)
    saved = parse_nodes(DETAILS_1777["pipeline"]["main_pipeline_1777"]["nodes"])
    assert builder.edges == ["o-inPro-1-252-2_i-3017-0-252-1", "i-outPro-1-201-3_o-3017-0-201-1"]
    assert {k: (n["param"], n["nodeName"]) for k, n in builder.nodes.items()} == \
        {k: (n["param"], n["nodeName"]) for k, n in saved.items()}


def test_builder_reproduces_1545_graph(builder):
    download = builder.add_process(2357)
    analysis = builder.add_process(2356)
    samples = builder.add_input("samplesheet")
    meta = builder.add_input("metadatasheet")
    rds = builder.add_output("Analysis_Results_RDS", publish="rdata")
    html = builder.add_output("HTML_Report", publish="html")
    builder.connect(download, analysis, input="inputDir")
    builder.connect(samples, download)
    builder.connect(meta, analysis, input=2)  # first target sets the input's parameter id (638)
    builder.connect(meta, analysis, input="metadatasheet")
    builder.connect(analysis, html, output="outputHTML")
    builder.connect(analysis, rds, output=385)
    assert _shape(builder.nodes, builder.edges) == _shape(parse_nodes(json.dumps(NODES_1545)), EDGES_1545)
    assert builder.nodes[rds]["nodeSettings"] == {"pubWeb": "rdata"}


def test_input_takes_the_first_targets_parameter_id(builder):
    analysis = builder.add_process(2356)
    meta = builder.add_input("metadatasheet")
    builder.connect(meta, analysis, input=2)
    second = builder.connect(meta, analysis, input=1)
    assert second.startswith("o-inPro-1-638-")


def test_type_mismatch_is_refused(builder):
    smoke = builder.add_process(3017)
    analysis = builder.add_process(2356)
    with pytest.raises(PipelineGraphError, match="wants"):
        builder.connect(smoke, analysis, input="inputDir")


def test_input_feeding_two_types_is_refused(builder):
    download = builder.add_process(2357)
    analysis = builder.add_process(2356)
    inp = builder.add_input("x")
    builder.connect(inp, download)
    with pytest.raises(PipelineGraphError):
        builder.connect(inp, analysis, input="inputDir")


def test_ambiguous_slot_must_be_named(builder):
    analysis = builder.add_process(2356)
    with pytest.raises(PipelineGraphError, match="name the one"):
        builder.connect(builder.add_input("x"), analysis)


def test_slot_cannot_take_two_edges(builder):
    download = builder.add_process(2357)
    builder.connect(builder.add_input("a"), download)
    with pytest.raises(PipelineGraphError, match="already connected"):
        builder.connect(builder.add_input("b"), download)


def test_same_edge_twice_is_kept_once(builder):
    smoke = builder.add_process(3017)
    inp = builder.add_input("in")
    builder.connect(inp, smoke)
    builder.connect(inp, smoke)
    assert len(builder.edges) == 1


@pytest.mark.parametrize("direction", ["out_to_proc", "in_to_out"])
def test_wrong_direction_is_refused(builder, direction):
    smoke = builder.add_process(3017)
    inp, out = builder.add_input("in"), builder.add_output("out")
    with pytest.raises(PipelineGraphError):
        if direction == "out_to_proc":
            builder.connect(out, smoke)
        else:
            builder.connect(inp, out)


def test_get_pipeline_parses_graph_fields():
    client = Mock()
    client.call.return_value = DETAILS_1777
    p = Pipelines(client).get_pipeline(1777)
    client.call.assert_called_once_with("GET", "/api/pipeline/v1/1777/details")
    assert p["nodes"]["g-2"] == {"nodeName": "inputParam", "xCoordinate": 82.3, "yCoordinate": 453.7, "param": "inPro", "nodeSettings": {}}
    assert p["edges"][0] == "o-inPro-1-252-2_i-3017-0-252-1"
    assert p["mainG"] == [61.9, 72.4, 0.7]


def test_create_pipeline_is_private_by_default():
    client = Mock()
    Pipelines(client).create_pipeline("P", 667, nodes={"g-1": {}}, edges=["e"])
    method, endpoint = client.call.call_args.args
    body = client.call.call_args.kwargs["data"]
    assert (method, endpoint) == ("POST", "/api/pipeline/v1")
    assert "id" not in body
    assert body["permission"] == 3 and body["pipelineGroupId"] == 667
    assert body["nodes"] == {"g-1": {}} and body["edges"] == ["e"]


def test_update_pipeline_resends_unchanged_fields():
    client = Mock()
    client.call.side_effect = [DETAILS_1777, {"id": 1777}]
    Pipelines(client).update_pipeline(1777, name="Renamed")
    body = client.call.call_args.kwargs["data"]
    assert body["id"] == 1777 and body["name"] == "Renamed"
    assert body["pipelineGroupId"] == 667 and body["permission"] == 3
    assert body["scriptPipeConfig"] == DEFAULT_PIPE_CONFIG
    assert body["edges"] == ["o-inPro-1-252-2_i-3017-0-252-1", "i-outPro-1-201-3_o-3017-0-201-1"]
    assert body["nodes"]["g-1"]["param"] == "3017"


def test_update_pipeline_refuses_unknown_fields():
    client = Mock()
    client.call.return_value = DETAILS_1777
    with pytest.raises(ValueError, match="pipeline_group_id"):
        Pipelines(client).update_pipeline(1777, pipeline_group_id=1)
    assert client.call.call_count == 1


def test_builder_from_saved_pipeline_numbers_after_existing():
    client = Mock()
    client.call.side_effect = lambda method, endpoint, **kw: DETAILS_1777 if "details" in endpoint else PROCESSES[3017]
    b = Pipelines(client).builder(1777)
    assert b.add_output("second") == "g-4"


def test_client_exposes_pipelines(client):
    assert isinstance(client.pipelines, Pipelines)


# Modules: another pipeline used as a node, param "p<pipeline id>". Its edge
# ends are pi-<inner process>-<port order>-<inner parameter>-<N> and po-...,
# numbered as the backend's module-ports.ts numbers them.

def _pipeline_details(pipeline_id, name, nodes, edges):
    """Details as GET /api/pipeline/v1/{id}/details returns them."""
    saved = dict(DETAILS_1777["pipeline"]["main_pipeline_1777"], id=pipeline_id, name=name,
                 nodes=json.dumps(nodes), edges=json.dumps({"edges": edges}))
    return {"updateAllowed": True, "pipeline": {f"main_pipeline_{pipeline_id}": saved}}


MODULE_PROCESSES = {
    **PROCESSES,
    9001: {"name": "make_sheet", "inputs": [],
           "outputs": [_param(901, "sheet", "samplesheet", "set")]},
    9002: {"name": "show_html", "inputs": [_param(902, "page", "html", "file")],
           "outputs": [_param(903, "shown", "html", "file")]},
}

# Pipeline 1800 uses 1777 as a module on g-1, as the editor saved it.
NODES_1800 = {"g-1": [300, 400, "p1777", "GPU smoke module", {}], "g-2": [80, 450, "inPro", "label", {}],
              "g-3": [700, 450, "outPro", "report", {}]}
EDGES_1800 = ["o-inPro-1-252-2_pi-3017-0-252-1", "i-outPro-1-201-3_po-3017-0-201-1"]

# Pipeline 1900 takes an html page into process 9002, so a 1545 module output can feed it.
NODES_1900 = {"g-1": [0, 0, "9002", "show_html", {}], "g-2": [0, 0, "inPro", "page", {}],
              "g-3": [0, 0, "outPro", "shown", {}]}
EDGES_1900 = ["o-inPro-1-902-2_i-9002-0-902-1", "i-outPro-1-903-3_o-9002-0-903-1"]


def _pipelines(extra=None):
    """Pipeline id -> pipeline as Pipelines.get_pipeline returns it."""
    details = {
        1777: DETAILS_1777,
        1545: _pipeline_details(1545, "Xenium", NODES_1545, EDGES_1545),
        1800: _pipeline_details(1800, "Uses a module", NODES_1800, EDGES_1800),
        1900: _pipeline_details(1900, "Show html", NODES_1900, EDGES_1900),
        **(extra or {}),
    }
    return {pid: Pipelines(Mock(call=Mock(return_value=d))).get_pipeline(pid) for pid, d in details.items()}


@pytest.fixture
def modular():
    pipelines = _pipelines()
    return PipelineBuilder(lambda pid: MODULE_PROCESSES[pid], get_pipeline=lambda pid: pipelines[pid])


@pytest.mark.parametrize("edge,source,target", [
    ("o-inPro-1-252-2_pi-3017-0-252-1", "o", "pi"),
    ("pi-3017-0-252-1_o-inPro-1-252-2", "o", "pi"),
    ("i-outPro-1-201-3_po-3017-0-201-1", "po", "i"),
    ("po-3017-0-201-1_i-outPro-1-201-3", "po", "i"),
    ("pi-9002-0-902-4_po-2356-0-164-1", "po", "pi"),
])
def test_parse_edge_puts_module_ends_in_dataflow_order(edge, source, target):
    src, dst = parse_edge(edge)
    assert (src["side"], dst["side"]) == (source, target)


def test_module_ports_follow_the_backend_numbering(modular):
    # One input per distinct inPro end in first appearance order, carrying the
    # last consumer (g-9 feeds 547 then 638); one output per outPro edge in order.
    assert modular.module_ports(1545) == {
        "inputs": [
            {"slot": 0, "name": "samplesheet", "process_id": 2357, "parameter_id": 639,
             "file_type": "samplesheet", "qualifier": "set"},
            {"slot": 1, "name": "metadatasheet", "process_id": 2356, "parameter_id": 638,
             "file_type": "tsv", "qualifier": "set"},
        ],
        "outputs": [
            {"slot": 0, "name": "HTML_Report", "process_id": 2356, "parameter_id": 164,
             "file_type": "html", "qualifier": "file"},
            {"slot": 1, "name": "Analysis_Results_RDS", "process_id": 2356, "parameter_id": 385,
             "file_type": "RDS", "qualifier": "file"},
        ],
    }


def test_module_ports_of_a_nested_module_take_types_from_the_inner_process(modular):
    ports = modular.module_ports(1800)
    assert [(p["name"], p["process_id"], p["parameter_id"], p["file_type"], p["qualifier"]) for p in ports["inputs"]] == \
        [("label", 3017, 252, "text", "val")]
    assert [(p["name"], p["process_id"], p["parameter_id"], p["file_type"]) for p in ports["outputs"]] == \
        [("report", 3017, 201, "txt")]


def test_add_module_names_the_node_after_the_pipeline(modular):
    node = modular.add_module(1777)
    assert modular.nodes[node]["param"] == "p1777"
    assert modular.nodes[node]["nodeName"] == "GPU smoke check (bootcamp)"
    assert modular.nodes[modular.add_module(1777, name="again", x=5, y=6)]["nodeName"] == "again"


def test_builder_reproduces_1800_exactly(modular):
    module = modular.add_module(1777, name="GPU smoke module")
    label, report = modular.add_input("label"), modular.add_output("report")
    modular.connect(label, module)
    modular.connect(module, report)
    assert modular.edges == EDGES_1800
    assert {k: (n["param"], n["nodeName"]) for k, n in modular.nodes.items()} == \
        {k: (n[2], n[3]) for k, n in NODES_1800.items()}


def test_module_ports_are_picked_by_name_or_slot(modular):
    module = modular.add_module(1545)  # g-1
    sheet, meta = modular.add_input("sheet"), modular.add_input("meta")  # g-2, g-3
    rds = modular.add_output("rds")  # g-4
    assert modular.connect(sheet, module, input="samplesheet") == "o-inPro-1-639-2_pi-2357-0-639-1"
    assert modular.connect(meta, module, input=1) == "o-inPro-1-638-3_pi-2356-1-638-1"
    assert modular.connect(module, rds, output="Analysis_Results_RDS") == "i-outPro-1-385-4_po-2356-1-385-1"


def test_process_to_module_module_to_process_and_module_to_module(modular):
    make = modular.add_process(9001)  # g-1
    xenium = modular.add_module(1545)  # g-2
    show = modular.add_process(9002)  # g-3
    page = modular.add_module(1900)  # g-4
    assert modular.connect(make, xenium, input=0) == "o-9001-0-901-1_pi-2357-0-639-2"
    assert modular.connect(xenium, show, output="HTML_Report") == "po-2356-0-164-2_i-9002-0-902-3"
    assert modular.connect(xenium, page, output=0) == "po-2356-0-164-2_pi-9002-0-902-4"


def test_a_module_port_of_another_type_is_refused(modular):
    smoke = modular.add_process(3017)
    xenium = modular.add_module(1545)
    with pytest.raises(PipelineGraphError, match="wants"):
        modular.connect(smoke, xenium, input="samplesheet")


def test_an_unknown_module_port_is_refused(modular):
    xenium = modular.add_module(1545)
    with pytest.raises(PipelineGraphError, match="no input matching 'nope'"):
        modular.connect(modular.add_input("x"), xenium, input="nope")
    with pytest.raises(PipelineGraphError, match="name the one"):
        modular.connect(modular.add_input("y"), xenium)


def test_a_module_input_takes_one_edge(modular):
    module = modular.add_module(1777)
    modular.connect(modular.add_input("a"), module)
    with pytest.raises(PipelineGraphError, match="already connected"):
        modular.connect(modular.add_input("b"), module)


def test_an_input_feeding_a_module_cannot_also_feed_another_type():
    pipelines = _pipelines()
    b = PipelineBuilder(lambda pid: MODULE_PROCESSES[pid], parse_nodes(json.dumps(NODES_1800)), list(EDGES_1800),
                        get_pipeline=lambda pid: pipelines[pid])
    smoke = b.add_process(3017)
    assert b.connect("g-2", smoke).startswith("o-inPro-1-252-2_")
    with pytest.raises(PipelineGraphError):
        b.connect("g-2", b.add_process(2357))


def test_a_builder_without_get_pipeline_cannot_add_a_module(builder):
    with pytest.raises(PipelineGraphError, match="get_pipeline"):
        builder.add_module(1777)


def test_an_unreadable_module_is_refused():
    b = PipelineBuilder(lambda pid: PROCESSES[pid], get_pipeline=lambda pid: {})
    with pytest.raises(PipelineGraphError, match="could not be read"):
        b.add_module(42)


@pytest.mark.parametrize("own,module", [(1777, 1777), (1777, 1800)])
def test_a_module_that_holds_the_pipeline_being_built_is_refused(own, module):
    pipelines = _pipelines()
    b = PipelineBuilder(lambda pid: PROCESSES[pid], get_pipeline=lambda pid: pipelines[pid], pipeline_id=own)
    with pytest.raises(PipelineGraphError, match=f"pipeline {own}"):
        b.add_module(module)
    assert b.nodes == {}


def _chain(depth):
    """Pipelines 2001.. each holding the next as a module, the last holding 1777."""
    extra = {}
    for level in range(depth):
        pid = 2001 + level
        inner = 2002 + level if level < depth - 1 else 1777
        extra[pid] = _pipeline_details(pid, f"level {level}", {"g-1": [0, 0, f"p{inner}", "m", {}]}, [])
    return _pipelines(extra)


def test_modules_nest_five_deep_and_no_deeper():
    five = _chain(4)  # 2001 > 2002 > 2003 > 2004 > 1777: five modules deep under the new pipeline
    PipelineBuilder(lambda pid: PROCESSES[pid], get_pipeline=lambda pid: five[pid]).add_module(2001)
    six = _chain(5)
    with pytest.raises(PipelineGraphError, match="5"):
        PipelineBuilder(lambda pid: PROCESSES[pid], get_pipeline=lambda pid: six[pid]).add_module(2001)


def test_a_module_cycle_is_refused():
    cycle = _pipelines({
        2101: _pipeline_details(2101, "a", {"g-1": [0, 0, "p2102", "m", {}]}, []),
        2102: _pipeline_details(2102, "b", {"g-1": [0, 0, "p2101", "m", {}]}, []),
    })
    with pytest.raises(PipelineGraphError, match="itself"):
        PipelineBuilder(lambda pid: PROCESSES[pid], get_pipeline=lambda pid: cycle[pid]).add_module(2101)


def test_pipelines_builder_reads_modules_and_knows_its_own_id():
    details = {1777: DETAILS_1777, 1800: _pipeline_details(1800, "Uses a module", NODES_1800, EDGES_1800)}
    client = Mock()
    client.call.side_effect = lambda method, endpoint, **kw: \
        details[int(endpoint.split("/")[-2])] if "details" in endpoint else PROCESSES[int(endpoint.rsplit("/", 1)[1])]
    assert Pipelines(client).builder().add_module(1777) == "g-1"
    with pytest.raises(PipelineGraphError, match="pipeline 1777"):
        Pipelines(client).builder(1777).add_module(1800)


def test_explicit_key_is_used_and_later_numbers_follow(builder):
    assert builder.add_input("a", key="g-7") == "g-7"
    assert builder.add_process(3017) == "g-8"
    assert builder.nodes["g-7"]["param"] == "inPro"


def test_key_zero_is_allowed(builder):
    assert builder.add_input("a", key="g-0") == "g-0"
    assert builder.add_input("b") == "g-1"


def test_reserved_numbers_are_never_taken_by_automatic_keys_in_any_order(builder):
    builder.reserve_keys(["g-2", "g-5"])
    assert builder.add_process(3017) == "g-6"          # above every reserved number
    assert builder.add_input("x", key="g-2") == "g-2"  # a reserved key can still be added
    assert builder.add_output("o", key="g-5") == "g-5"
    assert builder.add_input("y") == "g-7"
    assert set(builder.nodes) == {"g-6", "g-2", "g-5", "g-7"}


def test_reserve_keys_can_be_called_again(builder):
    builder.reserve_keys(["g-3"])
    builder.reserve_keys(["g-9"])
    assert builder.add_input("a") == "g-10"


def test_no_keys_still_numbers_from_one_as_before(builder):
    assert builder.add_input("a") == "g-1" and builder.add_input("b") == "g-2"


def test_positional_calls_still_work(builder):
    key = builder.add_output("o", "html", 10.0, 20.0)
    assert builder.nodes[key]["nodeSettings"] == {"pubWeb": "html"}
    assert (builder.nodes[key]["xCoordinate"], builder.nodes[key]["yCoordinate"]) == (10.0, 20.0)


def test_a_duplicate_key_is_refused_and_adds_nothing(builder):
    builder.add_input("a", key="g-3")
    with pytest.raises(PipelineGraphError, match=r"g-3 is already used"):
        builder.add_input("b", key="g-3")
    assert list(builder.nodes) == ["g-3"]


def test_an_explicit_key_taken_by_an_earlier_automatic_node_is_refused(builder):
    assert builder.add_process(3017) == "g-1"
    with pytest.raises(PipelineGraphError, match=r"reserve_keys"):
        builder.add_input("a", key="g-1")


@pytest.mark.parametrize("bad", ["", "g-", "g-x", "g-01", "g--1", "G-1", "x-1", "g-1-2", " g-1", "g-1 ", "g-1\n", "g-1234567890", 5])
def test_a_malformed_key_is_refused_by_every_add_and_by_reserve_keys(builder, modular, bad):
    for add in (lambda: builder.add_process(3017, key=bad), lambda: builder.add_input("a", key=bad),
                lambda: builder.add_output("o", key=bad), lambda: builder.reserve_keys([bad]),
                lambda: modular.add_module(1777, key=bad)):
        with pytest.raises(PipelineGraphError, match=r"not of the form g-N"):
            add()
    assert builder.nodes == {}
    assert modular.nodes == {}


def test_a_module_can_take_its_own_key(modular):
    assert modular.add_module(1777, key="g-4") == "g-4"
    assert modular.nodes["g-4"]["param"] == "p1777"


FULL_OUTPUT = {"pubWeb": "html", "pubWebApp": {"app": ["2"], "extension": "html", "launchRunCheck": "false",
               "launchRunId": "", "launchRunParam": None, "mountAppFile": "false"},
               "pubDmeta": {"filename": "f.tsv", "feature": "x"}}
FULL_INPUT = {"defVal": "abc", "dropDown": "a,b", "showSett": "", "inDescOpt": "<b>d</b>", "inLabelOpt": "Label"}


@pytest.mark.parametrize("add,settings", [
    (lambda b, s: b.add_input("a", settings=s), FULL_INPUT),
    (lambda b, s: b.add_output("o", settings=s), FULL_OUTPUT),
    (lambda b, s: b.add_process(3017, settings=s), {"pubWebApp": {"app": ["5"]}}),
])
def test_settings_are_stored_as_given_and_copied(builder, add, settings):
    given = copy.deepcopy(settings)
    key = add(builder, given)
    if "pubWebApp" in given:
        given["pubWebApp"]["app"].append("changed")
    given.clear()
    assert builder.nodes[key]["nodeSettings"] == settings


def test_a_module_takes_settings(modular):
    key = modular.add_module(1777, settings={"pubWebApp": {"app": ["5"]}})
    assert modular.nodes[key]["nodeSettings"] == {"pubWebApp": {"app": ["5"]}}


def test_no_settings_and_none_both_store_an_empty_object(builder):
    assert builder.nodes[builder.add_input("a")]["nodeSettings"] == {}
    assert builder.nodes[builder.add_input("b", settings=None)]["nodeSettings"] == {}


def test_show_sett_empty_string_is_kept(builder):
    key = builder.add_input("a", settings={"showSett": ""})
    assert builder.nodes[key]["nodeSettings"] == {"showSett": ""}


def test_publish_alone_settings_alone_and_agreeing_both_store_pub_web(builder):
    assert builder.nodes[builder.add_output("a", publish="html")]["nodeSettings"] == {"pubWeb": "html"}
    assert builder.nodes[builder.add_output("b", settings={"pubWeb": "rdata"})]["nodeSettings"] == {"pubWeb": "rdata"}
    both = builder.add_output("c", publish="html", settings={"pubWeb": "html", "pubDmeta": {}})
    assert builder.nodes[both]["nodeSettings"] == {"pubWeb": "html", "pubDmeta": {}}
    merged = builder.add_output("d", publish="html", settings={"pubDmeta": {}})
    assert builder.nodes[merged]["nodeSettings"] == {"pubDmeta": {}, "pubWeb": "html"}


def test_merging_publish_does_not_change_the_callers_settings(builder):
    given = {"pubDmeta": {}}
    builder.add_output("a", publish="html", settings=given)
    assert given == {"pubDmeta": {}}


def test_empty_or_null_publish_is_not_given(builder):
    for publish in ("", None):
        key = builder.add_output("a", publish=publish, settings={"pubWeb": "html"})
        assert builder.nodes[key]["nodeSettings"] == {"pubWeb": "html"}


def test_publish_and_pub_web_that_differ_are_refused_and_add_nothing(builder):
    with pytest.raises(PipelineGraphError, match=r"differ.*'rdata'.*'html'|differ.*'html'.*'rdata'"):
        builder.add_output("a", publish="rdata", settings={"pubWeb": "html"})
    assert builder.nodes == {}


@pytest.mark.parametrize("publish", [True, 5, ["html"]])
def test_a_publish_that_is_not_a_string_is_refused_and_adds_nothing(builder, publish):
    with pytest.raises(PipelineGraphError, match=r"setting 'pubWeb' must be a string"):
        builder.add_output("a", publish=publish)
    given = {"pubDmeta": {}}
    with pytest.raises(PipelineGraphError, match=r"setting 'pubWeb' must be a string"):
        builder.add_output("b", publish=publish, settings=given)
    assert given == {"pubDmeta": {}}
    with pytest.raises(PipelineGraphError, match=r"publish and settings pubWeb differ"):
        builder.add_output("c", publish=publish, settings={"pubWeb": "html"})
    assert builder.nodes == {}


def test_an_empty_pub_web_and_a_given_publish_differ_and_add_nothing(builder):
    with pytest.raises(PipelineGraphError, match=r"publish and settings pubWeb differ"):
        builder.add_output("a", publish="html", settings={"pubWeb": ""})
    assert builder.nodes == {}


def _saved_node(param):
    return {"nodeName": "n", "xCoordinate": 0, "yCoordinate": 100, "param": param, "nodeSettings": {}}


def test_a_builder_from_saved_nodes_takes_explicit_and_reserved_keys_together():
    b = PipelineBuilder(lambda pid: PROCESSES[pid], nodes={"g-2": _saved_node("inPro")})
    b.reserve_keys(["g-50"])
    assert b.add_input("i", key="g-7") == "g-7"
    assert b.add_output("o", key="g-50") == "g-50"
    assert b.add_process(3017) == "g-51"
    assert set(b.nodes) == {"g-2", "g-7", "g-50", "g-51"}


def test_a_refused_reserve_keys_reserves_nothing(builder):
    with pytest.raises(PipelineGraphError, match=r"not of the form g-N"):
        builder.reserve_keys(["g-50", "bad"])
    assert builder.add_input("a") == "g-1"


def test_extension_null_and_a_setting_name_that_is_not_a_string_are_refused():
    with pytest.raises(PipelineGraphError, match=r"g-1: .*extension"):
        validate_node_settings({"pubWebApp": {"app": [], "extension": None}}, "g-1")
    with pytest.raises(PipelineGraphError, match=r"g-1: .*not a node setting"):
        validate_node_settings({1: "x"}, "g-1")
    with pytest.raises(PipelineGraphError, match=r"g-1: .*not a node setting"):
        validate_node_settings({"pubWebApp": {"app": [], 1: "x"}}, "g-1")


BAD_APP_SETTINGS = {"pubWebApp": {"app": [], "launchRunParam": ""}}


def test_add_process_add_module_and_add_output_refuse_an_invalid_setting_and_add_no_node(builder, modular):
    with pytest.raises(PipelineGraphError, match=r"launchRunParam"):
        builder.add_process(3017, settings=BAD_APP_SETTINGS)
    with pytest.raises(PipelineGraphError, match=r"launchRunParam"):
        builder.add_output("o", settings=BAD_APP_SETTINGS)
    with pytest.raises(PipelineGraphError, match=r"launchRunParam"):
        modular.add_module(1777, settings=BAD_APP_SETTINGS)
    assert builder.nodes == {}
    assert modular.nodes == {}


VALID = [FULL_INPUT, FULL_OUTPUT, {}, {"pubWebApp": {"app": []}}, {"pubDmeta": {}}, {"pubWebApp": {"app": ["1"], "launchRunParam": None}},
         {"defVal": "", "dropDown": "", "inDescOpt": "", "inLabelOpt": "", "pubWeb": ""}]


@pytest.mark.parametrize("settings", VALID)
def test_valid_settings_pass(settings):
    validate_node_settings(settings, "g-1")


INVALID = [({"bogus": 1}, "bogus"), ({"defVal": 5}, "defVal"), ({"showSett": None}, "showSett"), ({"pubWeb": True}, "pubWeb"),
           ({"pubDmeta": None}, "pubDmeta"), ({"pubDmeta": "x"}, "pubDmeta"), ({"pubWebApp": "x"}, "pubWebApp"),
           ({"pubWebApp": {}}, "app"), ({"pubWebApp": {"app": "2"}}, "app"), ({"pubWebApp": {"app": [2]}}, "app"),
           ({"pubWebApp": {"app": [""]}}, "app"), ({"pubWebApp": {"app": [], "launchRunParam": ""}}, "launchRunParam"),
           ({"pubWebApp": {"app": [], "bogus": 1}}, "bogus"), ({"pubWebApp": {"app": [], "launchRunCheck": False}}, "launchRunCheck"),
           ([], "object"), ("x", "object"), (True, "object")]


@pytest.mark.parametrize("settings,named", INVALID)
def test_invalid_settings_name_the_node_and_the_setting(builder, settings, named):
    with pytest.raises(PipelineGraphError, match=rf"g-4: .*{named}"):
        validate_node_settings(settings, "g-4")
    with pytest.raises(PipelineGraphError, match=named):
        builder.add_input("a", key="g-4", settings=settings)
    assert builder.nodes == {}
