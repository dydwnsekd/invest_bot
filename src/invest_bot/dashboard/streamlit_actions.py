from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import contextmanager, nullcontext
from datetime import date

import streamlit as st

from invest_bot.config.settings import AppSettings
from invest_bot.dashboard.service import DatasetPreview
from invest_bot.dashboard.streamlit_collection_period import (
    collection_days_from_period,
    collection_period_bounds,
    default_collection_period,
    normalize_collection_period,
)
from invest_bot.dashboard.streamlit_formatters import default_selected_symbols, format_symbol_display, format_symbol_option
from invest_bot.jobs.analyze_daily_prices import generate_indicators_for_symbol
from invest_bot.jobs.collect_market_data import (
    DEFAULT_COLLECTION_LOOKBACK_DAYS,
    MIN_REQUIRED_TRADING_DAYS,
    collect_market_data_for_symbols,
)
from invest_bot.jobs.run_golden_cross_signals import generate_golden_cross_signals_for_symbol
from invest_bot.jobs.run_market_report import generate_market_report_for_symbol
from invest_bot.market.symbol_lookup import ResolvedSymbol, SymbolLookup


def render_actions_tab(
    symbol_lookup: SymbolLookup,
    schedule_status,
    *,
    settings: AppSettings,
    render_schedule_status_panel: Callable[[object], None],
    raw_previews: Sequence[DatasetPreview] = (),
) -> None:
    st.markdown('<h3 class="section-title">데이터 갱신</h3>', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-copy">종목과 조회 기간을 선택해 데이터 수집부터 리포트 생성까지 필요한 단계만 실행합니다.</div>',
        unsafe_allow_html=True,
    )

    if schedule_status is not None:
        render_schedule_status_panel(schedule_status)
        st.markdown("<div style='height:0.8rem'></div>", unsafe_allow_html=True)

    symbol_entries = symbol_lookup.list_entries()
    selection_map = {entry.symbol: entry for entry in symbol_entries}
    _render_collected_symbols(raw_previews, {entry.symbol: entry.symbol_name for entry in symbol_entries})
    available_symbols = list(selection_map.keys())
    _sanitize_action_symbol_selection_state(available_symbols)
    persisted_symbols = st.session_state.get("streamlit_selected_symbols", ["005930"])
    if not isinstance(persisted_symbols, (list, tuple)):
        persisted_symbols = []
    default_multi_symbols = default_selected_symbols(
        available_symbols,
        [symbol for symbol in persisted_symbols if isinstance(symbol, str)],
    )

    with st.container(border=True):
        st.markdown("#### 배치 실행")
        st.caption("종목을 여러 개 선택한 뒤 필요한 단계만 따로 돌리거나 전체 파이프라인을 한 번에 실행할 수 있습니다.")

        if available_symbols:
            selected_symbols = st.multiselect(
                "종목 선택",
                options=available_symbols,
                default=default_multi_symbols,
                format_func=lambda symbol: format_symbol_option(selection_map[symbol]),
                help="종목명 또는 종목코드를 입력하면 자동완성된 전체 목록에서 선택할 수 있습니다.",
                placeholder="예: 삼성전자, SK하이닉스",
                key="multi_symbol_picker",
            )
        else:
            selected_symbols = []
            st.warning("선택 가능한 종목 목록이 아직 없습니다. 먼저 종목 마스터 또는 stock_info 데이터를 준비해 주세요.")
        st.session_state.streamlit_selected_symbols = selected_symbols
        selected_items = [
            ResolvedSymbol(raw_input=symbol, symbol=symbol, symbol_name=selection_map[symbol].symbol_name)
            for symbol in selected_symbols
        ]
        if selected_items:
            st.caption(
                f"실행 대상: {summarize_selected_items(selected_items)} · 총 {len(selected_items)}개"
            )
        else:
            st.caption("실행 대상: 선택 없음 · 배치 작업을 실행하려면 종목을 하나 이상 선택해 주세요.")

        min_period_date, max_period_date = collection_period_bounds()
        selected_period = st.date_input(
            "수집 조회 기간",
            value=default_collection_period(),
            min_value=min_period_date,
            max_value=max_period_date,
            key="action_collection_period",
        )
        collection_period = normalize_collection_period(selected_period)
        days = collection_days_from_period(collection_period)
        st.caption(
            f"조회 기간 {collection_period[0].isoformat()} ~ {collection_period[1].isoformat()} · "
            f"수집 일수 {days}일 · 최소 {MIN_REQUIRED_TRADING_DAYS}거래일"
        )

        if settings.discord_webhook_url.strip():
            st.info(
                "Discord 전송 설정: 설정됨 · 전체 파이프라인과 리포트 생성은 리포트 저장 후 전송을 시도합니다. "
                "성공 여부는 실행 결과에서 확인하세요."
            )
        else:
            st.info(
                "Discord 전송 설정: 미설정 · 전체 파이프라인과 리포트 생성에서 생성한 리포트는 저장하고 "
                "Discord 전송은 건너뜁니다."
            )

        action_row_top = st.columns(2, gap="small")
        action_row_top[0].caption("선택 종목의 가격·수급 데이터를 수집·저장합니다. Discord 전송 없음.")
        action_row_top[1].caption(
            "수집, 지표 계산, 신호 생성, 리포트 저장 후 Discord 전송 요청. "
            "수집 성공 종목만 후속 단계를 실행합니다."
        )
        if action_row_top[0].button("데이터 수집", width="stretch", type="primary"):
            with render_action_progress("데이터 수집", selected_items):
                run_collect_action(selected_items, int(days))
        if action_row_top[1].button("전체 파이프라인", width="stretch"):
            with render_action_progress("전체 파이프라인", selected_items):
                run_full_pipeline_action(selected_items, int(days), settings=settings)

        action_row_bottom = st.columns(3, gap="small")
        action_row_bottom[0].caption("저장된 가격으로 지표만 계산·저장합니다. Discord 전송 없음.")
        action_row_bottom[1].caption("저장된 지표로 골든크로스 신호만 생성·저장합니다. Discord 전송 없음.")
        action_row_bottom[2].caption("저장된 지표·신호·수급으로 리포트만 생성·저장한 뒤 Discord 전송을 요청합니다.")
        if action_row_bottom[0].button("지표 계산", width="stretch"):
            with render_action_progress("지표 계산", selected_items):
                run_batch_symbol_action(selected_items, generate_indicators_for_symbol, "지표 계산")
        if action_row_bottom[1].button("신호 생성", width="stretch"):
            with render_action_progress("신호 생성", selected_items):
                run_batch_symbol_action(selected_items, generate_golden_cross_signals_for_symbol, "골든크로스 신호 생성")
        if action_row_bottom[2].button("리포트 생성", width="stretch"):
            with render_action_progress("리포트 생성", selected_items):
                run_market_report_batch_action(selected_items, settings=settings)


