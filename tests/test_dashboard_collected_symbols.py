from datetime import date

from streamlit.testing.v1 import AppTest

from tests.g06a_action_fixture import render_action_fixture


def start_app(stored_data=()):
    app = AppTest.from_function(
        render_action_fixture,
        kwargs={"stored_data": stored_data},
        default_timeout=15,
    ).run()
    assert not app.exception
    return app


def visible_text(app):
    return "\n".join(item.value for group in (app.markdown, app.caption, app.info) for item in group)


def test_collected_symbols_combine_stored_raw_datasets_and_keep_codes_and_names():
    app = start_app([
        {"symbol": "005930", "name": "daily_prices", "symbol_name": "예전 이름"},
        {"symbol": "005930", "name": "daily_prices_summary"},
        {"symbol": "005930", "name": "stock_info"},
        {"symbol": "000660", "name": "investor_daily"},
        {"symbol": "000660", "name": "investor_daily_summary"},
        {"symbol": "099999", "name": "daily_prices", "symbol_name": "저장된 종목"},
    ])

    assert "기존 수집 종목 · 3개" in visible_text(app)
    assert app.dataframe[0].value.to_dict("records") == [
        {"종목코드": "000660", "종목명": "SK하이닉스", "저장 데이터": "수급"},
        {"종목코드": "005930", "종목명": "삼성전자", "저장 데이터": "가격 · 종목정보"},
        {"종목코드": "099999", "종목명": "저장된 종목", "저장 데이터": "가격"},
    ]
    assert app.session_state["g06a_calls"] == []


def test_empty_previews_missing_symbols_and_processed_data_do_not_count_as_collected():
    app = start_app([
        {"symbol": "005930", "name": "daily_prices", "row_count": 0},
        {"symbol": "000660", "name": "stock_info", "row_count": 0},
        {"symbol": " ", "name": "investor_daily"},
        {"symbol": "035420", "name": "golden_cross_signals"},
    ])

    assert "기존 수집 종목 · 0개" in visible_text(app)
    assert "아직 수집된 종목이 없습니다." in visible_text(app)
    assert len(app.dataframe) == 0
    assert app.session_state["g06a_calls"] == []


def test_master_and_selected_symbols_alone_do_not_count_as_collected():
    app = start_app()

    assert app.multiselect[0].value == ["005930"]
    assert "기존 수집 종목 · 0개" in visible_text(app)
    assert "아직 수집된 종목이 없습니다." in visible_text(app)
    assert len(app.dataframe) == 0


def test_stored_name_can_be_found_in_another_preview_or_reported_as_unknown():
    app = start_app([
        {"symbol": "099999", "name": "daily_prices"},
        {"symbol": "099999", "name": "stock_info", "symbol_name": "저장된 종목"},
        {"symbol": "099998", "name": "daily_prices_summary"},
    ])

    assert app.dataframe[0].value.to_dict("records") == [
        {"종목코드": "099998", "종목명": "종목명 미확인", "저장 데이터": "가격"},
        {"종목코드": "099999", "종목명": "저장된 종목", "저장 데이터": "가격 · 종목정보"},
    ]


def test_selection_and_period_changes_preserve_all_collected_symbols_without_execution():
    app = start_app([
        {"symbol": "005930", "name": "daily_prices"},
        {"symbol": "000660", "name": "investor_daily_summary"},
    ])
    initial_rows = app.dataframe[0].value.to_dict("records")

    app.multiselect[0].set_value(["035420"]).run()
    app.date_input[0].set_value((date(2026, 9, 1), date(2026, 10, 1))).run()

    assert not app.exception
    assert "기존 수집 종목 · 2개" in visible_text(app)
    assert app.dataframe[0].value.to_dict("records") == initial_rows
    assert app.session_state["g06a_calls"] == []
