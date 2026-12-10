# SCORING_RECALCULATION

## Где теперь пересчитываются очки

Единая точка пересчёта очков находится в:

`app/services/scoring_recalculation_service.py`

Сервис использует существующую функцию:

`app.models.scoring.calculate_points`

## Правила начисления очков

- Точный обычный счёт - 10 очков.
- Точный крупный счёт - 11 очков.
- Точная разница обычного счёта - 7 очков.
- Точная разница крупного счёта - 8 очков.
- Ошибка в разнице на 1 гол - 5 очков.
- Угадан исход - 3 очка.
- Не угадано ничего - 0 очков.

Крупный счёт определяется по фактической разнице голов: `abs(home_score - away_score) >= 3`.

Бонус `+1` за крупный счёт применяется только для точного счёта и точной разницы. Он не применяется для ошибки в разнице на 1 гол или простого исхода.

## Какие функции использовать

- `recalc_match_points(match_id, tournament_id=None)` - пересчитать прогнозы одного матча.
- `recalc_tournament_points(tournament_id)` - пересчитать завершённые матчи, у которых есть прогнозы выбранного турнира.
- `recalc_all_points()` - пересчитать все прогнозы всех завершённых матчей.

В admin-обработчиках можно передавать текущие `conn` и `cur`:

`recalc_match_points(match_id, tournament_id=tournament_id, conn=conn, cur=cur)`

Это сохраняет прежнюю транзакционность: изменение результата матча и пересчёт очков коммитятся или откатываются вместе.

## Чего больше нельзя делать напрямую в routes

- Не импортировать `calculate_points` в routes для массового пересчёта.
- Не писать циклы `SELECT predictions -> calculate_points -> UPDATE predictions.points` в routes.
- Не обнулять и пересчитывать `predictions.points` вручную в admin-ветках.
- Не добавлять новые варианты пересчёта без функции в `scoring_recalculation_service.py`.

## Категории статистики

- `exact_scores`: `points >= 10`.
- `exact_diffs`: `points BETWEEN 7 AND 8`.
- `close_misses`: `points = 5`.
- `outcomes`: `points = 3`.

## Совместимость

Неиспользуемый слой `app/services/point_service.py` удалён; вызывающий код использует `app/services/scoring_recalculation_service.py` напрямую.