def _render_collected_symbols(raw_previews: Sequence[DatasetPreview], symbol_names: dict[str, str]) -> None:
    dataset_labels = {
        "daily_prices": "가격",
        "daily_prices_summary": "가격",
        "investor_daily": "수급",
        "investor_daily_summary": "수급",
        "stock_info": "종목정보",
    }
    collected: dict[str, set[str]] = {}
    stored_names: dict[str, str] = {}
    for preview in raw_previews:
        label = dataset_labels.get(preview.name)
        symbol = preview.symbol.strip()
        if label is None or preview.row_count <= 0 or not symbol:
            continue
        collected.setdefault(symbol, set()).add(label)
        if preview.symbol_name.strip():
            stored_names.setdefault(symbol, preview.symbol_name.strip())

    with st.container(border=True):
        st.markdown(f"#### 기존 수집 종목 · {len(collected)}개")
        st.caption("저장된 가격·수급·종목정보 중 하나 이상에 데이터가 있는 종목입니다.")
        if not collected:
            st.info("아직 수집된 종목이 없습니다.")
            return
        rows = [
            {
                "종목코드": symbol,
                "종목명": symbol_names.get(symbol) or stored_names.get(symbol) or "종목명 미확인",
                "저장 데이터": " · ".join(label for label in ("가격", "수급", "종목정보") if label in collected[symbol]),
            }
            for symbol in sorted(collected)
        ]
        st.dataframe(rows, width="stretch", hide_index=True)


