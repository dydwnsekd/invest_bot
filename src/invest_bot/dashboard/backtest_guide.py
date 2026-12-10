"""Read-only strategy explanations and default comparison examples.

No UI, storage or operational work belongs here. Numeric experiment settings
are resolved afresh from the existing parameter and combination contracts.
"""
from __future__ import annotations

from dataclasses import dataclass

from invest_bot.backtest.combination import (
    COMBINATION_MODE_AND, COMBINATION_MODE_OR, COMBINATION_MODE_WEIGHTED,
    resolve_backtest_combination_settings,
)
from invest_bot.backtest.parameters import default_backtest_parameters, resolve_backtest_parameters
from invest_bot.backtest.strategy_registry import get_backtest_strategy_spec


@dataclass(frozen=True, slots=True)
class BacktestPreset:
    preset_id: str
    title: str
    purpose: str
    strategy_ids: tuple[str, ...]
    mode: str = COMBINATION_MODE_AND
    notes: tuple[str, ...] = ()


PRESETS = (
    BacktestPreset("golden-single", "기본 골든크로스 단독", "기존 골든크로스의 기본 실험값을 확인합니다.", ("golden-cross",)),
    BacktestPreset(
        "golden-trend-compare", "골든크로스 추세 조건 전후 비교",
        "같은 종목·기간에서 추세 조건 추가 전후의 단일 결과 두 개를 먼저 비교합니다.",
        ("golden-cross", "golden-cross-trend"),
        notes=("기본 AND 조합은 별도 결과입니다. 상관이 높은 두 전략의 AND가 독립 신호 추가를 뜻하지는 않습니다.",
               "기존 골든크로스의 저장 이동평균·신호와 새 전략의 종가 재계산은 준비 구간이 다를 수 있습니다. 입력 기간·준비 구간을 맞춰 확인하세요.",
               "신호 빈도나 수익 우위를 미리 단정하지 않습니다."),
    ),
    BacktestPreset("momentum-trend-and", "모멘텀 + 추세필터 AND", "모멘텀과 장기 추세의 방향 합의를 비교합니다.",
                   ("momentum", "trend-filter")),
    BacktestPreset("momentum-trend-or", "모멘텀 + 추세필터 OR", "같은 두 전략을 다른 결합 규칙으로 비교합니다.",
                   ("momentum", "trend-filter"), COMBINATION_MODE_OR),
    BacktestPreset("momentum-rsi-weighted", "모멘텀 + RSI 동일투표", "추세 모멘텀과 RSI를 동일한 투표 가중치로 비교합니다.",
                   ("momentum", "rsi"), COMBINATION_MODE_WEIGHTED),
)


def get_preset(preset_id: str) -> BacktestPreset:
    for preset in PRESETS:
        if preset.preset_id == preset_id:
            return preset
    raise ValueError("알 수 없는 비교 프리셋입니다.")


def resolve_preset_settings(preset: BacktestPreset) -> tuple[dict[str, dict[str, float]], str, dict[str, float]]:
    """Validate a complete fresh payload before a caller changes session state."""
    ids = preset.strategy_ids
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("프리셋에는 중복 없이 전략을 선택해야 합니다.")
    for strategy_id in ids:
        try:
            get_backtest_strategy_spec(strategy_id)
        except KeyError as error:
            raise ValueError(f"등록되지 않은 전략입니다: {strategy_id}") from error
    parameters = {strategy_id: resolve_backtest_parameters(strategy_id, default_backtest_parameters(strategy_id))
                  for strategy_id in ids}
    weights = {strategy_id: 1.0 for strategy_id in ids}
    if len(ids) == 1:
        if preset.mode != COMBINATION_MODE_AND:
            raise ValueError("단독 프리셋의 조합 설정은 AND로 정리합니다.")
        return parameters, COMBINATION_MODE_AND, weights
    combination = resolve_backtest_combination_settings(list(ids), preset.mode, weights)
    return parameters, combination.mode, dict(combination.weights)


@dataclass(frozen=True, slots=True)
class StrategyGuide:
    buy: str
    sell: str
    preparation: str
    caution: str = ""


