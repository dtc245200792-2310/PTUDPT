import unittest

from app.domain import advance_order, calculate_total, set_order_status, summarize_orders, undo_order_status


class OrderDomainTests(unittest.TestCase):
    def test_calculates_total_for_multiple_items(self):
        items = [
            {"quantity": 2, "unit_price": 12500},
            {"quantity": 1, "unit_price": 9900},
        ]
        self.assertEqual(calculate_total(items), 34900)

    def test_advancing_order_records_timestamped_timeline_entry(self):
        order = {"status": "pending", "timeline": [{"status": "pending", "at": "earlier"}]}
        updated = advance_order(order, "processing")
        self.assertEqual(updated["status"], "processing")
        self.assertEqual(updated["updated_at"], updated["timeline"][-1]["at"])
        self.assertEqual(updated["timeline"][-1]["status"], "processing")

    def test_rejects_skipping_required_status(self):
        with self.assertRaises(ValueError):
            advance_order({"status": "pending", "timeline": []}, "completed")

    def test_failed_is_terminal(self):
        order = {"status": "processing", "timeline": []}
        advance_order(order, "failed")
        with self.assertRaises(ValueError):
            advance_order(order, "completed")

    def test_sets_order_status_for_valid_kanban_moves(self):
        order = {"status": "pending", "timeline": []}
        set_order_status(order, "processing", "Quản trị viên")
        self.assertEqual(order["status"], "processing")
        self.assertEqual(order["timeline"][-1]["status"], "processing")
        self.assertEqual(order["timeline"][-1]["actor"], "Quản trị viên")

    def test_rejects_skipping_required_status_in_kanban(self):
        order = {"status": "pending", "timeline": []}
        with self.assertRaises(ValueError):
            set_order_status(order, "completed")

    def test_undo_restores_previous_status_and_records_action(self):
        order = {
            "status": "processing",
            "timeline": [
                {"status": "pending", "at": "earlier"},
                {"status": "processing", "at": "now"},
            ],
        }
        undo_order_status(order, "Quản trị viên")
        self.assertEqual(order["status"], "pending")
        self.assertEqual(order["timeline"][-1]["action"], "undo")

    def test_summarizes_completed_income_by_day_month_and_year(self):
        orders = [
            {"created_at": "2026-03-10T09:00:00+00:00", "status": "completed", "total": 120000},
            {"created_at": "2026-03-10T12:00:00+00:00", "status": "pending", "total": 50000},
            {"created_at": "2026-02-01T08:00:00+00:00", "status": "completed", "total": 80000},
        ]

        daily = summarize_orders(orders, "day")
        monthly = summarize_orders(orders, "month")
        yearly = summarize_orders(orders, "year")

        self.assertEqual(daily["periods"][0], {
            "period": "2026-03-10", "orders": 2, "completed_orders": 1, "income": 120000,
        })
        self.assertEqual(monthly["periods"][0]["period"], "2026-03")
        self.assertEqual(monthly["periods"][0]["orders"], 2)
        self.assertEqual(yearly["periods"][0]["period"], "2026")
        self.assertEqual(yearly["periods"][0]["income"], 200000)
        self.assertEqual(daily["income"], 200000)
        self.assertEqual(daily["total_value"], 250000)

    def test_rejects_unknown_stats_period(self):
        with self.assertRaises(ValueError):
            summarize_orders([], "week")


if __name__ == "__main__":
    unittest.main()