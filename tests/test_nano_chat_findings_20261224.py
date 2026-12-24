"""Found while mistral-5-nano built a figure (2026-12-24): "put its colours back as they were"
was refused as an unnamed colour table, a request of three numbered parts was stopped before
the third, and the legend it wrote was replaced by the journal verdict. No model is called."""
import pytest

from qtpy_ai_sidecar.engine import CHECK_STOP, PARTS_CHECK_STOP, check_stop
from qtpy_ai_sidecar.errors import NeedsClarification
from test_human_requests_20261112 import set_lut

ASKED = ('I looked at the figure: c is a grey image, it should not have been changed: put its colours '
         'back as they were.')


@pytest.mark.parametrize('text', [ASKED, 'revert the colours of A', 'put them back'])
def test_putting_the_colours_back_is_none(text):
    set_lut(text, ['NONE', 'NONE'])


def test_a_colour_nobody_named_is_still_asked_about():
    with pytest.raises(NeedsClarification):
        set_lut(ASKED, ['CYAN', None])
    with pytest.raises(NeedsClarification):
        set_lut('make it brighter', ['NONE', 'NONE'])


@pytest.mark.parametrize('text,limit', [
    ('Do these in one go:\n1) add scale bars;\n2) in g, zoom on a nucleus;\n3) magenta instead of red.', PARTS_CHECK_STOP),
    ('a) swap b and c; b) make the letters bold', PARTS_CHECK_STOP),
    ('make the panels red', CHECK_STOP),
    ('set the bar to 1.5 um in a. Then stop.', CHECK_STOP),
    ('make panel a) bigger', CHECK_STOP),
    (None, CHECK_STOP)])
def test_a_request_of_several_parts_may_look_things_up_between_them(text, limit):
    assert check_stop(text) == limit


def _verify(request, reply, status='blocked'):
    from qtpy_ai_sidecar.adapters.pyfigures import PyFiguresAdapter as Adapter
    adapter = Adapter.__new__(Adapter)
    adapter.request = lambda op, args: {'status': status, 'blockers': ['[FAIL] panel a: 180 DPI'], 'checks': {}}
    for name in ('_verify_letter_style_reply', '_verify_letter_consistency'):
        setattr(adapter, name, lambda *a: None)
    return adapter.finalize_response(request, reply, {})


def test_the_journal_verdict_does_not_replace_the_legend():
    legend = 'Figure 1. a, Alumina grains. b, HeLa cells.'
    out = _verify('check this figure is ready for Nature, then write the figure legend', legend)['content']
    assert out.startswith(legend) and 'not ready under the technical checks' in out and '180 DPI' in out


def test_a_plain_readiness_question_is_answered_by_the_check_alone():
    out = _verify('is it ready to submit?', 'Yes, it is ready!')['content']
    assert 'Yes' not in out and 'not ready under the technical checks' in out
