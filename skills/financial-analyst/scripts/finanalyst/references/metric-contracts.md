# Контракты метрик

Для каждой метрики: зерно, числитель, знаменатель, период, краевой случай и источник.
Если реализация расходится с таблицей, правится реализация, а не таблица.

| Метрика | Зерно | Числитель | Знаменатель | Краевой случай | Источник |
|---|---|---|---|---|---|
| `accounts` | тип продукта | число уникальных `account_id` | — | пустая таблица → ошибка данных (код 2); сумма по продуктам сходится с итогом | portfolio.accounts |
| `total_balance` | тип продукта | сумма остатков | — | все `null` → `null` | portfolio.balance |
| `par30_pct` | тип продукта | баланс с `dpd ≥ 30` | общий баланс | баланс = 0 → `null` | portfolio.dpd, balance |
| `par60_pct` | тип продукта | баланс с `dpd ≥ 60` | общий баланс | баланс = 0 → `null` | portfolio.dpd, balance |
| `par90_pct` | тип продукта | баланс с `dpd ≥ 90` | общий баланс | баланс = 0 → `null` | portfolio.dpd, balance |
| `top10_clients_share_pct` | портфель | баланс топ-10 клиентов | баланс всех клиентов | < 10 клиентов → по факту | portfolio.clients, balance |
| `reached_i` | этап воронки | заявки с максимальным этапом ≥ i | — | нет заявок → `null` | funnel_events.application_id |
| `from_start_pct` | этап воронки | `reached_i` | `reached_1` | `reached_1 = 0` → `null` | funnel_events |
| `stage_pct` | этап воронки | `reached_i` | `reached_{i-1}` | предыдущий = 0 → `null` | funnel_events |
| `tat_median_p50_days` | переход воронки | медиана `event_date_{i+1} - event_date_i` (сут.) | — | только смежные переходы (Δ ранга этапа = 1); переход с пропущенным этапом — в `skipped_transitions` и в SLA не входит | funnel_events |
| `tat_p90_days` | переход воронки | 90-й перцентиль `event_date_{i+1} - event_date_i` | — | нет завершённых смежных переходов → `null` | funnel_events |
| `sla_compliance_pct` | переход воронки | смежные переходы с `tat_days ≤ sla_threshold` | все смежные переходы этапа | переходов = 0 → `null` | funnel_events |
| `aging_median_days` | этап воронки | медиана `reference_date - last_event_date` | — | нет зависших заявок → 0 | funnel_events, sales |
| `km_retention_pct` | этап воронки | $\prod_{k < i} (1 - \text{hazard}_k) \times 100$ | — | `at_risk = 0` → `hazard = 0` | funnel_events |
| `revenue` | период × продукт | проценты + комиссии + премии | — | нет колонки → 0 с пометкой | finance |
| `gross_margin` | период × продукт | выручка - фондирование - резервы | — | — | finance |
| `margin_pct` | период × продукт | валовая маржа | выручка | выручка = 0 → `null` | finance |
| `nim_pct` | портфель | (проценты − фондирование) / число месяцев × 12 | сумма остатков снимка портфеля | баланс = 0 → `null`; знаменатель — снимок, не средние активы за период | finance, portfolio |
| `active_clients` | портфель | уникальные `client_id` | — | нет данных → `null` | portfolio.clients |
| `new_clients` | портфель | клиенты с `registration_date` внутри периода **и счётом в portfolio** | — | нет колонки даты → `null`, а не 0 | portfolio.clients |
| `arpu` | клиент × месяц | выручка | активные клиенты × месяцы | клиентов = 0 → `null` | finance, portfolio |
| `cac` | клиент | расходы на привлечение | новые клиенты за период, иначе активные | нет `marketing_cost` → `null` | finance |
| `ltv_gross` | клиент | ARPU × маржа × срок жизни | — | нет ARPU → `null` | расчёт |
| `ltv_cac` | клиент | LTV_gross | CAC | CAC = 0 → `null` | расчёт |
| `payback_months` | клиент | CAC | ARPU × маржа | маржа = 0 → `null` | расчёт |
| `change_pct` | период | значение_t - значение_{t-1} | значение_{t-1} | предыдущее = 0 или `null` → `null` | ряд |
| `yoy_pct` | период | значение t против значения год назад по календарю | значение год назад | нет даты год назад → `null` | ряд |
| `seasonal_index` | месяц / квартал | медиана отклонения от центрированного тренда | среднее индексов по циклу | $< 2P$ точек → не строится; при $y_t \le 0$ — аддитивный | ряд |
| `strength_seasonal` | ряд | $1 - \text{Var}(R_t) / \text{Var}(S_t + R_t)$ | — | $< 2P$ точек → `0.0`; ограничивается в $[0; 1]$ | ряд |
| `z_score` | серия | робастный Z: MAD при n < 50, обычный при n ≥ 50 | — | n < 3 → `null`; MAD = 0 → Z по σ; константа → Z = 0 | отчёт |
| `mae` | ряд | среднее абсолютной ошибки | — | < 3 периодов → прогноза нет | бэктест |
| `smape_pct` | ряд | $2 \cdot |\text{факт} - \text{прогноз}|$ | $|\text{факт}| + |\text{прогноз}|$ | оба = 0 → точка исключается; нет валидных точек → `null` | бэктест |
| `mase` | ряд | `mae` на бэктесте | средняя абсолютная разность $|\Delta y_t|$ на обучении | константный ряд → `null` | бэктест |
| `mape_pct` | ряд | средняя относительная ошибка | — | любой факт $\le 10^{-6}$ → `null` (используйте `smape_pct`) | бэктест |
| `pvm_volume_effect` | продукт | $(Q_1 - Q_0) \cdot s_{i,0} \cdot \bar{R}_0$ | — | $Q_0 \le 0$ или $Q_1 \le 0$ → `null` | finance, sales |
| `pvm_mix_effect` | продукт | $Q_1 \cdot (s_{i,1} - s_{i,0}) \cdot (R_{i,0} - \bar{R}_0)$ | — | $Q_0 \le 0$ или $Q_1 \le 0$ → `null` | finance, sales |
| `pvm_rate_effect` | продукт | $Q_{i,0} \cdot (R_{i,1} - R_{i,0})$ | — | $Q_{i,0} = 0$ → $R_{i,0} = R_{i,1}$ | finance, sales |
| `within_risk_effect_pp` | продукт | $0.5 \cdot (w_{i,0} + w_{i,1}) \cdot (r_{i,1} - r_{i,0})$ | — | баланс = 0 → `null` | portfolio |
| `structural_mix_effect_pp` | продукт | $0.5 \cdot (r_{i,0} + r_{i,1}) \cdot (w_{i,1} - w_{i,0})$ | — | баланс = 0 → `null` | portfolio |
| `granger_p_fdr` | пара индикаторов | F-тест Грейнджера; p-value минимума по лагам умножается на число лагов, затем Бенджамини — Хохберг по парам | — | $T < 8$ или $\sigma = 0$ → `null` | macro_survey |
| `ab_srm_p_value` | эксперимент | $\chi^2$ отклонения фактического сплита от целевого | — | $p < 0.001$ → блокировка выводов (`invalid_srm_detected`) | эксперимент |
| `ab_absolute_effect` | единица `client_id` | среднее (или ratio) в `treatment` минус `control` | — | $< 2$ клиентов в группе → `null`; клиент в обеих группах → результат недействителен | эксперимент |
| `assignment_overlap_clients` | эксперимент | число клиентов, попавших в обе группы | — | $> 0$ → `invalid_assignment_overlap`, такие единицы исключены | эксперимент |
| `did_att_effect` | панель (регион × период) | коэффициент при `Treat × Post` (OLS с HC1 SE) | — | нет вариации до/после → `null` | панель |
| `rfm_segment` | клиент (`client_id`) | правило по квантилям $R, F, M$ и `max_dpd` | — | `max_dpd > 0` → всегда `Просроченные (DPD > 0)` | clients, portfolio, sales |
| `bridge_balance_delta` | корзина клиентов | $\sum (B_{i,1} - B_{i,0})$ внутри корзины (`New`, `Churned`, `Expansion`, `Contraction`, `Flat`) | — | сумма пяти корзин равна $\Delta \text{Total}$; у `Flat` дельта 0 | portfolio (2 среза) |
|| `net_dollar_retention_pct` | портфель (2 среза) | баланс удержанных клиентов (`both`) в целевом срезе | общий баланс базового среза | $B_0 = 0$ → `null`, не 0 | portfolio (2 среза) ||
|| `migration_matrix_pct` | клиент × бакет | доля клиентов (баланса) в целевом бакете | клиенты (баланс) в базовом бакете | базовый бакет пуст → `null` | portfolio (2 среза) ||
|| `vintage_balance` | винтаж (YYYY-MM) | сумма балансов счетов винтажа | — | нет счетов винтажа → `null` | portfolio ||
|| `vintage_par30_pct` | винтаж | баланс с `dpd ≥ 30` | баланс винтажа | баланс = 0 → `null` | portfolio.dpd, balance ||
|| `vintage_par60_pct` | винтаж | баланс с `dpd ≥ 60` | баланс винтажа | баланс = 0 → `null` | portfolio.dpd, balance ||
|| `vintage_par90_pct` | винтаж | баланс с `dpd ≥ 90` | баланс винтажа | баланс = 0 → `null` | portfolio.dpd, balance ||
|| `vintage_active_rate_pct` | винтаж | активные счета (balance > 0, не закрыты) | все счета винтажа | счетов нет → `null` | portfolio ||

