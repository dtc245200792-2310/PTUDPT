import tempfile
import unittest
from pathlib import Path

from app.domain import advance_order
from app.storage import (
    count_admins,
    create_user,
    delete_order,
    delete_user,
    get_order,
    initialize_database,
    list_orders,
    list_users,
    save_order,
    update_user,
)


class OrderStorageTests(unittest.TestCase):
    def test_saves_and_updates_order(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = str(Path(directory) / "orders.db")
            initialize_database(database_path)
            order = {
                "id": "DH-TEST",
                "status": "pending",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
                "timeline": [{"status": "pending", "at": "2026-01-01T00:00:00+00:00"}],
            }
            save_order(database_path, order)

            advance_order(order, "processing")
            save_order(database_path, order)

            self.assertEqual(get_order(database_path, "DH-TEST")["status"], "processing")
            self.assertEqual([item["id"] for item in list_orders(database_path)], ["DH-TEST"])

    def test_filters_orders_by_status_and_search(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = str(Path(directory) / "orders.db")
            initialize_database(database_path)
            for order_id, name, email, status in (
                ("DH-MOT", "Nguyễn An", "an@example.com", "pending"),
                ("DH-HAI", "Trần Bình", "binh@example.com", "completed"),
            ):
                save_order(database_path, {
                    "id": order_id,
                    "customer_name": name,
                    "customer_email": email,
                    "status": status,
                    "created_at": "2026-01-01T00:00:00+00:00",
                })

            self.assertEqual([item["id"] for item in list_orders(database_path, status="completed")], ["DH-HAI"])
            self.assertEqual([item["id"] for item in list_orders(database_path, search="nguyễn")], ["DH-MOT"])
            self.assertEqual(list_orders(database_path, search="khong-ton-tai"), [])

    def test_deletes_order(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = str(Path(directory) / "orders.db")
            initialize_database(database_path)
            save_order(database_path, {
                "id": "DH-XOA",
                "status": "completed",
                "created_at": "2026-01-01T00:00:00+00:00",
            })

            self.assertTrue(delete_order(database_path, "DH-XOA"))
            self.assertIsNone(get_order(database_path, "DH-XOA"))
            self.assertFalse(delete_order(database_path, "DH-XOA"))

    def test_manages_user_accounts(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = str(Path(directory) / "orders.db")
            initialize_database(database_path)
            admin = create_user(database_path, "admin", "Quản trị viên", "hash-admin", "admin", "2026-01-01")
            staff = create_user(database_path, "nhanvien", "Nhân viên", "hash-staff", "staff", "2026-01-02")

            self.assertEqual(count_admins(database_path), 1)
            self.assertEqual([item["username"] for item in list_users(database_path, search="nhan")], ["nhanvien"])
            updated = update_user(database_path, staff["id"], "Nhân viên mới", "admin", None)
            self.assertEqual(updated["display_name"], "Nhân viên mới")
            self.assertEqual(updated["role"], "admin")
            self.assertEqual(count_admins(database_path), 2)
            self.assertTrue(delete_user(database_path, staff["id"]))
            self.assertFalse(delete_user(database_path, staff["id"]))


if __name__ == "__main__":
    unittest.main()