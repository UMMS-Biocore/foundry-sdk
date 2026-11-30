# Changelog

## 1.5.0

### Added
- **Node keys and settings on the pipeline builder**
  - `add_process`, `add_module`, `add_input` and `add_output` take two new
    trailing arguments, `key` and `settings`. `key` is a node key of the form
    `g-N` (N a whole number without leading zeros, at most nine digits), so a
    node you rebuild can keep the number it was saved with. A key that is
    already used by another node, or not of that form, is refused.
  - `settings` is the node's settings object, stored as given. It is checked
    against what the pipeline save accepts, so an unknown setting name or a
    value of the wrong type raises `PipelineGraphError` at the call that adds
    the node.
  - `validate_node_settings(settings, node)` is the same check, for callers
    that hold settings outside a builder. Import it from `viafoundry.pipelines`.
    `node` is only a label for the error messages.
  - `PipelineBuilder.reserve_keys(keys)` keeps automatic numbers clear of
    `g-N` keys you will add later. A node added without a key takes one more
    than the highest number among the builder's nodes and the reserved keys.
  - `add_output(publish=...)` is shorthand for `settings["pubWeb"]`. Giving
    both with different values is refused. Any falsy `publish` (`None`, `""`,
    `0`, `False` or an empty list or dict) means it was not given. Any other
    value that is not a string is refused.
  - `NODE_KEY` is the pattern node keys follow. Check a whole key with
    `NODE_KEY.fullmatch(key)`, because `match` accepts a trailing newline.

## 1.4.1

### Fixed
- A 404 now carries the server's own message, for example
  `Error 305: Not Found: Collection with ID ... not found`, so a missing record
  no longer reads like a wrong route. A 404 without a message in its body keeps
  the generic text. The error code (305) and type (`RuntimeError`) are unchanged.

## 1.4.0

### Added
- **Pipelines as modules**
  - `PipelineBuilder.add_module(pipeline_id, x=None, y=None, name=None)` adds
    another pipeline as a module node (param `p<pipeline id>`), named after
    that pipeline unless `name` is given.
  - `PipelineBuilder.module_ports(pipeline_id)` returns a pipeline's ports as a
    module, `{"inputs": [...], "outputs": [...]}`, each with its `slot`,
    `name`, `process_id`, `parameter_id`, `file_type` and `qualifier`. Ports
    are numbered as the server numbers them.
  - `connect` accepts a module at either end. `output` and `input` pick a
    module port by 0-based slot or name, with the same file type check as a
    process, and the edge ends are written `pi-` and `po-` as the editor
    writes them.
  - The builder takes `get_pipeline` to read module pipelines, and
    `pipeline_id` and `revision_ids` for the pipeline being built.
    `Pipelines.builder()` sets them. A module that holds the pipeline being
    built, holds itself, or nests more than five deep is refused.

### Changed
- `parse_edge` returns module edge ends (`pi`, `po`) in dataflow order,
  whichever end is written first.
