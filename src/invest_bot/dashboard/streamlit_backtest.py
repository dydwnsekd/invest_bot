from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from invest_bot.backtest import (
    DEFAULT_BACKTEST_ADAPTER_REGISTRY,
    DEFAULT_BACKTEST_RUNNER,
    DEFAULT_MARK_TO_MARKET_INITIAL_EQUITY,
    COMBINATION_MODE_AND,
    COMBINATION_MODE_LABELS,
    COMBINATION_MODE_OR,
    COMBINATION_MODE_WEIGHTED,
    BacktestCombinationSettings,
    PORTFOLIO_DATE_POLICY,
    PORTFOLIO_REBALANCING_METHOD,
    PORTFOLIO_WEIGHTING_METHOD,
    build_daily_mark_to_market_equity_curve,
    build_equal_weight_portfolios,
    check_backtest_readiness,
    default_backtest_parameters,
    format_backtest_parameters,
    is_default_backtest_parameters,
    list_backtest_parameter_definitions,
    list_backtest_strategy_specs,
    resolve_backtest_parameters,
    combine_strategy_signal_rows,
    resolve_backtest_combination_settings,
)
from invest_bot.backtest.adapters import GOLDEN_CROSS_SIGNALS
from invest_bot.backtest.artifacts import BacktestArtifactSaveError, save_backtest_batch
from invest_bot.backtest.persistence import (
    BacktestInputSources, BacktestPersistenceContext, build_combination_metadata,
    build_context, enrich_summary, enrich_trades, read_combination_metadata,
)
from invest_bot.backtest.strategy_registry import DAILY_PRICES_INDICATORS, INVESTOR_DAILY
from invest_bot.dashboard.service import DashboardDataService
from invest_bot.dashboard.backtest_guide import PRESETS, get_preset, resolve_preset_settings, strategy_guide
from invest_bot.dashboard.backtest_input_ranges import (
    format_input_range,
    format_preparation_selection,
    preparation_selection,
    signal_input_range,
    unavailable_input_range,
)
from invest_bot.dashboard.streamlit_backtest_history import (
    BACKTEST_HISTORY_NONE_OPTION,
    BACKTEST_HISTORY_SELECTION_KEY,
    BACKTEST_HISTORY_STRATEGY_FILTER_KEY,
    BACKTEST_HISTORY_SYMBOL_FILTER_KEY,
    filter_backtest_history_entries as _filter_backtest_history_entries,
    history_text as _history_text,
    load_backtest_history_entries as _load_backtest_history_entries,
    render_backtest_history_panel,
    sanitize_multiselect_state as _sanitize_session_multiselect_state,
)
from invest_bot.dashboard.streamlit_collection_period import (
    collection_days_from_period,
    collection_period_bounds,
    default_collection_period,
    normalize_collection_period,
)
from invest_bot.dashboard.streamlit_actions import (
    require_selected_items,
    successful_symbols_from_collection_result,
    analysis_ready_symbols_from_collection_result,
    collection_coverage_summary,
    summarize_selected_items,
)
from invest_bot.dashboard.streamlit_formatters import format_frame_for_display, format_number, format_symbol_option
from invest_bot.jobs.analyze_daily_prices import generate_indicators_for_symbol
from invest_bot.jobs.collect_market_data import (
    DEFAULT_COLLECTION_LOOKBACK_DAYS,
    MIN_REQUIRED_TRADING_DAYS,
    collect_market_data_for_symbols,
)
from invest_bot.jobs.run_golden_cross_signals import generate_golden_cross_signals_for_symbol
from invest_bot.market.symbol_lookup import ResolvedSymbol, SymbolEntry, SymbolLookup
from invest_bot.market.storage import CsvStorage


BACKTEST_SELECTED_SYMBOLS_KEY = "backtest_selected_symbols"
BACKTEST_SELECTED_STRATEGIES_KEY = "backtest_selected_strategies"
BACKTEST_RESULTS_KEY = "backtest_results"
BACKTEST_SAVE_RESULTS_KEY = "backtest_save_results"
BACKTEST_BLOCKED_REASONS_KEY = "backtest_blocked_reasons"
BACKTEST_COLLECTION_PERIOD_KEY = "backtest_prepare_collection_period"
BACKTEST_PARAMETERS_KEY = "backtest_strategy_parameters"
BACKTEST_PARAMETERS_RESET_KEY = "backtest_strategy_parameters_reset"
BACKTEST_COMBINATION_MODE_KEY = "backtest_combination_mode"
BACKTEST_COMBINATION_WEIGHTS_KEY = "backtest_combination_weights"
BACKTEST_PORTFOLIO_STRATEGY_KEY = "backtest_portfolio_strategy"
BACKTEST_GUIDE_PRESET_KEY = "backtest_guide_preset"
BACKTEST_GUIDE_APPLY_KEY = "backtest_guide_apply"


@dataclass(frozen=True, slots=True)
class LoadedDataset:
    dataset: str
    filename: str | None
    frame: pd.DataFrame | None


@dataclass(frozen=True, slots=True)
class LoadedBacktestInputs:
    symbol: str
    indicator: LoadedDataset
    investor: LoadedDataset
    price: LoadedDataset
    golden_cross_signal: LoadedDataset

    def readiness_datasets(self) -> dict[str, pd.DataFrame | None]:
        return {
            DAILY_PRICES_INDICATORS: self.indicator.frame,
            INVESTOR_DAILY: self.investor.frame,
        }

    def adapter_datasets(self) -> dict[str, pd.DataFrame | None]:
        return {
            DAILY_PRICES_INDICATORS: self.indicator.frame,
            INVESTOR_DAILY: self.investor.frame,
            GOLDEN_CROSS_SIGNALS: self.golden_cross_signal.frame,
        }


def render_backtest_tab(
    snapshot,
    service: DashboardDataService,
    *,
    symbol_lookup: SymbolLookup,
) -> None:
    st.caption("기본 골든크로스 저장 신호는 실행 시 현재 지표의 거래일·종가와 대조합니다. 불일치하면 준비 실행으로 신호를 다시 생성해 주세요.")

    symbol_entries = _resolve_symbol_entries(snapshot, symbol_lookup)
    selection_map = {entry.symbol: entry for entry in symbol_entries}
    available_symbols = list(selection_map)
    strategy_specs = list_backtest_strategy_specs()
    strategy_options = [spec.strategy_id for spec in strategy_specs]
    strategy_labels = {spec.strategy_id: spec.strategy_name for spec in strategy_specs}

    if not available_symbols:
        st.warning("선택 가능한 종목 목록이 아직 없습니다. 먼저 종목 마스터 또는 수집 데이터를 준비해 주세요.")
        return

    with st.expander("전략 검증 흐름", expanded=False):
        _render_backtest_flow_cards()

    _render_backtest_guide_panel(strategy_labels)

    persisted_symbols = st.session_state.get(BACKTEST_SELECTED_SYMBOLS_KEY, ["005930"])
    if not isinstance(persisted_symbols, (list, tuple)):
        persisted_symbols = []
    default_symbols = [symbol for symbol in persisted_symbols if symbol in available_symbols] or available_symbols[:1]
    persisted_strategies = st.session_state.get(BACKTEST_SELECTED_STRATEGIES_KEY, ["golden-cross"])
    if not isinstance(persisted_strategies, (list, tuple)):
        persisted_strategies = []
    default_strategies = [strategy for strategy in persisted_strategies if strategy in strategy_options]
    if not default_strategies:
        default_strategies = ["golden-cross"] if "golden-cross" in strategy_options else strategy_options[:1]
    _sanitize_multiselect_state(BACKTEST_SELECTED_SYMBOLS_KEY, available_symbols, default_symbols)
    _sanitize_multiselect_state(BACKTEST_SELECTED_STRATEGIES_KEY, strategy_options, default_strategies)

    with st.container(border=True):
        st.markdown("#### 백테스트 실행 조건")
        selector_columns = st.columns(2, gap="small")
        selected_symbols = selector_columns[0].multiselect(
            "종목 선택",
            options=available_symbols,
            default=default_symbols,
            format_func=lambda symbol: format_symbol_option(selection_map[symbol]),
            key=BACKTEST_SELECTED_SYMBOLS_KEY,
        )
        selected_strategy_ids = selector_columns[1].multiselect(
            "전략 선택",
            options=strategy_options,
            default=default_strategies,
            format_func=lambda strategy_id: f"{strategy_labels[strategy_id]} ({strategy_id})",
            key=BACKTEST_SELECTED_STRATEGIES_KEY,
        )
        min_period_date, max_period_date = collection_period_bounds()
        selected_period = st.date_input(
            "준비용 수집 조회 기간",
            value=default_collection_period(),
            min_value=min_period_date,
            max_value=max_period_date,
            key=BACKTEST_COLLECTION_PERIOD_KEY,
        )
        collection_period = normalize_collection_period(selected_period)
        lookback_days = collection_days_from_period(collection_period)
        st.caption("준비 실행은 자동으로 돌지 않습니다. 버튼을 눌렀을 때만 수집, 지표 계산, 골든크로스 신호 생성을 순서대로 수행합니다.")

        parameter_settings, parameter_errors = _render_backtest_parameter_panel(selected_strategy_ids, strategy_labels)
        combination_settings, combination_errors = _render_backtest_combination_panel(selected_strategy_ids, strategy_labels)

        selected_items = [
            ResolvedSymbol(raw_input=symbol, symbol=symbol, symbol_name=selection_map[symbol].symbol_name)
            for symbol in selected_symbols
        ]
        loaded_inputs = {item.symbol: _load_backtest_inputs(service, item.symbol) for item in selected_items}
        readiness_payload = _build_readiness_payload(
            selected_items=selected_items,
            selected_strategy_ids=selected_strategy_ids,
            loaded_inputs=loaded_inputs,
            strategy_labels=strategy_labels,
            strategy_parameters=parameter_settings,
            combination_settings=combination_settings,
            preparation_period=collection_period,
        )

        _render_backtest_selection_summary(
            selected_items, selected_strategy_ids, strategy_labels, int(lookback_days),
            preparation_period=collection_period,
        )
        _render_readiness_panel(readiness_payload)
        for error in parameter_errors:
            st.warning(f"실험 설정 확인 필요: {error}")
        for error in combination_errors:
            st.warning(f"전략 조합 확인 필요: {error}")

        action_columns = st.columns(2, gap="small")
        if action_columns[0].button("준비 실행", width="stretch", type="primary"):
            _run_prepare_action(selected_items, int(lookback_days))
        if action_columns[1].button("백테스트 실행", width="stretch"):
            if parameter_errors or combination_errors:
                st.session_state.pop(BACKTEST_RESULTS_KEY, None)
                st.session_state[BACKTEST_BLOCKED_REASONS_KEY] = parameter_errors + combination_errors
                set_action_message("백테스트 실행 차단: 실험 설정과 전략 조합의 오류를 먼저 수정해 주세요.", "warning")
                st.rerun()
            else:
                _run_backtest_action(
                    selected_items=selected_items,
                    selected_strategy_ids=selected_strategy_ids,
                    loaded_inputs=loaded_inputs,
                    strategy_parameters=parameter_settings,
                    combination_settings=combination_settings,
                    preparation_period=collection_period,
                )

    history_results = _render_backtest_history_panel(service)
    if isinstance(history_results, dict):
        st.markdown("#### 선택한 저장 이력 결과")
        _render_results_panel(service, history_results)

    stored_results = st.session_state.get(BACKTEST_RESULTS_KEY)
    if isinstance(stored_results, dict):
        if isinstance(history_results, dict):
            st.markdown("#### 이번 세션 실행 결과")
        _render_results_panel(service, stored_results)
        _render_save_results_panel(service, stored_results)


