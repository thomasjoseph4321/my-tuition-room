from tuition.state_machine import can_transition, require_transition
import pytest


def test_allowed_and_illegal():
    assert can_transition("READY", "INTRO")
    assert can_transition("WAIT_ANSWER", "DOUBT")
    assert not can_transition("READY", "QUIZ")
    with pytest.raises(ValueError):
        require_transition("COMPLETE", "ASK")
