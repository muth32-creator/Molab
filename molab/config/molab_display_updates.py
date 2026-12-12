"""Molab: two small fixes for cells that run on the server (jupyter_server_nbmodel 0.2.10).

1. Progress bars with symbols such as tqdm's "█" redraw their line with "\\r". The server
   counted characters while the shared notebook counts UTF-8 bytes, so such a bar could
   cut its own output short. Lines are now rewritten at the right byte position.
2. Displays that update in place (IPython ``display(..., display_id=True)`` and
   ``handle.update``, used e.g. by Hugging Face's Trainer progress table) were not
   updated. Updates are now applied to the cell that created the display.

If the package ever changes shape, nothing is patched and Molab still starts.
"""
import inspect

try:
    import nbformat
    from jupyter_server_nbmodel import actions as _nbm

    _original = _nbm._output_hook
    if list(inspect.signature(_original).parameters) != ["outputs", "ycell", "stream_state", "msg"]:
        raise ImportError("unexpected jupyter_server_nbmodel version")
    _stream_text = _nbm._stream_text
    _apply_terminal_controls = _nbm._apply_terminal_controls
    _common_prefix_length = _nbm._common_prefix_length

    def _write_stream(outputs, ycell, stream_state, msg):
        """Same as jupyter_server_nbmodel's stream handling, with byte-correct rewrites."""
        from pycrdt import Map, Text

        output = nbformat.v4.output_from_msg(msg)
        outputs.append(output)
        if ycell is None:
            return
        cell_outputs = ycell["outputs"]
        last_output = cell_outputs[-1] if len(cell_outputs) else None
        if last_output is not None and last_output.get("name") != output["name"]:
            last_output = None
        if last_output is None:
            stream_state.reset(output["name"])
        elif stream_state.name != output["name"]:
            stream_state.reset(output["name"], _stream_text(last_output["text"]))

        stream_state.text, stream_state.cursor = _apply_terminal_controls(
            stream_state.text, output["text"], stream_state.cursor
        )
        expected = stream_state.text

        if last_output is None:
            with cell_outputs.doc.transaction():
                youtput = dict(output)
                youtput["text"] = Text(expected)
                cell_outputs.append(Map(youtput))
            return

        previous = last_output["text"]
        actual = _stream_text(previous)
        if actual == expected or actual.startswith(expected):
            return
        if isinstance(previous, Text):
            shared = _common_prefix_length(actual, expected)
            with cell_outputs.doc.transaction():
                if shared < len(actual):
                    del previous[len(actual[:shared].encode("utf-8")):]  # shared text counts bytes
                previous += expected[shared:]
        else:
            with cell_outputs.doc.transaction():
                last_output["text"] = Text(expected)

    def _output_hook(outputs, ycell, stream_state, msg):
        msg_type = msg["header"]["msg_type"]
        content = msg.get("content", {})
        display_id = (content.get("transient") or {}).get("display_id")
        displays = stream_state.__dict__.setdefault("_molab_displays", {})

        if msg_type == "stream":
            _write_stream(outputs, ycell, stream_state, msg)
            return

        if msg_type == "update_display_data":
            new = nbformat.v4.new_output(
                "display_data", data=content.get("data", {}), metadata=content.get("metadata", {})
            )
            for out_index, y_index in displays.get(display_id, []):
                if out_index < len(outputs):
                    outputs[out_index] = new
                if ycell is not None and 0 <= y_index < len(ycell["outputs"]):
                    ycell["outputs"][y_index] = new
            return

        _original(outputs, ycell, stream_state, msg)

        if msg_type == "clear_output":
            displays.clear()
        elif msg_type in ("display_data", "execute_result") and display_id:
            y_index = len(ycell["outputs"]) - 1 if ycell is not None else -1
            displays.setdefault(display_id, []).append((len(outputs) - 1, y_index))

    _nbm._output_hook = _output_hook
except Exception:  # never block Molab from starting
    pass
