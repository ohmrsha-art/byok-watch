import pytest

from examples import openai_client, quickstart, rotation, streaming


@pytest.mark.parametrize(
    ("module", "expected"),
    [
        (quickstart, "reasoning_effort_changed"),
        (rotation, "outgoing_key_differs"),
        (streaming, "completed without a new alert"),
        (openai_client, "One mismatch and one clean call"),
    ],
)
def test_examples(module, expected, capsys):
    module.main()
    assert expected in capsys.readouterr().out
