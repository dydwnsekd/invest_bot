from types import SimpleNamespace
import sys

import pytest

from invest_bot.dashboard import streamlit_dashboard as dashboard
from invest_bot.config.settings import PROJECT_ROOT


@pytest.mark.parametrize("saved,expected", [(None, "시장 리포트"), ("전략 연구", "전략 연구"), ("invalid", "시장 리포트")])
def test_report_view_routes_without_market_reads_for_research_or_research_reads_for_market(monkeypatch, saved, expected):
    state = {"report_query": "기존 검색", "backtest_selected_strategies": ["golden-cross"]}
    if saved is not None: state["report_view_kind"] = saved
    calls = []
    def radio(label, options, *, key, **kwargs):
        assert tuple(options) == ("시장 리포트", "전략 연구")
        return state[key]
    monkeypatch.setattr(dashboard, "st", SimpleNamespace(session_state=state, radio=radio))
    monkeypatch.setattr(dashboard, "_render_reports_tab", lambda *args, **kwargs: calls.append(("market", args, kwargs)))
    monkeypatch.setitem(sys.modules, "invest_bot.dashboard.streamlit_research", SimpleNamespace(
        render_research_tab=lambda root: calls.append(("research", root))))
    snapshot, service = object(), object()
    readers = dict(read_preview_frame=object(), load_indicator_frame_for_symbol=object(), load_professional_frame_for_symbol=object())
    dashboard._render_report_views(snapshot, service, **readers)
    assert state["report_view_kind"] == expected
    if expected == "전략 연구":
        assert calls == [("research", PROJECT_ROOT/"data/strategy-comparisons")]
    else:
        assert calls == [("market", (snapshot, service), readers)]
    assert state["report_query"] == "기존 검색" and state["backtest_selected_strategies"] == ["golden-cross"]


def test_research_mode_survives_widget_cleanup_and_uses_explicit_test_root(monkeypatch, tmp_path):
    state = {"report_view_kind": "전략 연구"}
    roots = []
    monkeypatch.setattr(dashboard, "st", SimpleNamespace(session_state=state, radio=lambda label, options, *, key, **kwargs: state[key]))
    monkeypatch.setitem(sys.modules, "invest_bot.dashboard.streamlit_research", SimpleNamespace(render_research_tab=roots.append))
    kwargs = dict(read_preview_frame=None, load_indicator_frame_for_symbol=None, load_professional_frame_for_symbol=None, research_root=tmp_path)
    dashboard._render_report_views(None, None, **kwargs)
    state.pop("report_view_kind_widget")
    dashboard._render_report_views(None, None, **kwargs)
    assert roots == [tmp_path, tmp_path] and state["report_view_kind"] == "전략 연구"


def test_research_execution_label_prioritizes_kind_and_preserves_seoul_calendar_date():
    from invest_bot.dashboard.streamlit_research import _summary_label

    run = SimpleNamespace(kind="q03", metadata={
        "generated_at": "2026-12-15T23:30:00+00:00", "raw_end": "2026-10-23", "symbols": ["005930"],
    })
    label = _summary_label(run)
    assert label.startswith("Q03 반복 확인")
    assert "2026-12-16 08:30 KST" in label
    assert "가격 2026-10-23" in label
