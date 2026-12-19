"""test_kho.py - Kiểm thử tự động (unittest) cho nghiệp vụ kho, phân tích và các route Flask.

Chạy: python -m unittest -v test_kho      (lưu ý: không có đuôi .py)
Mỗi test dùng một CSDL tạm riêng nên không ảnh hưởng smart_kho.db thật.
"""
import csv
import io
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from kho import connect, init_db, add, edit, delete, change_stock, import_rows
from phantich import report

class KhoTests(unittest.TestCase):
    def setUp(self):
        # Chạy trước MỖI test: tạo thư mục + DB tạm trống, tự dọn dẹp sau khi test xong (addCleanup).
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'test.db'
        init_db(self.path)
        self.db = connect(self.path)
        self.addCleanup(self.db.close)

    def test_sample_and_report(self):
        """Nhập dữ liệu mẫu rồi kiểm tra các số liệu của báo cáo."""
        self.assertEqual(report(self.db)['count'], 0)  # DB trống -> 0 sản phẩm (và biểu đồ "Chưa có dữ liệu" không lỗi)
        with self.db, Path(__file__).with_name('data').joinpath('sample.csv').open(encoding='utf-8') as f:
            self.assertEqual(import_rows(self.db, csv.reader(f)), 5)
        stats = report(self.db)
        self.assertEqual(stats['total'], 144020000)  # Tổng giá trị tồn của 5 SP mẫu
        self.assertTrue(stats['chart'].startswith('iVBOR'))  # 'iVBOR' là phần đầu của ảnh PNG sau khi base64
        # Dữ liệu vừa tạo hôm nay nên chưa đủ 7 ngày -> không dự báo được số ngày còn lại (None).
        self.assertTrue(all(r[4] is None for r in stats['forecasts']))

    def test_stock(self):
        """Nhập/xuất hợp lệ, và chặn xuất vượt tồn."""
        with self.db:
            add(self.db, ['SP01', 'Laptop', 'chiếc', '100', '8', '3'])
            change_stock(self.db, 'SP01', 'XUAT', '3')  # 8 - 3 = 5
            change_stock(self.db, 'SP01', 'NHAP', '2')  # 5 + 2 = 7
        with self.assertRaises(ValueError), self.db:
            change_stock(self.db, 'SP01', 'XUAT', '8')  # Chỉ còn 7 -> phải báo lỗi
        self.assertEqual(self.db.execute('SELECT ton_kho FROM san_pham').fetchone()[0], 7)  # Tồn không đổi sau lỗi
        # 3 giao dịch: tồn đầu kỳ, xuất 3, nhập 2 (lần xuất lỗi không được ghi)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM giao_dich').fetchone()[0], 3)

    def test_edit_delete(self):
        """Sửa sản phẩm, điều chỉnh tồn về 0 và xóa (vẫn giữ nguyên lịch sử giao dịch)."""
        with self.db:
            add(self.db, ['SP02', 'Chuột', 'chiếc', '100', '0', '2'])
            edit(self.db, 'SP02', 'Chuột mới', '200', '3')  # Không truyền tồn -> giữ nguyên
            self.assertEqual(self.db.execute('SELECT gia FROM san_pham').fetchone()[0], 200)
            delete(self.db, 'SP02')
            add(self.db, ['SP03', 'Bàn phím', 'chiếc', '100', '1', '2'])
            change_stock(self.db, 'SP03', 'XUAT', '1')  # SP03 giờ có lịch sử giao dịch
        with self.db:
            add(self.db, ['SP04', 'Màn hình', 'chiếc', '100', '5', '2'])
            edit(self.db, 'SP04', 'Màn hình', '100', '2', '0')  # Điều chỉnh tồn 5 -> 0
            self.assertEqual(self.db.execute("SELECT ton_kho FROM san_pham WHERE ma_sp='SP04'").fetchone()[0], 0)
            delete(self.db, 'SP04')
            delete(self.db, 'SP03')  # Đã có giao dịch -> chỉ ẩn, không xóa lịch sử
        # Không còn sản phẩm đang kinh doanh, nhưng lịch sử của SP03/SP04 vẫn còn nguyên
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM san_pham WHERE active=1').fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM giao_dich WHERE ma_sp IN ('SP03','SP04')").fetchone()[0], 4)
        # SP02 chưa từng có giao dịch -> bị xóa hẳn; SP03, SP04 chỉ bị ẩn
        self.assertEqual([r[0] for r in self.db.execute('SELECT ma_sp FROM san_pham ORDER BY ma_sp')], ['SP03', 'SP04'])

    def test_delete_keeps_history(self):
        """Xóa không làm mất lịch sử; còn tồn thì không cho xóa; SP đã ẩn không dùng được nữa."""
        with self.db:
            add(self.db, ['SP05', 'Cáp', 'sợi', '100', '3', '1'])
        with self.assertRaises(ValueError), self.db:
            delete(self.db, 'SP05')                      # còn 3 sợi -> từ chối
        with self.db:
            change_stock(self.db, 'SP05', 'XUAT', '3')
            delete(self.db, 'SP05')                      # đã có giao dịch -> chỉ ẩn
        self.assertEqual(self.db.execute("SELECT active FROM san_pham WHERE ma_sp='SP05'").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM giao_dich WHERE ma_sp='SP05'").fetchone()[0], 2)
        for action in (lambda: change_stock(self.db, 'SP05', 'NHAP', '1'),
                       lambda: edit(self.db, 'SP05', 'Cáp', '100', '1'),
                       lambda: delete(self.db, 'SP05'),
                       lambda: add(self.db, ['SP05', 'Cáp mới', 'sợi', '100', '0', '1'])):
            with self.assertRaises(ValueError), self.db:
                action()
        self.assertEqual(report(self.db)['count'], 0)    # không tính vào thống kê

    def test_upgrade_old_db(self):
        """CSDL cũ chưa có cột active được tự nâng cấp khi gọi init_db."""
        old = Path(self.temp.name) / 'old.db'
        with closing(connect(old)) as db, db:
            db.execute('CREATE TABLE san_pham (ma_sp TEXT PRIMARY KEY, ten TEXT, don_vi TEXT, gia INT, ton_kho INT, nguong INT)')
            db.execute("INSERT INTO san_pham VALUES ('A','x','c',1,0,1)")
        init_db(old)
        with closing(connect(old)) as db:
            self.assertEqual(db.execute("SELECT active FROM san_pham WHERE ma_sp='A'").fetchone()[0], 1)

    def test_csv_rollback(self):
        """CSV có mã trùng: toàn bộ lô phải bị hủy, không sản phẩm nào được lưu."""
        text = 'ma_sp,ten,don_vi,gia,ton_kho,nguong\nA,Chuột,chiếc,100,0,1\nA,Chuột,chiếc,100,0,1\n'
        with self.assertRaises(ValueError), self.db:
            import_rows(self.db, csv.reader(io.StringIO(text)))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM san_pham').fetchone()[0], 0)

    def test_http(self):
        """Kiểm tra các route web bằng test client của Flask (không cần mở server thật)."""
        try:
            from app import app
        except ModuleNotFoundError as e:
            if e.name == 'flask':
                self.skipTest('Chưa cài Flask')  # Bỏ qua thay vì báo lỗi nếu thiếu Flask
            raise
        # Trỏ app sang DB tạm; addCleanup khôi phục đường dẫn cũ sau test.
        old = app.config['DB_PATH']
        self.addCleanup(app.config.update, DB_PATH=old)
        app.config.update(DB_PATH=self.path, TESTING=True)
        with app.test_client() as client:
            for url in ['/', '/products', '/stock', '/history', '/analysis', '/files']:
                self.assertEqual(client.get(url).status_code, 200, url)  # 6 trang đều mở được
            self.assertEqual(client.get('/missing').status_code, 404)  # Trang lạ -> 404
            response = client.post('/action', data={'task':'sample'}, follow_redirects=True)
            self.assertEqual(response.status_code, 200)
            self.assertIn('Đã nhập 5 sản phẩm', response.get_data(as_text=True))
            self.assertIn('Laptop Dell', client.get('/products?q=laptop').get_data(as_text=True))  # Tìm kiếm không phân biệt hoa/thường
            # Xuất kho xong phải redirect về trang /stock
            self.assertEqual(client.post('/action', data={'task':'move','ma_sp':'SP01','loai':'XUAT','so_luong':'3'}).location, '/stock')
            self.assertIn('Laptop Dell', client.get('/history').get_data(as_text=True))
            for kind in ['products', 'history']:
                self.assertEqual(client.get('/export/' + kind).status_code, 200)  # Xuất CSV

if __name__ == '__main__':
    unittest.main()