def _render_save_results_panel(service: DashboardDataService, results: dict[str, object]) -> None:
    summary = results.get("summary_frame")
    trades = results.get("trade_frame")
    if not isinstance(summary, pd.DataFrame) or summary.empty or not isinstance(trades, pd.DataFrame):
        return
    st.markdown("#### 이번 실행 결과 저장")
    symbols = ", ".join(summary["symbol"].astype(str).unique()) if "symbol" in summary else "기록 없음"
    st.caption(
        f"실행 당시 결과 {len(summary)}개 · 종목 {symbols}. 단일·조합의 요약과 거래 로그, 설정·입력 출처를 함께 저장합니다. "
        "현재 위젯 선택은 저장된 결과를 바꾸지 않으며, 조회·실행만으로 자동 저장하지 않습니다."
    )
    if results.get("saved_artifacts"):
        st.success("이 실행 결과는 저장됐습니다. 위의 저장된 실행 이력에서 다시 확인할 수 있습니다.")
        return
    if not st.button("실행 결과 저장", key=BACKTEST_SAVE_RESULTS_KEY, width="stretch"):
        return
    try:
        storage = service.get_dataset_storage()
        if storage is None:
            storage = CsvStorage(service.processed_root)
        saved = save_backtest_batch(storage, summary, trades)
    except BacktestArtifactSaveError as error:
        st.error(
            f"저장에 실패했습니다. 확인된 저장 파일 {len(error.saved)}개이며 일부 결과가 남아 있을 수 있습니다. "
            "저장 이력을 확인해 주세요. 기존 파일은 자동으로 덮어쓰지 않습니다."
        )
    except FileExistsError:
        st.error("같은 실행 결과의 저장 파일이 이미 있어 덮어쓰지 않았습니다. 저장된 실행 이력을 확인해 주세요.")
    except Exception:  # optional storage failures must not appear successful
        st.error("결과를 저장하지 못했습니다. 결과의 기록 형식과 저장소 상태를 확인해 주세요.")
    else:
        results["saved_artifacts"] = tuple(str(item.path) for item in saved)
        st.success("실행 결과를 저장했습니다. 저장된 실행 이력에서 다시 확인할 수 있습니다.")
        st.rerun()