def strategy_guide(strategy_id: str) -> StrategyGuide:
    get_backtest_strategy_spec(strategy_id)
    values = resolve_backtest_parameters(strategy_id, default_backtest_parameters(strategy_id))
    if strategy_id in {"golden-cross", "golden-cross-trend"}:
        short, long = values["short_window"], values["long_window"]
        buy = f"이전 관측의 {short:g}일선이 {long:g}일선 미만이고 현재는 초과하는 엄격한 상향 교차. 같으면 교차가 아닙니다."
        sell = f"이전 관측의 {short:g}일선이 {long:g}일선 초과이고 현재는 미만인 엄격한 하향 교차."
        if strategy_id == "golden-cross-trend":
            trend = values["trend_window"]
            return StrategyGuide(
                buy + f" 신규 매수는 유효한 양수 종가가 {trend:g}일선보다 높을 때만 허용합니다.",
                sell + " 매도는 추세선 조건으로 제한하지 않습니다.",
                f"입력 종가로 {short:g}/{long:g}/{trend:g}일선을 다시 계산합니다. 추세선은 {trend:g}거래관측이 필요하며 달력일 수와 다릅니다. 준비 전 신규 매수는 보류합니다.",
                "기존 골든크로스와 입력 기간·이동평균 준비 구간을 함께 확인하세요.",
            )
        return StrategyGuide(
            buy, sell,
            f"거래일·종가·{short:g}/{long:g}일선과 이전 관측이 필요합니다. 기본값은 저장 이동평균·정합성을 대조한 저장 신호를 사용할 수 있습니다.",
            "다른 기간은 해당 저장 이동평균을 사용하거나 없으면 종가에서 계산합니다. 준비 구간과 기준일도 확인하세요.",
        )
    if strategy_id == "rsi":
        return StrategyGuide(f"RSI가 {values['buy_threshold']:g} 이하일 때.", f"RSI가 {values['sell_threshold']:g} 이상일 때.",
                             "거래일·종가·RSI 14 저장 지표가 필요합니다. 지표가 없으면 준비 상태를 먼저 확인하세요.")
    if strategy_id == "trend-filter":
        return StrategyGuide("종가가 60일선보다 높고 이전 관측 종가보다도 높을 때.",
                             "종가가 60일선보다 낮고 이전 관측 종가보다도 낮을 때.",
                             "종가·이전 종가·60일선이 필요합니다. 60일선을 만들려면 60거래관측이 필요하며 달력일 수와 다릅니다.",
                             "두 조건이 엇갈리거나 같으면 관망합니다. 현재 조절 가능한 실험값은 없습니다.")
    if strategy_id == "momentum":
        return StrategyGuide(f"모멘텀이 {values['buy_above']:g}% 이상일 때.", f"모멘텀이 {values['sell_below']:g}% 이하일 때.",
                             "거래일·종가·20일 모멘텀이 필요합니다. 현재 종가와 20거래관측 전 종가의 변화율이며 달력일 수가 아닙니다.")
    if strategy_id in {"mean-reversion", "disparity"}:
        mean = default_backtest_parameters("mean-reversion")
        disparity = default_backtest_parameters("disparity")
        equivalent = mean["buy_ratio"] == disparity["buy_below"] / 100 and mean["sell_ratio"] == disparity["sell_above"] / 100
        caution = ("현재 기본값에서는 평균회귀와 이격도가 같은 비율 경계를 사용해 유효한 같은 자료의 신호가 같습니다. 독립 신호 두 개로 해석하지 마세요."
                   if equivalent else "평균회귀는 비율, 이격도는 비율×100을 사용합니다. 현재 기본값의 경계를 비교하세요.")
        if strategy_id == "mean-reversion":
            return StrategyGuide(f"종가/20일선 비율이 {values['buy_ratio']:g} 이하일 때.",
                                 f"종가/20일선 비율이 {values['sell_ratio']:g} 이상일 때.",
                                 "거래일·종가·유효한 20일선이 필요합니다. 0인 기준선은 계산에 사용할 수 없습니다.", caution)
        return StrategyGuide(f"(종가/20일선)×100 이격도가 {values['buy_below']:g} 이하일 때.",
                             f"같은 이격도가 {values['sell_above']:g} 이상일 때.",
                             "거래일·종가·유효한 20일선이 필요합니다. 0인 기준선은 계산에 사용할 수 없습니다.", caution)
    if strategy_id == "investor-flow-custom":
        return StrategyGuide("외국인·기관 순매수 수량이 모두 양수이고 종가가 20일선보다 높을 때.",
                             "두 순매수 수량이 모두 음수이고 종가가 20일선보다 낮을 때.",
                             "거래일·종가·20일선과 같은 거래일에 맞춘 외국인·기관 순매수 수량 자료가 필요합니다.",
                             "0 또는 방향 혼합은 관망입니다. 수급 누락·날짜 불일치를 0으로 채우지 않습니다. 현재 조절 가능한 실험값은 없습니다.")
    raise ValueError(f"설명되지 않은 전략입니다: {strategy_id}")