| `frequency` | полис | число случаев (claim_id > 0 или claim_amount > 0) | число полисов | нет полисов → `null`; нет claim_amount → `null` | insurance_policies, insurance_claims |
| `severity` | случай | сумма claim_amount | число случаев | случаев = 0 → `null` | insurance_claims |
| `reserve_coverage` | полис | сумма reserve_amount | сумма claim_amount | claim_amount = 0 → `null`; нет reserve_amount → `null` | insurance_policies |
| `volatility` | период | std(period_return) × √periods_per_year | — | периодов < 2 → `null` | pension_portfolio |
| `tracking_error` | период | std(period_return - benchmark_return) × √periods_per_year | — | периодов < 2 → `null` | pension_portfolio, benchmark_return |
| `allocation_drift` | класс актива | max |share_t - share_0| | — | периодов < 2 → `null`; классов нет → `null` | pension_portfolio |

`nim_pct` — годовая ставка: поток за месяцы выгрузки приводится к месяцу и
умножается на 12, иначе выручка за 6 месяцев делится на остаток одного дня.

> Строки `pvm_*`, `within_risk_effect_pp`, `structural_mix_effect_pp`, `granger_p_fdr`,\
> `ab_srm_p_value`, `ab_absolute_effect`, `did_att_effect`, `rfm_segment`, `smape_pct`,\
> `mase` реализованы в версии 2.1.0 модулями `drivers`, `experiments`, `segmentation`\
> и `forecast`; вызываются флагами `--drivers`, `--ab-test`, `--segment` и\
> `--forecast-model`.\
> \
> Строки `migration_matrix_pct`, `vintage_balance`, `vintage_par30_pct`,\
> `vintage_par60_pct`, `vintage_par90_pct`, `vintage_active_rate_pct`\
> реализованы в версии 2.1.6 модулем `migration`; вызываются флагами `--migration`\
> и `--vintage`.

