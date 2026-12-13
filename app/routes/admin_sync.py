import logging
from flask import Blueprint, flash, jsonify, redirect, request, url_for

from app.routes.admin_common import admin_required
from app.services.sync_history_service import get_sync_health


admin_sync_bp = Blueprint("admin_sync", __name__, url_prefix="/admin")
logger = logging.getLogger(__name__)


def _ajaxy(data, status_code=200):
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if is_ajax:
        return jsonify(data), status_code
    return None


def handle_manual_sync_update():
    from app.services.match_service import run_sync_with_lock

    try:
        sync_result = run_sync_with_lock()
        logger.info("admin sync summary: %s", sync_result)
        status = sync_result.get("status") if isinstance(sync_result, dict) else None

        if status == "completed":
            sync_summary = (sync_result.get("sync") or {})
            inserted = sync_summary.get("matches_inserted", 0)
            updated = sync_summary.get("matches_updated", 0)
            errors = sync_summary.get("errors", [])
            scoring = (sync_result.get("scoring") or {})
            recalc = scoring.get("predictions_recalculated", 0)

            ajax_resp = _ajaxy({
                "ok": True,
                "inserted": inserted,
                "updated": updated,
                "recalculated": recalc,
            })
            if ajax_resp:
                return ajax_resp

            if errors:
                flash(
                    "Обновление с ошибками: +{ins} обновлено {upd}, пересчитано {rec} прогнозов. Ошибки: {err}".format(
                        ins=inserted, upd=updated, rec=recalc, err=errors[0],
                    ),
                    "warning",
                )
            else:
                flash(
                    "Матчи и очки обновлены: +{ins} обновлено {upd}, пересчитано {rec}".format(
                        ins=inserted, upd=updated, rec=recalc,
                    ),
                    "success",
                )
        elif status == "scoring_failed":
            sync_summary = (sync_result.get("sync") or {})
            inserted = sync_summary.get("matches_inserted", 0)
            updated = sync_summary.get("matches_updated", 0)

            ajax_resp = _ajaxy({
                "ok": True,
                "warning": "scoring_failed",
                "inserted": inserted,
                "updated": updated,
            })
            if ajax_resp:
                return ajax_resp

            flash(
                "Матчи обновлены (+{ins} +{upd}), но пересчёт очков не удался. "
                "Запустите пересчёт вручную.".format(ins=inserted, upd=updated),
                "warning",
            )
        elif status in ("skipped_already_running", "lock_error"):
            msg = "Синхронизация уже выполняется. Повторите позже."

            ajax_resp = _ajaxy({"ok": False, "message": msg}, 423)
            if ajax_resp:
                return ajax_resp

            flash(msg, "warning")
        else:
            flash("Обновление не выполнено (статус: {status})".format(
                status=status or "unknown",
            ), "error")
    except Exception:
        logger.exception("Manual sync update failed")

        ajax_resp = _ajaxy({"ok": False, "message": "Ошибка синхронизации"}, 500)
        if ajax_resp:
            return ajax_resp

        flash("Ошибка обновления: повторите попытку позже", "error")

    return redirect(url_for("admin.admin"))


@admin_sync_bp.route("/sync-health", methods=["GET"])
@admin_required
def sync_health():
    return jsonify(get_sync_health())