@contextmanager
def render_action_progress(action_name: str, selected_items: list[ResolvedSymbol]):
    selected_count = len(selected_items)
    status = getattr(st, "status", None)
    if not callable(status):
        with nullcontext():
            yield
        return
    with status(
        f"{action_name} 진행 중입니다. 선택 종목 {selected_count}개를 처리하고 있습니다.",
        expanded=True,
    ):
        write = getattr(st, "write", None)
        if callable(write):
            write("완료될 때까지 화면을 닫지 말고 기다려 주세요. 작업이 끝나면 결과 메시지가 표시됩니다.")
        yield


def _sanitize_action_symbol_selection_state(available_symbols: list[str]) -> None:
    """Drop symbols that disappeared since a session preference was saved."""

    session_state = st.session_state
    persisted = session_state.get("streamlit_selected_symbols", ["005930"])
    persisted_symbols = _available_symbol_selection(persisted, available_symbols)
    fallback = persisted_symbols or default_selected_symbols(available_symbols, ["005930"])

    if "multi_symbol_picker" in session_state:
        current = session_state.get("multi_symbol_picker")
        normalized = _available_symbol_selection(current, available_symbols)
        current_values = list(current) if isinstance(current, (list, tuple)) else []
        if normalized != current_values:
            resolved = normalized or fallback
            session_state["multi_symbol_picker"] = resolved
            session_state["streamlit_selected_symbols"] = resolved
        return

    if "streamlit_selected_symbols" in session_state:
        current_values = list(persisted) if isinstance(persisted, (list, tuple)) else []
        if persisted_symbols != current_values:
            session_state["streamlit_selected_symbols"] = fallback


def _available_symbol_selection(value: object, available_symbols: list[str]) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    selected: list[str] = []
    for symbol in value:
        if isinstance(symbol, str) and symbol in available_symbols and symbol not in selected:
            selected.append(symbol)
    return selected


def run_collect_action(selected_items: list[ResolvedSymbol], days: int) -> None:
    try:
        resolved_items = require_selected_items(selected_items)
        result = collect_market_data_for_symbols(symbols=[item.symbol for item in resolved_items], days=days)
        label_summary = summarize_selected_items(resolved_items)
        success_count = int(result.get("success_count", 0))
        failed_count = int(result.get("failed_count", 0))
        coverage_summary = collection_coverage_summary(result)
        if success_count == 0 and failed_count > 0:
            rows = result.get("results", [])
            partially_saved = isinstance(rows, list) and any(
                isinstance(row, dict) and bool(row.get("saved_files")) for row in rows
            )
            storage_message = "일부 자료가 저장되었으므로 저장 상태를 확인해 주세요." if partially_saved else "최신 데이터가 저장되지 않았습니다."
            message = f"데이터 수집 실패: {label_summary} · 성공 0개, 실패 {failed_count}개. {storage_message}"
            if coverage_summary:
                message += " · " + coverage_summary
            set_action_message(message, "error")
            st.rerun()
            return
        unready_count = len(set(successful_symbols_from_collection_result(result)) - set(analysis_ready_symbols_from_collection_result(result)))
        message = f"데이터 수집 완료: {label_summary} · {success_count}개 성공, {failed_count}개 실패"
        if unready_count:
            message += f" · 분석 자료 부족/미준비 {unready_count}개"
        if coverage_summary:
            message += " · " + coverage_summary
        set_action_message(message, "success" if failed_count == 0 and unready_count == 0 else "warning")
    except Exception as error:  # noqa: BLE001
        set_action_message(f"데이터 수집 중 오류가 발생했습니다: {error}", "error")
    st.rerun()


def run_batch_symbol_action(selected_items: list[ResolvedSymbol], callback, action_name: str) -> None:
    try:
        resolved_items = require_selected_items(selected_items)
        for item in resolved_items:
            callback(item.symbol)
        set_action_message(
            f"{action_name} 완료: {summarize_selected_items(resolved_items)} · {len(resolved_items)}개 종목 처리",
            "success",
        )
    except Exception as error:  # noqa: BLE001
        set_action_message(f"{action_name} 중 오류가 발생했습니다: {error}", "error")
    st.rerun()