## Правила

1. **Зерно фиксировано.** Нельзя смешивать строку продукта и строку `ALL`:
   итог исключается из сумм, если в том же периоде есть детализация,
   а число исключённых строк фиксируется в `excluded_total_rows`.
2. **Знаменатель нулевой → `null` и причина.** Не 0, не `NaN`, не «-» без объяснения.
3. **Период — календарный месяц.** Квартал приводится к первому месяцу квартала
   с типом `Q`; смешивать типы в одном ряду нельзя. В длинных таблицах
   `normalize_periods` даёт три колонки: `period_ym` (месячный бакет `YYYY-MM`),
   `period_full` (период в зерне исходных данных, `YYYY-MM-DD` для дневной
   детализации) и `period_type`. Агрегация P&L идёт по `period_ym`, зерно
   проверки уникальности — по `period_full`, поэтому дневные строки одного
   месяца не считаются дублями.
4. **Валюта.** Метрики в разных валютах не агрегируются. Если в портфеле
   несколько валют, сначала пересчёт по курсу с датой, потом агрегат.
5. **Округление.** Хранить значение без округления, округлять при выводе:
   деньги — 2 знака, проценты — 2, коэффициенты — 2.
6. **Обезличивание не меняет суммы.** Псевдонимизация (`--pii-mode=redact`)
   применяется только к ключам (`client_id`, `account_id`, `application_id`)
   и удаляет текстовые колонки ПДн; числовые финансовые поля не зашумляются и не биннингуются.

## Проверка контракта

```python
assert par30 >= par60 >= par90
assert 0 <= from_start_pct <= 100
assert from_start_pct.is_monotonic_decreasing
assert ltv_cac is None or ltv_cac > 0
assert 0.0 <= strength_seasonal <= 1.0
assert abs(sum(pvm["effects"].values()) - pvm["total_delta"]) < 0.01
assert abs((par_shift["within_risk_effect_pp"] + par_shift["structural_mix_effect_pp"]) - par_shift["delta_par_pp"]) < 0.01
assert abs(bridge_df["balance_delta"].sum() - bridge_report["balance_delta"]) < 0.01
```

Если проверка падает, это дефект данных или реализации. Отчёт с такими числами
не отдаётся.
