from datetime import datetime, timezone


ORDER_STAGES = ("pending", "processing", "completed")
ORDER_STATUSES = (*ORDER_STAGES, "failed")
STATUS_LABELS = {
    "pending": "Đang chờ",
    "processing": "Đang xử lý",
    "completed": "Hoàn thành",
    "failed": "Thất bại",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def calculate_total(items: list[dict]) -> float:
    return round(sum(item["quantity"] * item["unit_price"] for item in items), 2)


def summarize_orders(orders: list[dict], period: str = "day") -> dict:
    if period not in ("day", "month", "year"):
        raise ValueError(f"Kỳ thống kê không hợp lệ: {period}")

    statuses = {status: 0 for status in ORDER_STATUSES}
    buckets = {}
    total_value = 0.0
    income = 0.0

    for order in orders:
        status = order.get("status")
        if status in statuses:
            statuses[status] += 1

        amount = float(order.get("total", 0) or 0)
        total_value += amount
        if status == "completed":
            income += amount

        try:
            created_at = datetime.fromisoformat(str(order["created_at"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue

        if period == "day":
            key = created_at.strftime("%Y-%m-%d")
        elif period == "month":
            key = created_at.strftime("%Y-%m")
        else:
            key = created_at.strftime("%Y")

        bucket = buckets.setdefault(key, {"orders": 0, "completed_orders": 0, "income": 0.0})
        bucket["orders"] += 1
        if status == "completed":
            bucket["completed_orders"] += 1
            bucket["income"] += amount

    periods = [
        {"period": key, **values, "income": round(values["income"], 2)}
        for key, values in sorted(buckets.items(), reverse=True)
    ]
    return {
        "total": len(orders),
        "total_value": round(total_value, 2),
        "income": round(income, 2),
        "by_status": statuses,
        "periods": periods,
    }


def advance_order(order: dict, status: str) -> dict:
    if status not in ORDER_STATUSES:
        raise ValueError(f"Trạng thái không hợp lệ: {status}")
    current = order["status"]
    transitions = {
        "pending": {"processing", "failed"},
        "processing": {"completed", "failed"},
        "completed": set(),
        "failed": set(),
    }
    if status not in transitions[current]:
        raise ValueError(f"Không thể chuyển từ {current} sang {status}")
    order["status"] = status
    order["updated_at"] = utc_now()
    order["timeline"].append({"status": status, "at": order["updated_at"]})
    return order


def set_order_status(order: dict, status: str, actor: str | None = None) -> dict:
    if status not in ORDER_STATUSES:
        raise ValueError(f"Trạng thái không hợp lệ: {status}")
    if order["status"] == status:
        return order

    current = order["status"]
    transitions = {
        "pending": {"processing", "failed"},
        "processing": {"completed", "failed"},
        "completed": set(),
        "failed": set(),
    }
    if status not in transitions[current]:
        raise ValueError(f"Không thể chuyển từ {current} sang {status}")

    order["status"] = status
    order["updated_at"] = utc_now()
    if "timeline" not in order:
        order["timeline"] = []
    entry = {"status": status, "at": order["updated_at"]}
    if actor:
        entry["actor"] = actor
    order["timeline"].append(entry)
    return order


def undo_order_status(order: dict, actor: str | None = None) -> dict:
    timeline = order.setdefault("timeline", [])
    previous_status = None
    for entry in reversed(timeline[:-1]):
        status = entry.get("status")
        if status in ORDER_STATUSES:
            previous_status = status
            break

    if previous_status is None:
        raise ValueError("Không có trạng thái trước đó để hoàn tác")

    order["status"] = previous_status
    order["updated_at"] = utc_now()
    entry = {
        "status": previous_status,
        "at": order["updated_at"],
        "action": "undo",
    }
    if actor:
        entry["actor"] = actor
    timeline.append(entry)
    return order