def run_market_report_batch_action(selected_items: list[ResolvedSymbol], *, settings: AppSettings) -> None:
    try:
        resolved_items = require_selected_items(selected_items)
        report_results = [
            generate_market_report_for_symbol(item.symbol, delivery_target="discord", settings=settings)
            for item in resolved_items
        ]
        message, message_type = summarize_report_delivery_results(report_results, selected_items=resolved_items, action_name="시장 리포트 생성")
        set_action_message(message, message_type)
    except Exception as error:  # noqa: BLE001
        set_action_message(f"시장 리포트 생성 중 오류가 발생했습니다: {error}", "error")
    st.rerun()


def run_full_pipeline_action(selected_items: list[ResolvedSymbol], days: int, *, settings: AppSettings) -> None:
    try:
        resolved_items = require_selected_items(selected_items)
        collect_result = collect_market_data_for_symbols(symbols=[item.symbol for item in resolved_items], days=days)
        report_results: list[dict[str, object]] = []
        successful_symbols = analysis_ready_symbols_from_collection_result(collect_result)
        collected_symbols = successful_symbols_from_collection_result(collect_result)
        unready_count = len(set(collected_symbols) - set(successful_symbols))
        failed_count = int(collect_result.get("failed_count", 0))
        coverage_summary = collection_coverage_summary(collect_result)
        coverage_suffix = " · " + coverage_summary if coverage_summary else ""
        if not successful_symbols:
            if collected_symbols:
                set_action_message(
                    f"전체 파이프라인 중단: 수집 {len(collected_symbols)}개 완료 · 분석 자료 부족/미준비 {unready_count}개. "
                    f"기본 분석에는 최소 {MIN_REQUIRED_TRADING_DAYS}개 일봉이 필요하며 리포트를 생성하지 않았습니다.{coverage_suffix}",
                    "warning",
                )
                st.rerun()
                return
            set_action_message(
                (
                    f"전체 파이프라인 실패: {summarize_selected_items(resolved_items)} · "
                    f"데이터 수집 성공 0개, 실패 {failed_count}개. 리포트를 갱신하지 않았습니다.{coverage_suffix}"
                ),
                "error",
            )
            st.rerun()
            return
        for symbol in successful_symbols:
            generate_indicators_for_symbol(symbol)
            generate_golden_cross_signals_for_symbol(symbol)
            report_results.append(generate_market_report_for_symbol(symbol, delivery_target="discord", settings=settings))
        delivery_problem_count = count_delivery_problems(report_results)
        if delivery_problem_count > 0:
            message, message_type = summarize_report_delivery_results(
                report_results,
                selected_items=resolved_items,
                action_name="전체 파이프라인",
            )
            if unready_count:
                message += f" · 분석 자료 부족/미준비 {unready_count}개"
            set_action_message(message + coverage_suffix, message_type)
        else:
            failed_suffix = "" if failed_count == 0 else f" · 수집 실패 {failed_count}개"
            if unready_count:
                failed_suffix += f" · 분석 자료 부족/미준비 {unready_count}개"
            set_action_message(
                f"전체 파이프라인 완료: {summarize_selected_items(resolved_items)} · {len(report_results)}개 리포트 생성{failed_suffix}{coverage_suffix}",
                "success" if failed_count == 0 and unready_count == 0 else "warning",
            )
    except Exception as error:  # noqa: BLE001
        set_action_message(f"전체 파이프라인 실행 중 오류가 발생했습니다: {error}", "error")
    st.rerun()


def summarize_selected_items(selected_items: list[ResolvedSymbol]) -> str:
    label_summary = ", ".join(format_symbol_display(item.symbol, item.symbol_name) for item in selected_items[:3])
    suffix = "" if len(selected_items) <= 3 else f" 외 {len(selected_items) - 3}개"
    return f"{label_summary}{suffix}"


def require_selected_items(selected_items: list[ResolvedSymbol]) -> list[ResolvedSymbol]:
    if not selected_items:
        raise ValueError("자동완성 목록에서 종목을 하나 이상 선택해 주세요.")
    return selected_items


def successful_symbols_from_collection_result(result: dict[str, object]) -> list[str]:
    successful_symbols = result.get("successful_symbols")
    if isinstance(successful_symbols, list):
        return [str(symbol) for symbol in successful_symbols]
    return []