def _render_backtest_flow_cards() -> None:
    st.markdown(
        """
        <div class="streamlit-card backtest-flow-card">
          <div class="section-copy">종목과 전략을 먼저 고른 뒤 준비 상태를 확인하고, 결과는 수익률·승률·거래 로그 순서로 읽습니다.</div>
          <div class="backtest-step-grid">
            <div><span>1</span><strong>종목 선택</strong><p>검증할 관심 종목을 고릅니다.</p></div>
            <div><span>2</span><strong>전략 선택</strong><p>비교할 전략을 여러 개 선택합니다.</p></div>
            <div><span>3</span><strong>준비 확인</strong><p>필요 데이터와 차단 사유를 확인합니다.</p></div>
            <div><span>4</span><strong>결과 비교</strong><p>수익률, 승률, 거래 기록을 비교합니다.</p></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_backtest_selection_summary(
    selected_items: list[ResolvedSymbol],
    selected_strategy_ids: list[str],
    strategy_labels: dict[str, str],
    lookback_days: int,
    *,
    preparation_period: tuple[date, date] | None = None,
) -> None:
    symbols = ", ".join(item.symbol_name or item.symbol for item in selected_items) or "선택 없음"
    strategies = ", ".join(strategy_labels.get(strategy_id, strategy_id) for strategy_id in selected_strategy_ids) or "선택 없음"
    st.markdown(
        f"""
        <div class="selection-summary-card">
          <div><span>선택 종목</span><strong>{escape(symbols)}</strong></div>
          <div><span>선택 전략</span><strong>{escape(strategies)}</strong></div>
          <div><span>준비용 선택 범위</span><strong>{escape(format_preparation_selection(preparation_selection(preparation_period, lookback_days=lookback_days)))}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _apply_backtest_preset(preset_id: str) -> None:
    preset = get_preset(preset_id)
    parameters, mode, weights = resolve_preset_settings(preset)
    # Complete validation above precedes every session mutation. This runs
    # before the execution widgets are created, including previously used keys.
    updates = {
        BACKTEST_SELECTED_STRATEGIES_KEY: list(preset.strategy_ids),
        BACKTEST_PARAMETERS_KEY: parameters,
        BACKTEST_COMBINATION_MODE_KEY: mode,
        BACKTEST_COMBINATION_WEIGHTS_KEY: weights,
    }
    for strategy_id, values in parameters.items():
        updates.update({f"backtest_parameter_{strategy_id}_{key}": value for key, value in values.items()})
    updates.update({f"backtest_combination_weight_{strategy_id}": weight for strategy_id, weight in weights.items()})
    for key in list(st.session_state):
        if str(key).startswith(("backtest_parameter_", "backtest_combination_weight_")):
            st.session_state.pop(key, None)
    st.session_state.update(updates)


def _render_backtest_guide_panel(strategy_labels: dict[str, str]) -> None:
    with st.expander("설정 가이드와 비교용 프리셋", expanded=False):
        st.caption("현재 프로젝트의 기본 실험값과 비교 예제입니다. 종목별 최적값 추천이 아니며 실제 시장 추천 검증 전입니다.")
        options = [preset.preset_id for preset in PRESETS]
        if st.session_state.get(BACKTEST_GUIDE_PRESET_KEY) not in options:
            st.session_state.pop(BACKTEST_GUIDE_PRESET_KEY, None)
        selected = st.selectbox("비교용 프리셋", options=options,
                                format_func=lambda preset_id: get_preset(preset_id).title,
                                key=BACKTEST_GUIDE_PRESET_KEY)
        preset = get_preset(selected)
        parameters, mode, weights = resolve_preset_settings(preset)
        st.markdown(f"**목적** · {preset.purpose}")
        for strategy_id in preset.strategy_ids:
            st.markdown(f"**{strategy_labels[strategy_id]}**")
            st.caption("적용할 기본 실험값: " + format_backtest_parameters(strategy_id, parameters[strategy_id]))
            st.caption("필요 자료·준비 조건: " + strategy_guide(strategy_id).preparation)
        if len(preset.strategy_ids) == 1:
            st.caption("단일 전략 예제입니다. 적용하면 이 전략만 선택하며 조합 결과는 만들지 않습니다.")
        else:
            st.caption(resolve_backtest_combination_settings(list(preset.strategy_ids), mode, weights).summary())
        st.caption("적용: 전략 선택·실험값·조합·가중치를 예제의 기본값으로 바꿉니다. 종목·준비 기간·기존 결과·저장 이력은 유지합니다. 실행·저장은 별도이며 적용 후 직접 조절할 수 있습니다.")
        if st.button("이 프리셋 적용", key=BACKTEST_GUIDE_APPLY_KEY):
            try:
                _apply_backtest_preset(selected)
            except ValueError as error:
                st.error(f"프리셋 설정 확인 필요: {error}")
            else:
                st.success("설정만 적용했습니다. 백테스트 실행은 별도입니다. 기존 결과는 당시 설정 그대로 유지됩니다.")
        with st.expander("조합과 결과를 읽는 방법", expanded=False):
            st.caption("AND: 모두 매수 또는 모두 매도에 합의해야 신호를 냅니다. OR: 매수·매도 양방향 충돌은 관망합니다.")
            st.caption("가중치 1.0은 매수 +·매도 - 동일투표이며 0점은 관망합니다. 자금 배분이 아닙니다.")
            for note in preset.notes:
                st.caption(note)
            st.caption("실제 준비·실행 가능 여부는 아래 준비 상태가 판단합니다. 자료 부족을 가이드만으로 해결하거나 실행하지 않습니다.")
            st.caption("기존 결과는 당시 설정의 결과로 유지되며 새 프리셋의 결과가 아닙니다. 같은 종목·입력 기간·준비 자료·비용 조건을 맞춰 별도로 실행해 비교하세요.")
        with st.expander("전략별 기준과 필요한 데이터", expanded=False):
            for strategy_id, label in strategy_labels.items():
                detail = strategy_guide(strategy_id)
                st.markdown(f"**{label}**")
                st.caption("기본 실험값: " + format_backtest_parameters(strategy_id))
                st.markdown(f"매수: {detail.buy}  \n매도: {detail.sell}")
                st.caption("필요 자료: " + detail.preparation)
                if detail.caution:
                    st.caption(detail.caution)


def _render_backtest_parameter_panel(
    selected_strategy_ids: list[str],
    strategy_labels: dict[str, str],
) -> tuple[dict[str, dict[str, float]], tuple[str, ...]]:
    st.markdown("#### 실험 설정")
    st.caption("기본값은 현재 전략과 동일합니다. 값을 바꾸면 과거 데이터에서만 실험하며, 최적값 추천이나 자동 탐색은 하지 않습니다.")
    if st.button("실험 설정 기본값으로 되돌리기", key=BACKTEST_PARAMETERS_RESET_KEY):
        _reset_backtest_parameter_settings(selected_strategy_ids)
        st.rerun()
    current_settings = st.session_state.get(BACKTEST_PARAMETERS_KEY, {})
    stored_settings = current_settings if isinstance(current_settings, dict) else {}
    resolved_settings: dict[str, dict[str, float]] = {}
    errors: list[str] = []

    if "golden-cross-trend" in selected_strategy_ids:
        st.info(
            "Golden Cross + Trend Filter는 골든크로스 매수에만 장기 추세선 조건을 적용합니다. "
            "종가가 추세선보다 높아야 매수하며, 데드크로스 매도는 추세선과 무관하게 유지합니다. "
            "입력 종가로 이동평균을 다시 계산하므로 추세선 준비 전에는 신규 매수를 보류합니다. "
            "기존 골든크로스는 저장된 이동평균·신호를 사용할 수 있으므로 비교할 때 입력 기간과 준비 구간도 확인하세요."
        )

    for strategy_id in selected_strategy_ids:
        definitions = list_backtest_parameter_definitions(strategy_id)
        if not definitions:
            st.info(f"{strategy_labels.get(strategy_id, strategy_id)} 전략은 현재 조절 가능한 실험 설정이 없습니다.")
            resolved_settings[strategy_id] = {}
            continue
        st.markdown(f"**{strategy_labels.get(strategy_id, strategy_id)} 설정**")
        previous_values = stored_settings.get(strategy_id, {})
        raw_values: dict[str, object] = {}
        input_columns = st.columns(len(definitions), gap="small")
        for column, definition in zip(input_columns, definitions, strict=True):
            widget_key = f"backtest_parameter_{strategy_id}_{definition.key}"
            fallback_value = definition.default
            if isinstance(previous_values, dict):
                fallback_value = previous_values.get(definition.key, fallback_value)
            raw_values[definition.key] = column.number_input(
                definition.label,
                min_value=float(definition.minimum),
                max_value=float(definition.maximum),
                value=float(fallback_value),
                step=float(definition.step),
                key=widget_key,
                help=definition.description,
            )
        try:
            resolved = resolve_backtest_parameters(strategy_id, raw_values)
            resolved_settings[strategy_id] = resolved
            status = "기본 전략 설정" if is_default_backtest_parameters(strategy_id, resolved) else "실험 설정 적용"
            st.caption(f"{status}: {format_backtest_parameters(strategy_id, resolved)}")
        except ValueError as error:
            errors.append(f"{strategy_labels.get(strategy_id, strategy_id)} · {error}")

    st.session_state[BACKTEST_PARAMETERS_KEY] = resolved_settings
    return resolved_settings, tuple(errors)


def _reset_backtest_parameter_settings(selected_strategy_ids: list[str]) -> None:
    restored = {
        strategy_id: default_backtest_parameters(strategy_id)
        for strategy_id in selected_strategy_ids
    }
    st.session_state[BACKTEST_PARAMETERS_KEY] = restored
    for strategy_id, values in restored.items():
        for parameter_key, value in values.items():
            st.session_state[f"backtest_parameter_{strategy_id}_{parameter_key}"] = value


def _render_backtest_combination_panel(
    selected_strategy_ids: list[str],
    strategy_labels: dict[str, str],
) -> tuple[BacktestCombinationSettings | None, tuple[str, ...]]:
    st.markdown("#### 복수 전략 조합")
    if len(selected_strategy_ids) < 2:
        st.info("전략을 두 개 이상 선택하면 AND, OR, 가중치 방식으로 조합 결과를 단일 전략 결과와 함께 비교할 수 있습니다.")
        return None, ()

    st.caption("기본 AND는 모두 같은 방향일 때만 신호를 냅니다. OR은 한 전략의 신호를 반영하고, 가중치는 매수 +·매도 - 점수를 더해 0점이면 관망합니다.")
    mode = st.selectbox(
        "조합 방식",
        options=[COMBINATION_MODE_AND, COMBINATION_MODE_OR, COMBINATION_MODE_WEIGHTED],
        format_func=lambda value: COMBINATION_MODE_LABELS[value],
        key=BACKTEST_COMBINATION_MODE_KEY,
    )
    raw_weights: dict[str, object] = {}
    if mode == COMBINATION_MODE_WEIGHTED:
        st.caption("권장 시작값은 모든 전략 1.0입니다. 이는 성과 예측이 아닌 중립 비교 기준이며, 합계가 1일 필요는 없습니다.")
        saved_weights = st.session_state.get(BACKTEST_COMBINATION_WEIGHTS_KEY, {})
        if not isinstance(saved_weights, dict):
            saved_weights = {}
        for strategy_id in selected_strategy_ids:
            raw_weights[strategy_id] = st.number_input(
                f"{strategy_labels.get(strategy_id, strategy_id)} 가중치",
                min_value=0.1,
                max_value=3.0,
                value=float(saved_weights.get(strategy_id, 1.0)),
                step=0.1,
                key=f"backtest_combination_weight_{strategy_id}",
            )
        st.session_state[BACKTEST_COMBINATION_WEIGHTS_KEY] = raw_weights
    try:
        return resolve_backtest_combination_settings(selected_strategy_ids, mode, raw_weights), ()
    except ValueError as error:
        return None, (str(error),)


def _render_backtest_history_panel(service: DashboardDataService) -> dict[str, object] | None:
    return render_backtest_history_panel(
        service,
        load_result=_load_backtest_history_result,
        st_api=st,
    )


def _sanitize_multiselect_state(key: str, options: list[str], fallback: list[str]) -> None:
    _sanitize_session_multiselect_state(st.session_state, key, options, fallback)


def _load_backtest_history_result(
    service: DashboardDataService,
    entry: dict[str, object],
) -> tuple[dict[str, object] | None, tuple[str, ...]]:
    summary_frame = entry.get("summary_frame")
    if not isinstance(summary_frame, pd.DataFrame) or summary_frame.empty:
        return None, ("저장된 실행 이력에 요약 결과가 없습니다.",)

    summary_frame = summary_frame.copy()
    if "symbol_name" not in summary_frame.columns:
        summary_frame["symbol_name"] = str(entry.get("symbol_name", ""))
    elif summary_frame["symbol_name"].isna().all():
        summary_frame["symbol_name"] = str(entry.get("symbol_name", ""))

    messages: list[str] = []
    trade_frame, trade_messages = _load_history_trade_frame(service, str(entry.get("run_id", "")))
    messages.extend(trade_messages)
    daily_equity_frame, daily_message = _load_history_daily_equity_frame(service, summary_frame, entry, trade_frame)
    return {
        "summary_frame": summary_frame,
        "comparison_frame": _build_comparison_frame(summary_frame),
        "trade_frame": trade_frame,
        "chart_frame": _build_cumulative_trade_return_frame(trade_frame),
        "daily_equity_frame": daily_equity_frame,
        "daily_equity_notice": daily_message,
        "history_warnings": tuple(messages),
    }, tuple()


def _load_history_trade_frame(service: DashboardDataService, run_id: str) -> tuple[pd.DataFrame, tuple[str, ...]]:
    if not run_id:
        return pd.DataFrame(), ("이 실행 이력에는 run_id가 없어 연결된 거래 로그를 확인할 수 없습니다.",)
    frames: list[pd.DataFrame] = []
    messages: list[str] = []
    try:
        previews = service.list_backtest_history_previews("backtest_trades")
    except Exception as error:  # noqa: BLE001
        return pd.DataFrame(), (f"저장된 거래 로그 목록을 읽지 못했습니다: {error}",)
    for preview in previews:
        if run_id not in preview.path.name:
            continue
        try:
            frame = service.load_preview_frame(preview)
        except Exception as error:  # noqa: BLE001
            messages.append(f"거래 로그 파일을 읽지 못했습니다 ({preview.path.name}): {error}")
            continue
        if "run_id" not in frame.columns:
            messages.append(f"거래 로그에 run_id가 없어 이력과 연결할 수 없습니다: {preview.path.name}")
            continue
        matched = frame[frame["run_id"].astype(str) == run_id].copy()
        if not matched.empty:
            frames.append(matched)
    if not frames:
        messages.append("연결된 거래 로그가 없어 누적 수익률과 거래 내역은 표시하지 않습니다.")
        return pd.DataFrame(), tuple(messages)
    return pd.concat(frames, ignore_index=True), tuple(messages)


def _load_history_daily_equity_frame(
    service: DashboardDataService,
    summary_frame: pd.DataFrame,
    entry: dict[str, object],
    trade_frame: pd.DataFrame,
) -> tuple[pd.DataFrame, str | None]:
    summary_row = summary_frame.iloc[0]
    dataset = _history_text(summary_row, "signal_source_dataset")
    filename = _history_text(summary_row, "signal_source_filename")
    if not dataset or not filename:
        return pd.DataFrame(), "저장된 신호 원본 정보가 없어 이 실행 이력의 일별 평가금액은 복원할 수 없습니다."
    if Path(filename).name != filename:
        return pd.DataFrame(), "저장된 신호 원본 파일명이 올바르지 않아 일별 평가금액을 복원하지 않았습니다."
    try:
        storage = service.get_dataset_storage()
        if storage is not None:
            signal_frame = storage.load(dataset, filename)
        else:
            candidates = (service.processed_root / dataset / filename, service.raw_root / dataset / filename)
            signal_path = next((path for path in candidates if path.exists()), None)
            if signal_path is None:
                raise FileNotFoundError(filename)
            signal_frame = pd.read_csv(signal_path)
    except (FileNotFoundError, pd.errors.EmptyDataError) as error:
        return pd.DataFrame(), f"신호 원본을 찾을 수 없어 일별 평가금액을 복원하지 못했습니다: {error}"
    except Exception as error:  # noqa: BLE001
        return pd.DataFrame(), f"신호 원본을 읽지 못해 일별 평가금액을 복원하지 못했습니다: {error}"
    try:
        daily_equity_frame = build_daily_mark_to_market_equity_curve(signal_frame, trade_frame)
    except Exception as error:  # noqa: BLE001
        return pd.DataFrame(), f"저장된 신호로 일별 평가금액을 계산하지 못했습니다: {error}"
    if daily_equity_frame.empty:
        return daily_equity_frame, "저장된 신호에는 일별 평가금액을 계산할 가격 데이터가 없습니다."
    symbol = str(entry.get("symbol", ""))
    symbol_name = str(entry.get("symbol_name", ""))
    strategy_id = str(entry.get("strategy_id", ""))
    strategy_name = str(entry.get("strategy_name", ""))
    daily_equity_frame["symbol"] = symbol
    daily_equity_frame["symbol_name"] = symbol_name
    daily_equity_frame["strategy_id"] = strategy_id
    daily_equity_frame["strategy_name"] = strategy_name
    daily_equity_frame["series_label"] = f"{symbol_name or symbol} · {strategy_name or strategy_id}"
    return daily_equity_frame, None


def _resolve_symbol_entries(snapshot, symbol_lookup: SymbolLookup) -> list[SymbolEntry]:
    entries = list(symbol_lookup.list_entries())
    if entries:
        return entries

    symbol_names: dict[str, str] = {}
    for preview in [*getattr(snapshot, "raw_previews", []), *getattr(snapshot, "processed_previews", [])]:
        symbol = str(getattr(preview, "symbol", "")).strip()
        if not symbol:
            continue
        symbol_names.setdefault(symbol, str(getattr(preview, "symbol_name", "")).strip())
    return [SymbolEntry(symbol=symbol, symbol_name=name) for symbol, name in sorted(symbol_names.items())]


def _build_readiness_payload(
    *,
    selected_items: list[ResolvedSymbol],
    selected_strategy_ids: list[str],
    loaded_inputs: dict[str, LoadedBacktestInputs],
    strategy_labels: dict[str, str],
    strategy_parameters: dict[str, dict[str, float]] | None = None,
    combination_settings: BacktestCombinationSettings | None = None,
    preparation_period: tuple[date, date] | None = None,
) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    range_rows: list[dict[str, object]] = []
    selected_preparation = preparation_selection(
        preparation_period,
        lookback_days=collection_days_from_period(preparation_period) if preparation_period is not None else None,
    )
    blocked_reasons: list[str] = []
    ready_count = 0
    total_count = 0

    for item in selected_items:
        signal_frames: dict[str, pd.DataFrame] = {}
        readiness = check_backtest_readiness(selected_strategy_ids, loaded_inputs[item.symbol].readiness_datasets())
        for strategy_result in readiness.strategy_results:
            total_count += 1
            if strategy_result.ready:
                ready_count += 1
            else:
                blocked_reasons.extend(
                    f"{item.symbol_name or item.symbol} · {strategy_result.strategy_id}: {reason}"
                    for reason in strategy_result.blocking_reasons
                )
            rows.append(
                {
                    "symbol": item.symbol,
                    "symbol_name": item.symbol_name,
                    "strategy_id": strategy_result.strategy_id,
                    "strategy_name": strategy_labels.get(strategy_result.strategy_id, strategy_result.strategy_id),
                    "ready": "준비 완료" if strategy_result.ready else "차단",
                    "blocking_reasons": " / ".join(strategy_result.blocking_reasons) if strategy_result.blocking_reasons else "-",
                }
            )
            input_range = unavailable_input_range("준비 차단으로 최종 입력을 계산하지 않았습니다.")
            if strategy_result.ready:
                try:
                    if strategy_parameters is not None and strategy_result.strategy_id not in strategy_parameters:
                        raise ValueError("invalid selected parameters")
                    parameters = resolve_backtest_parameters(
                        strategy_result.strategy_id, (strategy_parameters or {}).get(strategy_result.strategy_id),
                    )
                    output = DEFAULT_BACKTEST_ADAPTER_REGISTRY.build_signal_rows(
                        strategy_result.strategy_id, loaded_inputs[item.symbol].adapter_datasets(), parameters=parameters,
                    )
                    signal_frames[strategy_result.strategy_id] = output.signal_rows
                    input_range = signal_input_range(output.signal_rows)
                except Exception:  # Display-only preview must not change the existing execution gate.
                    input_range = unavailable_input_range("전략 설정 또는 신호 입력을 확인해 주세요. 실행 전 범위 계산에 실패했습니다.")
            range_rows.append({**rows[-1], **input_range, **selected_preparation})

        if combination_settings is not None:
            combined_range = unavailable_input_range("선택 전략의 입력을 모두 확인할 수 없어 조합 범위를 계산하지 않았습니다.")
            if set(signal_frames) == set(selected_strategy_ids):
                try:
                    combined_range = signal_input_range(combine_strategy_signal_rows(signal_frames, combination_settings))
                except Exception:
                    combined_range = unavailable_input_range("공통 거래일 또는 조합 입력을 확인해 주세요.")
            range_rows.append({
                "symbol": item.symbol, "symbol_name": item.symbol_name,
                "strategy_id": combination_settings.strategy_id, "strategy_name": combination_settings.strategy_name,
                **combined_range, **selected_preparation,
            })

    return {
        "rows": pd.DataFrame(rows),
        "blocked_reasons": tuple(blocked_reasons),
        "ready_count": ready_count,
        "total_count": total_count,
        "can_run": total_count > 0 and ready_count == total_count,
        "input_ranges": pd.DataFrame(range_rows),
    }


def _render_readiness_panel(payload: dict[str, object]) -> None:
    st.markdown("#### 준비 상태")
    summary_columns = st.columns(3, gap="small")
    summary_columns[0].metric("선택 조합", payload["total_count"])
    summary_columns[1].metric("준비 완료", payload["ready_count"])
    summary_columns[2].metric("실행 가능", "예" if payload["can_run"] else "아니오")

    rows = payload["rows"]
    if isinstance(rows, pd.DataFrame) and not rows.empty:
        cards = []
        for _, row in rows.head(6).iterrows():
            state_class = "ready" if str(row.get("ready")) == "준비 완료" else "blocked"
            cards.append(
                f"""
                <div class="readiness-card readiness-card-{state_class}">
                  <div class="readiness-symbol">{escape(str(row.get("symbol_name") or row.get("symbol") or ""))}</div>
                  <strong>{escape(str(row.get("strategy_name") or row.get("strategy_id") or ""))}</strong>
                  <span>{escape(str(row.get("ready", "")))}</span>
                  <p>{escape(str(row.get("blocking_reasons", "")))}</p>
                </div>
                """,
            )
        st.markdown(f'<div class="readiness-card-grid">{"".join(" ".join(card.splitlines()).strip() for card in cards)}</div>', unsafe_allow_html=True)
        st.dataframe(rows, width="stretch", hide_index=True)
    else:
        st.info("백테스트를 확인하려면 종목과 전략을 하나 이상 선택해 주세요.")

    blocked_reasons = payload["blocked_reasons"]
    if blocked_reasons:
        st.warning("실행 차단 사유\n- " + "\n- ".join(str(reason) for reason in blocked_reasons))
    ranges = payload.get("input_ranges")
    if isinstance(ranges, pd.DataFrame) and not ranges.empty:
        _render_input_range_panel(ranges, preview=True)


def _render_input_range_panel(ranges: pd.DataFrame, *, preview: bool = False) -> None:
    st.markdown("#### 실제 입력 범위" + (" · 현재 메모리 입력 예상" if preview else " · 실행 당시 기록"))
    st.caption(
        "전략 신호 생성·조합 후 실제 백테스트 입력의 유효 고유 일봉 기준입니다. 지표 결측으로 관망한 가격 일봉도 포함합니다. "
        "준비용 선택은 입력 기간 필터나 수집 실행 증거가 아니며, 아래 평가곡선의 평가 기간과 구분합니다."
    )
    if preview:
        st.caption("범위 계산은 실행·수집·저장을 하지 않습니다. 기존 준비 요건 검사와 구분하며, 범위 확인 불가는 실제 실행 시 차단될 수 있습니다.")
    display_rows = [
        {
            "종목": row.get("symbol_name") or row.get("symbol"),
            "전략": row.get("strategy_name") or row.get("strategy_id"),
            "실제 입력 범위": format_input_range(row),
            "준비용 선택 범위": format_preparation_selection(row),
        }
        for _, row in ranges.iterrows()
    ]
    # Separate, unindented blocks keep every value readable without table scrolling.
    for row in display_rows:
        st.markdown(
            '<div class="summary-box" data-backtest-input-range="true" '
            'style="min-width:0;max-width:100%;box-sizing:border-box;white-space:normal;overflow-wrap:anywhere;margin-bottom:0.65rem;">'
            f'<p><strong>종목:</strong> {escape(str(row["종목"]))}<br>'
            f'<strong>전략:</strong> {escape(str(row["전략"]))}</p>'
            f'<p><strong>실제 입력 범위:</strong><br>{escape(row["실제 입력 범위"])}</p>'
            f'<p><strong>준비용 선택 범위:</strong><br>{escape(row["준비용 선택 범위"])}</p>'
            '</div>',
            unsafe_allow_html=True,
        )
    st.dataframe(pd.DataFrame(display_rows), width="stretch", hide_index=True)
    if any("기록 없음" in str(value) for row in display_rows for value in row.values()):
        st.caption("기록 없음은 실행 당시 범위가 저장되지 않았다는 뜻입니다. 현재 선택·원본 전체·거래 날짜·평가곡선으로 추정하지 않습니다.")


def _run_prepare_action(selected_items: list[ResolvedSymbol], lookback_days: int) -> None:
    try:
        resolved_items = require_selected_items(selected_items)
        collect_result = collect_market_data_for_symbols(
            symbols=[item.symbol for item in resolved_items],
            days=lookback_days,
        )
        successful_symbols = analysis_ready_symbols_from_collection_result(collect_result)
        collected_symbols = successful_symbols_from_collection_result(collect_result)
        unready_count = len(set(collected_symbols) - set(successful_symbols))
        failed_count = int(collect_result.get("failed_count", 0))
        coverage_summary = collection_coverage_summary(collect_result)
        coverage_suffix = " · " + coverage_summary if coverage_summary else ""
        if not successful_symbols:
            if collected_symbols:
                set_action_message(
                    f"백테스트 준비 중단: 수집 {len(collected_symbols)}개 완료 · 분석 자료 부족/미준비 {unready_count}개. 지표와 신호를 생성하지 않았습니다.{coverage_suffix}",
                    "warning",
                )
                st.rerun()
                return
            set_action_message(
                f"백테스트 준비 실패: {summarize_selected_items(resolved_items)} · 수집 성공 0개, 실패 {failed_count}개{coverage_suffix}",
                "error",
            )
            st.rerun()
            return

        for symbol in successful_symbols:
            generate_indicators_for_symbol(symbol)
            generate_golden_cross_signals_for_symbol(symbol)

        st.session_state[BACKTEST_BLOCKED_REASONS_KEY] = ()
        suffix = "" if failed_count == 0 else f" · 수집 실패 {failed_count}개"
        if unready_count:
            suffix += f" · 분석 자료 부족/미준비 {unready_count}개"
        set_action_message(
            f"백테스트 준비 완료: {summarize_selected_items(resolved_items)} · {len(successful_symbols)}개 준비 완료{suffix}{coverage_suffix}",
            "success" if failed_count == 0 and unready_count == 0 else "warning",
        )
    except Exception as error:  # noqa: BLE001
        set_action_message(f"백테스트 준비 중 오류가 발생했습니다: {error}", "error")
    st.rerun()


def _run_backtest_action(
    *,
    selected_items: list[ResolvedSymbol],
    selected_strategy_ids: list[str],
    loaded_inputs: dict[str, LoadedBacktestInputs],
    strategy_parameters: dict[str, dict[str, float]],
    combination_settings: BacktestCombinationSettings | None,
    preparation_period: tuple[date, date] | None = None,
) -> None:
    try:
        resolved_items = require_selected_items(selected_items)
        if not selected_strategy_ids:
            raise ValueError("백테스트 전략을 하나 이상 선택해 주세요.")
        resolved_parameters = {
            strategy_id: resolve_backtest_parameters(strategy_id, strategy_parameters.get(strategy_id))
            for strategy_id in selected_strategy_ids
        }

        blocking_reasons: list[str] = []
        for item in resolved_items:
            readiness = check_backtest_readiness(selected_strategy_ids, loaded_inputs[item.symbol].readiness_datasets())
            blocking_reasons.extend(
                f"{item.symbol_name or item.symbol} · {strategy_result.strategy_id}: {reason}"
                for strategy_result in readiness.strategy_results
                if not strategy_result.ready
                for reason in strategy_result.blocking_reasons
            )

        if blocking_reasons:
            st.session_state[BACKTEST_BLOCKED_REASONS_KEY] = tuple(blocking_reasons)
            st.session_state.pop(BACKTEST_RESULTS_KEY, None)
            set_action_message(
                f"백테스트 실행 차단: {len(blocking_reasons)}개 준비 문제를 해결한 뒤 다시 실행해 주세요.",
                "warning",
            )
            st.rerun()
            return

        st.session_state[BACKTEST_BLOCKED_REASONS_KEY] = ()
        result_bundle = _execute_backtests(
            resolved_items,
            selected_strategy_ids,
            loaded_inputs,
            strategy_parameters=resolved_parameters,
            combination_settings=combination_settings,
            **({"preparation_period": preparation_period} if preparation_period is not None else {}),
        )
        st.session_state[BACKTEST_RESULTS_KEY] = result_bundle
        set_action_message(
            f"백테스트 실행 완료: {summarize_selected_items(resolved_items)} · 전략 {len(selected_strategy_ids)}개",
            "success",
        )
    except Exception as error:  # noqa: BLE001
        st.session_state.pop(BACKTEST_RESULTS_KEY, None)
        st.session_state[BACKTEST_BLOCKED_REASONS_KEY] = (str(error),)
        set_action_message(f"백테스트 실행 중 오류가 발생했습니다: {error}", "error")
    st.rerun()


def _execute_backtests(
    selected_items: list[ResolvedSymbol],
    selected_strategy_ids: list[str],
    loaded_inputs: dict[str, LoadedBacktestInputs],
    *,
    strategy_parameters: dict[str, dict[str, float]] | None = None,
    combination_settings: BacktestCombinationSettings | None = None,
    preparation_period: tuple[date, date] | None = None,
) -> dict[str, object]:
    summaries: list[pd.DataFrame] = []
    trades: list[pd.DataFrame] = []
    daily_equity_curves: list[pd.DataFrame] = []
    batch_now = datetime.now(UTC)
    selected_preparation = preparation_selection(
        preparation_period,
        lookback_days=collection_days_from_period(preparation_period) if preparation_period is not None else None,
    )

    for item in selected_items:
        inputs = loaded_inputs[item.symbol]
        signal_frames: dict[str, pd.DataFrame] = {}
        component_contexts: dict[str, BacktestPersistenceContext] = {}
        for strategy_id in selected_strategy_ids:
            parameters = resolve_backtest_parameters(strategy_id, (strategy_parameters or {}).get(strategy_id))
            adapter_output = DEFAULT_BACKTEST_ADAPTER_REGISTRY.build_signal_rows(
                strategy_id,
                inputs.adapter_datasets(),
                parameters=parameters,
            )
            input_range = signal_input_range(adapter_output.signal_rows)
            raw_result = DEFAULT_BACKTEST_RUNNER.run(item.symbol, adapter_output.signal_rows)
            signal_frames[strategy_id] = adapter_output.signal_rows
            context = build_context(
                symbol=item.symbol,
                strategy_id=adapter_output.strategy_id,
                strategy_name=adapter_output.strategy_name,
                input_sources=_build_input_sources_for_strategy(strategy_id, inputs, parameters),
                strategy_parameters=parameters,
                now=batch_now,
            )
            component_contexts[strategy_id] = replace(context, input_sources=_component_input_sources(context))
            summary = enrich_summary(raw_result.summary, context)
            for key, value in {**input_range, **selected_preparation}.items():
                summary[key] = value
            summary["symbol_name"] = item.symbol_name
            parameter_status = "기본 전략 설정" if is_default_backtest_parameters(strategy_id, parameters) else "실험 설정"
            parameter_summary = f"{parameter_status}: {format_backtest_parameters(strategy_id, parameters)}"
            summary["strategy_parameter_summary"] = parameter_summary
            trade_frame = enrich_trades(raw_result.trades, context)
            trade_frame["symbol_name"] = item.symbol_name
            trade_frame["strategy_parameter_summary"] = parameter_summary
            daily_equity_curve = build_daily_mark_to_market_equity_curve(
                adapter_output.signal_rows,
                raw_result.trades,
            )
            daily_equity_curve["symbol"] = item.symbol
            daily_equity_curve["symbol_name"] = item.symbol_name
            daily_equity_curve["strategy_id"] = adapter_output.strategy_id
            daily_equity_curve["strategy_name"] = adapter_output.strategy_name
            daily_equity_curve["series_label"] = f"{item.symbol_name or item.symbol} · {adapter_output.strategy_name}"
            summaries.append(summary)
            trades.append(trade_frame)
            daily_equity_curves.append(daily_equity_curve)

        if combination_settings is not None:
            combined_rows = combine_strategy_signal_rows(signal_frames, combination_settings)
            combined_range = signal_input_range(combined_rows)
            combined_result = DEFAULT_BACKTEST_RUNNER.run(item.symbol, combined_rows)
            combination_metadata = build_combination_metadata(combination_settings, component_contexts)
            combination_context = build_context(
                symbol=item.symbol,
                strategy_id=combination_settings.strategy_id,
                strategy_name=combination_settings.strategy_name,
                input_sources=BacktestInputSources(
                    indicator_source_dataset=DAILY_PRICES_INDICATORS if inputs.indicator.filename else None,
                    indicator_source_filename=inputs.indicator.filename,
                    signal_source_dataset=None, signal_source_filename=None,
                    investor_source_dataset=INVESTOR_DAILY if "investor-flow-custom" in signal_frames and inputs.investor.filename else None,
                    investor_source_filename=inputs.investor.filename if "investor-flow-custom" in signal_frames else None,
                    price_source_dataset=None, price_source_filename=None,
                ),
                combination_settings=combination_metadata,
                now=batch_now,
            )
            combination_summary = enrich_summary(combined_result.summary, combination_context)
            for key, value in {**combined_range, **selected_preparation}.items():
                combination_summary[key] = value
            combination_summary["symbol_name"] = item.symbol_name
            parameter_summary = _strategy_parameter_summary_from_row(combination_summary.iloc[0])
            combination_summary["strategy_parameter_summary"] = parameter_summary
            combination_summary["combination_summary"] = combination_settings.summary()
            combination_trades = enrich_trades(combined_result.trades, combination_context)
            combination_trades["symbol_name"] = item.symbol_name
            combination_trades["strategy_parameter_summary"] = parameter_summary
            combination_trades["combination_summary"] = combination_settings.summary()
            combination_equity = build_daily_mark_to_market_equity_curve(combined_rows, combined_result.trades)
            combination_equity["symbol"] = item.symbol
            combination_equity["symbol_name"] = item.symbol_name
            combination_equity["strategy_id"] = combination_settings.strategy_id
            combination_equity["strategy_name"] = combination_settings.strategy_name
            combination_equity["series_label"] = f"{item.symbol_name or item.symbol} · {combination_settings.strategy_name}"
            summaries.append(combination_summary)
            trades.append(combination_trades)
            daily_equity_curves.append(combination_equity)

    summary_frame = pd.concat(summaries, ignore_index=True) if summaries else pd.DataFrame()
    trade_frame = pd.concat(trades, ignore_index=True) if trades else pd.DataFrame()
    daily_equity_frame = pd.concat(daily_equity_curves, ignore_index=True) if daily_equity_curves else pd.DataFrame()
    portfolio_result = build_equal_weight_portfolios(
        daily_equity_frame,
        selected_symbols=[item.symbol for item in selected_items],
    )
    comparison_frame = _build_comparison_frame(summary_frame)
    chart_frame = _build_cumulative_trade_return_frame(trade_frame)

    return {
        "summary_frame": summary_frame,
        "comparison_frame": comparison_frame,
        "trade_frame": trade_frame,
        "chart_frame": chart_frame,
        "daily_equity_frame": daily_equity_frame,
        "portfolio_equity_frame": portfolio_result.equity_frame,
        "portfolio_summary_frame": portfolio_result.summary_frame,
        "portfolio_constituent_frame": portfolio_result.constituent_frame,
        "portfolio_notices": portfolio_result.notices,
        "selected_symbols": [item.symbol for item in selected_items],
        "selected_strategy_ids": list(selected_strategy_ids),
        "strategy_parameters": strategy_parameters or {
            strategy_id: default_backtest_parameters(strategy_id) for strategy_id in selected_strategy_ids
        },
        "combination_settings": combination_settings.as_json() if combination_settings is not None else None,
        "generated_at": batch_now.isoformat(),
    }


def _component_input_sources(context: BacktestPersistenceContext) -> BacktestInputSources:
    """Record named adapter inputs, omitting loaded but unused datasets."""
    source = context.input_sources
    indicator = source.indicator_source_filename
    signal = source.signal_source_filename
    investor = source.investor_source_filename if context.strategy_id == "investor-flow-custom" else None
    return BacktestInputSources(
        indicator_source_dataset=source.indicator_source_dataset if indicator else None,
        indicator_source_filename=indicator,
        signal_source_dataset=source.signal_source_dataset if signal else None,
        signal_source_filename=signal,
        investor_source_dataset=source.investor_source_dataset if investor else None,
        investor_source_filename=investor,
        price_source_dataset=None, price_source_filename=None,
    )


def _build_input_sources_for_strategy(
    strategy_id: str,
    inputs: LoadedBacktestInputs,
    parameters: dict[str, float],
) -> BacktestInputSources:
    indicator_prices_only = strategy_id == "golden-cross-trend"
    uses_saved_golden_cross_signal = (
        strategy_id == "golden-cross"
        and is_default_backtest_parameters(strategy_id, parameters)
        and inputs.golden_cross_signal.filename is not None
        and inputs.golden_cross_signal.frame is not None
        and {"date", "close", "signal"}.issubset(inputs.golden_cross_signal.frame.columns)
    )
    return BacktestInputSources(
        indicator_source_dataset=DAILY_PRICES_INDICATORS,
        indicator_source_filename=inputs.indicator.filename,
        signal_source_dataset=GOLDEN_CROSS_SIGNALS if uses_saved_golden_cross_signal else None,
        signal_source_filename=inputs.golden_cross_signal.filename if uses_saved_golden_cross_signal else None,
        investor_source_dataset=None if indicator_prices_only else INVESTOR_DAILY,
        investor_source_filename=None if indicator_prices_only else inputs.investor.filename,
        price_source_dataset=None if indicator_prices_only else "daily_prices",
        price_source_filename=None if indicator_prices_only else inputs.price.filename,
    )


def _build_comparison_frame(summary_frame: pd.DataFrame) -> pd.DataFrame:
    if summary_frame.empty:
        return pd.DataFrame()
    columns = [
        "symbol",
        "symbol_name",
        "strategy_id",
        "strategy_name",
        "strategy_parameter_summary",
        "combination_summary",
        "trade_count",
        "win_rate_pct",
        "average_return_pct",
        "total_return_pct",
        "max_drawdown_pct",
        "buy_signal_count",
        "sell_signal_count",
    ]
    return summary_frame[[column for column in columns if column in summary_frame.columns]].copy()


def _build_cumulative_trade_return_frame(trade_frame: pd.DataFrame) -> pd.DataFrame:
    if trade_frame.empty:
        return pd.DataFrame(columns=["trade_sequence", "cumulative_return_pct", "series_label"])

    working = trade_frame.copy()
    working["entry_date"] = pd.to_datetime(working["entry_date"], errors="coerce")
    working["return_pct"] = pd.to_numeric(working["return_pct"], errors="coerce").fillna(0.0)
    working = working.sort_values(["symbol", "strategy_id", "entry_date"]).reset_index(drop=True)
    working["trade_sequence"] = working.groupby(["symbol", "strategy_id"]).cumcount() + 1
    working["cumulative_return_pct"] = (
        working.groupby(["symbol", "strategy_id"])["return_pct"]
        .transform(lambda series: ((1.0 + (series / 100.0)).cumprod() - 1.0) * 100.0)
    )
    working["series_label"] = working.apply(
        lambda row: f"{row.get('symbol_name') or row['symbol']} · {row['strategy_name']}",
        axis=1,
    )
    return working[["trade_sequence", "cumulative_return_pct", "series_label"]].copy()


def _numeric_row_value(row: pd.Series, key: str, default: float = 0.0) -> float:
    value = pd.to_numeric(pd.Series([row.get(key, default)]), errors="coerce").iloc[0]
    if pd.isna(value):
        return default
    return float(value)


def build_backtest_result_interpretation(row: pd.Series) -> str:
    trade_count = int(_numeric_row_value(row, "trade_count", 0.0))
    total_return = _numeric_row_value(row, "total_return_pct", 0.0)
    win_rate = _numeric_row_value(row, "win_rate_pct", 0.0)
    average_return = _numeric_row_value(row, "average_return_pct", 0.0)
    max_drawdown = _numeric_row_value(row, "max_drawdown_pct", 0.0)
    drawdown_abs = abs(max_drawdown)

    if trade_count == 0:
        return "완료된 거래가 없어 수익률보다 신호 발생 여부와 준비 데이터 상태를 먼저 확인해야 합니다."

    messages: list[str] = []
    if total_return > 0:
        if trade_count < 3:
            messages.append("총수익률은 플러스지만 거래 수가 적어 아직 신뢰도는 낮게 봐야 합니다.")
        elif win_rate < 50 and average_return > 0:
            messages.append("승률은 낮지만 평균 수익이 손실을 만회해 총수익률은 플러스입니다.")
        else:
            messages.append("총수익률이 플러스라 과거 구간에서는 전략이 유효하게 작동했습니다.")
    elif total_return < 0:
        messages.append("총수익률이 마이너스라 이 구간에서는 전략을 그대로 쓰기 어렵습니다.")
    else:
        messages.append("총수익률이 거의 0에 가까워 수수료와 슬리피지를 고려하면 우위가 약합니다.")

    if drawdown_abs >= 15:
        messages.append("최대낙폭이 커서 실제 운용 시 변동성 부담을 반드시 확인해야 합니다.")
    elif drawdown_abs >= 8:
        messages.append("최대낙폭이 중간 수준이라 손실 구간을 버틸 수 있는지 함께 봐야 합니다.")

    if trade_count < 5:
        messages.append("표본이 적으므로 더 긴 기간이나 다른 종목에서도 같은 결과가 나오는지 재검증이 필요합니다.")

    return " ".join(messages)


def _strategy_parameter_summary_from_row(row: pd.Series) -> str:
    if _history_text(row, "strategy_id").startswith("combination-"):
        recorded = read_combination_metadata(row.get("combination_settings_json"))
        if recorded.status != "recorded" or recorded.metadata is None:
            return recorded.message
        parts = []
        names = {spec.strategy_id: spec.strategy_name for spec in list_backtest_strategy_specs()}
        for strategy_id in recorded.metadata["component_strategy_ids"]:
            values = recorded.metadata["components"][strategy_id]["strategy_parameters"]
            labels = {item.key: item.label for item in list_backtest_parameter_definitions(strategy_id)} if strategy_id in names else {}
            text = ", ".join(f"{labels.get(key, key)} {value:g}" for key, value in values.items())
            parts.append(f"{names.get(strategy_id, strategy_id)}: {text or '매개변수 없음'}")
        return " · ".join(parts)
    explicit_summary = _history_text(row, "strategy_parameter_summary")
    if explicit_summary:
        return explicit_summary
    strategy_id = _history_text(row, "strategy_id")
    raw_parameters = _history_text(row, "strategy_parameters_json")
    if not strategy_id:
        return "저장 당시 설정 기록 없음"
    try:
        values = json.loads(raw_parameters) if raw_parameters else None
        summary = format_backtest_parameters(strategy_id, values)
    except (ValueError, TypeError, json.JSONDecodeError):
        return "저장 당시 설정 기록을 해석할 수 없음"
    prefix = "기본 전략 설정" if is_default_backtest_parameters(strategy_id, values) else "실험 설정"
    return f"{prefix}: {summary}"


def _combination_summary_from_row(row: pd.Series) -> str:
    raw_settings = _history_text(row, "combination_settings_json")
    recorded = read_combination_metadata(raw_settings)
    if recorded.status in {"malformed", "unsupported"}:
        return recorded.message
    explicit_summary = _history_text(row, "combination_summary")
    if explicit_summary:
        return explicit_summary
    if not raw_settings:
        return ""
    try:
        settings = recorded.metadata if recorded.status == "recorded" else json.loads(raw_settings)
        mode = settings.get("mode")
        weights = settings.get("weights")
        if mode not in COMBINATION_MODE_LABELS or not isinstance(weights, dict):
            return ""
        return BacktestCombinationSettings(
            mode=mode,
            weights={strategy_id: float(weight) for strategy_id, weight in weights.items()},
        ).summary()
    except (TypeError, ValueError, json.JSONDecodeError):
        return "저장 당시 조합 규칙을 해석할 수 없음"


def _render_combination_metadata_panel(summary_frame: pd.DataFrame) -> None:
    combinations = [row for _, row in summary_frame.iterrows() if _history_text(row, "strategy_id").startswith("combination-")]
    if not combinations:
        return
    st.markdown("#### 조합 실행 설정·출처")
    names = {spec.strategy_id: spec.strategy_name for spec in list_backtest_strategy_specs()}
    source_labels = {"indicator": "지표 원본", "signal": "저장 신호", "investor": "수급 원본", "price": "가격 원본"}
    for row in combinations:
        st.caption(f"{_history_text(row, 'symbol')} · {_strategy_parameter_summary_from_row(row)}")
        recorded = read_combination_metadata(row.get("combination_settings_json"))
        if recorded.status != "recorded" or recorded.metadata is None:
            continue
        for strategy_id in recorded.metadata["component_strategy_ids"]:
            component = recorded.metadata["components"][strategy_id]
            files = " · ".join(
                f"{source_labels[kind]}: {source['filename']}"
                for kind, source in component["input_sources"].items() if source["filename"] is not None
            )
            signal = "저장 신호 사용" if component["uses_saved_signal"] else "전략 계산 신호"
            st.caption(f"{names.get(strategy_id, strategy_id)} · {signal} · {files or '파일 출처 기록 없음'}")


def _render_results_panel(service: DashboardDataService, result_bundle: dict[str, object]) -> None:
    summary_frame = result_bundle.get("summary_frame")
    comparison_frame = result_bundle.get("comparison_frame")
    trade_frame = result_bundle.get("trade_frame")
    chart_frame = result_bundle.get("chart_frame")
    daily_equity_frame = result_bundle.get("daily_equity_frame")
    daily_equity_notice = result_bundle.get("daily_equity_notice")
    history_warnings = result_bundle.get("history_warnings")

    if isinstance(history_warnings, tuple):
        for message in history_warnings:
            st.warning(str(message))

    st.markdown("#### 전략 요약 카드")
    if isinstance(summary_frame, pd.DataFrame) and not summary_frame.empty:
        cards = []
        for _, row in summary_frame.head(6).iterrows():
            label = f"{row.get('symbol_name') or row.get('symbol')} · {row.get('strategy_name')}"
            interpretation = build_backtest_result_interpretation(row)
            parameter_summary = _strategy_parameter_summary_from_row(row)
            combination_summary = _combination_summary_from_row(row)
            cards.append(
                f"""
                <div class="backtest-result-card">
                  <strong>{escape(str(label))}</strong>
                  <div class="backtest-result-value">{escape(format_number(row.get('total_return_pct', 0.0)))}%</div>
                  <p>거래 {int(row.get('trade_count', 0))}건 · 승률 {escape(format_number(row.get('win_rate_pct', 0.0)))}% · 최대낙폭 {escape(format_number(row.get('max_drawdown_pct', 0.0)))}%</p>
                  <p>설정: {escape(parameter_summary)}</p>
                  {f'<p>조합 규칙: {escape(combination_summary)}</p>' if combination_summary else ''}
                  <p class="backtest-result-interpretation">{escape(interpretation)}</p>
                </div>
                """,
            )
        st.markdown(f'<div class="backtest-result-grid">{"".join(" ".join(card.splitlines()).strip() for card in cards)}</div>', unsafe_allow_html=True)
        card_columns = st.columns(min(len(summary_frame), 3) or 1, gap="small")
        for index, (_, row) in enumerate(summary_frame.iterrows()):
            column = card_columns[index % len(card_columns)]
            label = f"{row.get('symbol_name') or row.get('symbol')} · {row.get('strategy_name')}"
            value = f"{format_number(row.get('total_return_pct', 0.0))}%"
            delta = f"거래 {int(row.get('trade_count', 0))}건 / 승률 {format_number(row.get('win_rate_pct', 0.0))}%"
            column.metric(label, value, delta=delta)
    else:
        st.info("표시할 백테스트 결과가 아직 없습니다.")
        return

    _render_input_range_panel(summary_frame)
    _render_combination_metadata_panel(summary_frame)
    st.markdown("#### 전략 비교표")
    st.dataframe(format_frame_for_display(comparison_frame, service), width="stretch", hide_index=True)

    st.markdown("#### 거래 순서 누적 수익률")
    if isinstance(chart_frame, pd.DataFrame) and not chart_frame.empty:
        chart = (
            alt.Chart(chart_frame)
            .mark_line(point=True)
            .encode(
                x=alt.X("trade_sequence:Q", title="거래 순서"),
                y=alt.Y("cumulative_return_pct:Q", title="누적 수익률(%)"),
                color=alt.Color("series_label:N", title="전략"),
                tooltip=["series_label:N", "trade_sequence:Q", "cumulative_return_pct:Q"],
            )
            .properties(height=320)
        )
        st.altair_chart(chart, width="stretch")
    else:
        st.info("완료된 거래가 없어 누적 수익률 차트를 아직 그릴 수 없습니다.")

    st.markdown("#### 일별 평가금액")
    st.caption(
        f"가상 초기자금 {format_number(DEFAULT_MARK_TO_MARKET_INITIAL_EQUITY)}원 · "
        "신호 다음 거래일 종가 체결 · 수수료·세금·슬리피지 미반영"
    )
    if isinstance(daily_equity_frame, pd.DataFrame) and not daily_equity_frame.empty:
        start_date = pd.to_datetime(daily_equity_frame["date"], errors="coerce").min()
        end_date = pd.to_datetime(daily_equity_frame["date"], errors="coerce").max()
        if pd.notna(start_date) and pd.notna(end_date):
            st.caption(f"평가 기간: {start_date.date().isoformat()} ~ {end_date.date().isoformat()} · 종목·전략별 개별 평가")
        daily_equity_chart = (
            alt.Chart(daily_equity_frame)
            .mark_line()
            .encode(
                x=alt.X("date:T", title="거래일"),
                y=alt.Y("equity:Q", title="평가금액(원)"),
                color=alt.Color("series_label:N", title="전략"),
                tooltip=[
                    alt.Tooltip("date:T", title="거래일"),
                    alt.Tooltip("series_label:N", title="종목 · 전략"),
                    alt.Tooltip("equity:Q", title="평가금액(원)", format=",.0f"),
                    alt.Tooltip("equity_return_pct:Q", title="누적 수익률(%)", format=".2f"),
                    alt.Tooltip("position_state:N", title="상태"),
                ],
            )
            .properties(height=320)
        )
        st.altair_chart(daily_equity_chart, width="stretch")
    else:
        st.info(
            str(daily_equity_notice)
            if isinstance(daily_equity_notice, str) and daily_equity_notice
            else "평가할 일별 가격 데이터가 없어 일별 평가금액 차트를 아직 그릴 수 없습니다."
        )

    _render_portfolio_aggregation_panel(service, result_bundle)

    st.markdown("#### 거래 로그")
    if isinstance(trade_frame, pd.DataFrame) and not trade_frame.empty:
        trade_display = trade_frame[
            [
                column
                for column in (
                    "symbol",
                    "symbol_name",
                    "strategy_id",
                    "strategy_name",
                    "strategy_parameter_summary",
                    "combination_summary",
                    "entry_signal_date",
                    "entry_date",
                    "entry_price",
                    "exit_signal_date",
                    "exit_date",
                    "exit_price",
                    "return_pct",
                    "holding_days",
                    "exit_reason",
                )
                if column in trade_frame.columns
            ]
        ].copy()
        st.dataframe(format_frame_for_display(trade_display, service), width="stretch", hide_index=True)
    else:
        st.info("이번 실행에서 생성된 거래 로그가 없습니다.")


def _render_portfolio_aggregation_panel(service: DashboardDataService, result_bundle: dict[str, object]) -> None:
    st.markdown("#### 포트폴리오 집계")
    with st.container(border=True):
        _render_portfolio_aggregation_content(service, result_bundle)


def _render_portfolio_aggregation_content(service: DashboardDataService, result_bundle: dict[str, object]) -> None:
    summary_frame = result_bundle.get("portfolio_summary_frame")
    equity_frame = result_bundle.get("portfolio_equity_frame")
    constituent_frame = result_bundle.get("portfolio_constituent_frame")
    notices = result_bundle.get("portfolio_notices")

    if isinstance(notices, tuple):
        for notice in notices:
            st.info(str(notice))
    if not isinstance(summary_frame, pd.DataFrame) or summary_frame.empty:
        if isinstance(constituent_frame, pd.DataFrame) and not constituent_frame.empty:
            st.markdown("##### 제외 또는 미계산 사유")
            st.dataframe(
                _format_portfolio_constituent_frame(constituent_frame, service),
                width="stretch",
                hide_index=True,
            )
        if not isinstance(notices, tuple):
            st.info("포트폴리오는 종목을 두 개 이상 선택한 이번 세션 실행 결과에서 계산합니다.")
        return
    if not isinstance(equity_frame, pd.DataFrame) or equity_frame.empty:
        st.info("포트폴리오 평가금액을 계산할 공통 거래일이 없습니다.")
        return

    strategy_ids = summary_frame["strategy_id"].astype(str).tolist()
    if st.session_state.get(BACKTEST_PORTFOLIO_STRATEGY_KEY) not in strategy_ids:
        st.session_state.pop(BACKTEST_PORTFOLIO_STRATEGY_KEY, None)
    strategy_labels = {
        str(row["strategy_id"]): str(row.get("strategy_name") or row["strategy_id"])
        for _, row in summary_frame.iterrows()
    }
    selected_strategy_id = st.selectbox(
        "포트폴리오 집계 대상 전략",
        options=strategy_ids,
        format_func=lambda strategy_id: strategy_labels[strategy_id],
        key=BACKTEST_PORTFOLIO_STRATEGY_KEY,
    )
    portfolio_summary = summary_frame[summary_frame["strategy_id"].astype(str) == selected_strategy_id].iloc[0]
    portfolio_equity = equity_frame[equity_frame["strategy_id"].astype(str) == selected_strategy_id].copy()
    portfolio_constituents = (
        constituent_frame[constituent_frame["strategy_id"].astype(str) == selected_strategy_id].copy()
        if isinstance(constituent_frame, pd.DataFrame) and "strategy_id" in constituent_frame.columns
        else pd.DataFrame()
    )

    st.caption(
        f"{PORTFOLIO_WEIGHTING_METHOD} · {PORTFOLIO_REBALANCING_METHOD} · {PORTFOLIO_DATE_POLICY} · "
        "첫 공통 거래일에 종목별 평가액을 같은 초기자금 기준으로 다시 맞춘 비교 결과입니다."
    )
    metrics = st.columns(3, gap="small")
    metrics[0].metric("포트폴리오 수익률", f"{format_number(portfolio_summary.get('total_return_pct', 0.0))}%")
    metrics[1].metric("포함 종목", f"{int(portfolio_summary.get('included_symbol_count', 0))}개")
    metrics[2].metric("제외 종목", f"{int(portfolio_summary.get('excluded_symbol_count', 0))}개")

    portfolio_chart = (
        alt.Chart(portfolio_equity)
        .mark_line(point=True)
        .encode(
            x=alt.X("date:T", title="거래일"),
            y=alt.Y("equity:Q", title="포트폴리오 평가금액(원)"),
            tooltip=[
                alt.Tooltip("date:T", title="거래일"),
                alt.Tooltip("equity:Q", title="평가금액(원)", format=",.0f"),
                alt.Tooltip("equity_return_pct:Q", title="누적 수익률(%)", format=".2f"),
                alt.Tooltip("constituent_count:Q", title="포함 종목 수"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(portfolio_chart, width="stretch")

    st.markdown("##### 종목별 비중과 수익 기여도")
    if portfolio_constituents.empty:
        st.info("포트폴리오에 포함·제외된 종목 정보를 찾을 수 없습니다.")
        return
    st.dataframe(
        _format_portfolio_constituent_frame(portfolio_constituents, service),
        width="stretch",
        hide_index=True,
    )
    unavailable_constituents = (
        constituent_frame[
            ~constituent_frame["strategy_id"].astype(str).isin(summary_frame["strategy_id"].astype(str))
        ].copy()
        if isinstance(constituent_frame, pd.DataFrame) and "strategy_id" in constituent_frame.columns
        else pd.DataFrame()
    )
    if not unavailable_constituents.empty:
        st.markdown("##### 계산하지 않은 전략의 제외 사유")
        st.dataframe(
            _format_portfolio_constituent_frame(unavailable_constituents, service),
            width="stretch",
            hide_index=True,
        )


def _format_portfolio_constituent_frame(frame: pd.DataFrame, service: DashboardDataService) -> pd.DataFrame:
    display_columns = [
        "strategy_name",
        "symbol",
        "symbol_name",
        "status",
        "reason",
        "weight_pct",
        "constituent_return_pct",
        "contribution_pct_point",
        "start_equity",
        "end_equity",
    ]
    source = frame[[column for column in display_columns if column in frame.columns]].copy()
    display = format_frame_for_display(source, service)
    for column in ("weight_pct", "constituent_return_pct", "contribution_pct_point"):
        if column in source.columns:
            display[column] = source[column].map(
                lambda value: "-" if pd.isna(value) else f"{format_number(value)}%"
            )
    for column in ("start_equity", "end_equity"):
        if column in source.columns:
            display[column] = source[column].map(
                lambda value: "-" if pd.isna(value) else f"{format_number(value)}원"
            )
    return display.rename(
        columns={
            "strategy_name": "전략",
            "symbol": "종목코드",
            "symbol_name": "종목명",
            "status": "집계 상태",
            "reason": "포함·제외 사유",
            "weight_pct": "비중",
            "constituent_return_pct": "종목 수익률",
            "contribution_pct_point": "수익 기여도",
            "start_equity": "배정 초기자금",
            "end_equity": "배정 최종금액",
        }
    )


def _load_backtest_inputs(service: DashboardDataService, symbol: str) -> LoadedBacktestInputs:
    return LoadedBacktestInputs(
        symbol=symbol,
        indicator=_load_latest_dataset(service, DAILY_PRICES_INDICATORS, symbol, root=service.processed_root),
        investor=_load_latest_dataset(service, INVESTOR_DAILY, symbol, root=service.raw_root),
        price=_load_latest_dataset(service, "daily_prices", symbol, root=service.raw_root),
        golden_cross_signal=_load_latest_dataset(service, GOLDEN_CROSS_SIGNALS, symbol, root=service.processed_root),
    )


def _load_latest_dataset(
    service: DashboardDataService,
    dataset: str,
    symbol: str,
    *,
    root: Path,
) -> LoadedDataset:
    storage = service.get_dataset_storage()
    filename = None
    if storage is not None:
        filename = storage.latest_filename(dataset, symbol)
    else:
        dataset_dir = root / dataset
        if dataset_dir.exists():
            matches = sorted(dataset_dir.glob(f"{symbol}_*.csv"), key=lambda item: item.stat().st_mtime, reverse=True)
            if matches:
                filename = matches[0].name

    if filename is None:
        return LoadedDataset(dataset=dataset, filename=None, frame=None)

    try:
        frame = storage.load(dataset, filename) if storage is not None else pd.read_csv(root / dataset / filename)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        frame = None
    return LoadedDataset(dataset=dataset, filename=filename, frame=frame)


def set_action_message(message: str, message_type: str) -> None:
    st.session_state.action_message = message
    st.session_state.action_message_type = message_type