def analysis_ready_symbols_from_collection_result(result: dict[str, object]) -> list[str]:
    successful = successful_symbols_from_collection_result(result)
    if "analysis_ready_symbols" not in result:
        return successful
    ready = result["analysis_ready_symbols"]
    if not isinstance(ready, list) or any(not isinstance(symbol, str) for symbol in ready):
        return []
    allowed = {symbol.strip() for symbol in ready}
    return list(dict.fromkeys(symbol for symbol in successful if symbol in allowed))


def collection_coverage_summary(result: dict[str, object]) -> str:
    rows = result.get("results")
    if not isinstance(rows, list):
        return ""
    summaries = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        coverage = row.get("price_coverage")
        if not isinstance(coverage, dict) or coverage.get("status") == "legacy" or not coverage:
            continue
        def shown_date(key):
            value = coverage.get(key)
            if isinstance(value, str):
                try:
                    return date.fromisoformat(value).isoformat()
                except ValueError:
                    pass
            return "없음"
        def shown_count(key):
            value = coverage.get(key)
            return str(value) if type(value) is int and value >= 0 else "미확인"
        status_code = coverage.get("status")
        status = {"complete": "구간 요청 완료", "incomplete": "구간 미충족", "unknown": "범위 확인 필요"}.get(status_code if isinstance(status_code, str) else "", "범위 확인 필요")
        range_reason = coverage.get("range_reason")
        why = {
            "verified_listing_date": "상장일 확인",
            "observed_boundaries": "관측 경계 확인",
            "calendar_observations_match": "거래일 검증 완료",
            "calendar_no_sessions": "거래일 없음 확인",
        }.get(range_reason if isinstance(range_reason, str) else "", "경계/단축 사유 미확인")
        summary = (
            f"[{row.get('symbol', '')}] 요청 {shown_date('requested_start')}~{shown_date('requested_end')} · "
            f"관측 {shown_date('observed_start')}~{shown_date('observed_end')} · "
            f"{shown_count('rows')}행/{shown_count('requests')}회 조회 · {status} · {why}"
        )
        if coverage.get("trading_days_verified") is not True:
            summary += " · 전체 거래일 검증 미실시"
        if row.get("analysis_ready") is False:
            summary += " · 분석 미준비"
        summaries.append(summary)
    if not summaries:
        return ""
    suffix = f" · 외 {len(summaries) - 3}개 종목의 범위는 수집 결과에 기록" if len(summaries) > 3 else ""
    return " | ".join(summaries[:3]) + suffix


def set_action_message(message: str, message_type: str) -> None:
    st.session_state.action_message = message
    st.session_state.action_message_type = message_type


def summarize_report_delivery_results(
    report_results: list[dict[str, object]],
    *,
    selected_items: list[ResolvedSymbol],
    action_name: str,
) -> tuple[str, str]:
    delivery_problems = describe_delivery_problems(report_results, selected_items=selected_items)
    if delivery_problems:
        return (
            f"{action_name} 완료({len(report_results)}건). Discord 전송 경고: {', '.join(delivery_problems)}",
            "warning",
        )
    return (
        f"{action_name} 완료: {summarize_selected_items(selected_items)} · {len(report_results)}개 종목 처리",
        "success",
    )


def count_delivery_problems(report_results: list[dict[str, object]]) -> int:
    count = 0
    for result in report_results:
        delivery = result.get("delivery")
        if isinstance(delivery, dict) and str(delivery.get("status", "")).strip() not in {"", "sent"}:
            count += 1
    return count


def describe_delivery_problems(
    report_results: list[dict[str, object]],
    *,
    selected_items: list[ResolvedSymbol],
) -> list[str]:
    symbol_names = {item.symbol: item.symbol_name for item in selected_items}
    problems: list[str] = []
    for result in report_results:
        delivery = result.get("delivery")
        if not isinstance(delivery, dict):
            continue
        status = str(delivery.get("status", "")).strip()
        if status in {"", "sent"}:
            continue
        symbol = str(result.get("symbol", "")).strip()
        symbol_name = symbol_names.get(symbol, "")
        label = format_symbol_display(symbol, symbol_name)
        detail = normalize_delivery_detail(status, str(delivery.get("error_detail", "")).strip())
        problems.append(f"{label} {status}({detail})")
    return problems


def normalize_delivery_detail(status: str, detail: str) -> str:
    if status == "skipped" and detail == "Discord webhook URL is not configured.":
        return "웹훅 미설정"
    return detail or "-"
