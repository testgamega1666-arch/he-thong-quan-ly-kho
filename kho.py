"""kho.py - Lớp dữ liệu & nghiệp vụ kho (SQLite).

Gồm: tạo CSDL, kiểm tra dữ liệu đầu vào, thêm/sửa/xóa sản phẩm, nhập/xuất kho và nhập hàng loạt từ CSV.
Các hàm nghiệp vụ nhận sẵn kết nối `db` và KHÔNG tự commit: nơi gọi (app.py) bọc trong
`with db:` để toàn bộ thao tác là một transaction (lỗi -> rollback). Lỗi dữ liệu được báo bằng ValueError.
"""
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime

DB = Path(__file__).with_name('smart_kho.db')  # File CSDL nằm cạnh file mã nguồn
COLS = ('ma_sp', 'ten', 'don_vi', 'gia', 'ton_kho', 'nguong')  # Thứ tự 6 cột của sản phẩm (cũng là tiêu đề CSV)
MAX = 10**9  # Giá trị tối đa cho giá / tồn kho / số lượng (khớp với ràng buộc CHECK trong SQL)

def connect(path=DB):
    """Mở kết nối SQLite; hàng trả về truy cập được theo tên cột (row['ten'])."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')  # SQLite mặc định TẮT khóa ngoại, phải bật cho từng kết nối
    return db

def init_db(path=DB):
    """Tạo 2 bảng và chỉ mục nếu chưa có (IF NOT EXISTS nên gọi nhiều lần vẫn an toàn)."""
    with closing(connect(path)) as db:
        db.executescript('''
            -- Bảng sản phẩm: khóa chính là mã SP; CHECK chặn giá/tồn/ngưỡng ngoài khoảng cho phép ngay ở tầng CSDL
            -- active = 0: sản phẩm ngừng kinh doanh (ẩn nhưng giữ lịch sử)
            CREATE TABLE IF NOT EXISTS san_pham (
                ma_sp TEXT PRIMARY KEY NOT NULL, ten TEXT NOT NULL, don_vi TEXT NOT NULL,
                gia INT NOT NULL CHECK(gia BETWEEN 1 AND 1000000000),
                ton_kho INT NOT NULL CHECK(ton_kho BETWEEN 0 AND 1000000000),
                nguong INT NOT NULL CHECK(nguong BETWEEN 1 AND 1000000000),
                active INT NOT NULL DEFAULT 1 CHECK(active IN (0,1)));
            -- Bảng giao dịch (lịch sử nhập/xuất): khóa ngoại tới san_pham; loai chỉ nhận NHAP hoặc XUAT
            CREATE TABLE IF NOT EXISTS giao_dich (
                id INTEGER PRIMARY KEY, ma_sp TEXT NOT NULL REFERENCES san_pham(ma_sp),
                loai TEXT NOT NULL CHECK(loai IN ('NHAP','XUAT')),
                so_luong INT NOT NULL CHECK(so_luong BETWEEN 1 AND 1000000000),
                thoi_gian TEXT NOT NULL, ghi_chu TEXT NOT NULL);
            -- Chỉ mục tăng tốc truy vấn giao dịch theo mã sản phẩm (JOIN, thống kê)
            CREATE INDEX IF NOT EXISTS idx_gd_masp ON giao_dich(ma_sp);''')
        # Nâng cấp CSDL cũ (tạo trước khi có cột active): thêm cột, mặc định mọi sản phẩm đang kinh doanh.
        cols = [r['name'] for r in db.execute('PRAGMA table_info(san_pham)')]
        if 'active' not in cols:
            db.execute('ALTER TABLE san_pham ADD COLUMN active INT NOT NULL DEFAULT 1')
            db.commit()

def clean_code(value):
    """Chuẩn hóa mã SP (bỏ khoảng trắng, IN HOA) và kiểm tra hợp lệ; trả về mã sạch."""
    code = str(value).strip().upper()
    # Hợp lệ: không rỗng, tối đa 20 ký tự, chỉ ASCII; sau khi bỏ '-' và '_' phải toàn chữ/số.
    if not code or len(code) > 20 or not code.isascii() or not code.replace('-', '').replace('_', '').isalnum():
        raise ValueError('Mã SP chỉ gồm chữ không dấu, số, dấu - hoặc _ (tối đa 20 ký tự).')
    return code

def number(value, minimum=0):
    """Chuyển chuỗi thành số nguyên trong khoảng [minimum, MAX]; sai thì ném ValueError."""
    text = str(value).strip()
    # isascii + isdecimal: chỉ chấp nhận chữ số 0-9 (loại dấu âm, dấu chấm, chữ số Unicode lạ);
    # len <= 10 chặn chuỗi quá dài trước khi gọi int(); khoảng giá trị kiểm tra bằng so sánh liên hoàn `minimum <= x <= MAX`.
    if not text.isascii() or not text.isdecimal() or len(text) > 10 or not minimum <= int(text) <= MAX:
        raise ValueError(f'Vui lòng nhập số nguyên từ {minimum} đến {MAX}.')
    return int(text)

def movement(db, code, kind, quantity, note=''):
    """Ghi một dòng vào lịch sử giao dịch (kind = 'NHAP' hoặc 'XUAT'), thời gian lấy theo giờ máy."""
    db.execute('INSERT INTO giao_dich(ma_sp,loai,so_luong,thoi_gian,ghi_chu) VALUES (?,?,?,?,?)',
               (code, kind, quantity, datetime.now().isoformat(' ', timespec='seconds'), note.strip()))

def add(db, row):
    """Thêm sản phẩm từ một dòng 6 giá trị (đúng thứ tự COLS). Dùng chung cho form web và nhập CSV."""
    if len(row) != 6 or any(v is None for v in row):
        raise ValueError('Cần đúng 6 cột dữ liệu.')
    code, name, unit = clean_code(row[0]), row[1].strip(), row[2].strip()
    if not name or not unit:
        raise ValueError('Không được bỏ trống tên hoặc đơn vị.')
    # Kiểm tra trùng mã trước để báo lỗi tiếng Việt thân thiện (thay vì lỗi IntegrityError của SQLite).
    old = db.execute('SELECT active FROM san_pham WHERE ma_sp=?', (code,)).fetchone()
    if old:
        raise ValueError(f'Mã sản phẩm {code} đã tồn tại' + ('' if old['active'] else ' (đã ngừng kinh doanh, không dùng lại mã)') + '.')
    price, stock, threshold = number(row[3], 1), number(row[4]), number(row[5], 1)
    db.execute('INSERT INTO san_pham(ma_sp,ten,don_vi,gia,ton_kho,nguong) VALUES (?,?,?,?,?,?)', (code, name, unit, price, stock, threshold))
    if stock:  # Có tồn đầu kỳ -> ghi 1 giao dịch NHAP để lịch sử khớp với số tồn
        movement(db, code, 'NHAP', stock, 'Tồn đầu kỳ')

def edit(db, code, name, price, threshold, stock=None):
    """Sửa tên, giá, ngưỡng (và tồn kho nếu truyền `stock`). Nếu tồn thay đổi sẽ ghi giao dịch điều chỉnh."""
    if not name.strip():
        raise ValueError('Tên sản phẩm không được trống.')
    code = clean_code(code)
    old = db.execute('SELECT ton_kho FROM san_pham WHERE ma_sp=? AND active=1', (code,)).fetchone()
    if not old:
        raise ValueError('Không tìm thấy sản phẩm.')
    new_stock = old['ton_kho'] if stock is None else number(stock)  # stock=None -> giữ nguyên tồn cũ
    db.execute('UPDATE san_pham SET ten=?, gia=?, nguong=?, ton_kho=? WHERE ma_sp=?',
               (name.strip(), number(price, 1), number(threshold, 1), new_stock, code))
    if new_stock != old['ton_kho']:
        # Chênh lệch dương -> coi như NHẬP, âm -> XUẤT; để lịch sử luôn giải thích được số tồn hiện tại.
        diff = new_stock - old['ton_kho']
        movement(db, code, 'NHAP' if diff > 0 else 'XUAT', abs(diff), 'Điều chỉnh tồn kho')

def delete(db, code):
    """Xóa sản phẩm nhưng KHÔNG BAO GIỜ xóa lịch sử giao dịch.

    - Còn tồn kho: từ chối (phải xuất hết / điều chỉnh về 0 trước) để không làm sai tổng giá trị tồn.
    - Đã có giao dịch: chỉ ẩn sản phẩm (active = 0, "ngừng kinh doanh"); lịch sử vẫn còn và vẫn hiện ở trang Lịch sử.
    - Chưa có giao dịch nào: xóa hẳn dòng sản phẩm (không có lịch sử để giữ).
    """
    code = clean_code(code)
    sp = db.execute('SELECT don_vi, ton_kho FROM san_pham WHERE ma_sp=? AND active=1', (code,)).fetchone()
    if not sp:
        raise ValueError('Không tìm thấy sản phẩm.')
    if sp['ton_kho'] > 0:
        raise ValueError(f"{code} còn {sp['ton_kho']} {sp['don_vi']}; hãy xuất hết hoặc điều chỉnh tồn về 0 trước khi xóa.")
    if db.execute('SELECT 1 FROM giao_dich WHERE ma_sp=? LIMIT 1', (code,)).fetchone():
        db.execute('UPDATE san_pham SET active=0 WHERE ma_sp=?', (code,))
    else:
        db.execute('DELETE FROM san_pham WHERE ma_sp=?', (code,))

def change_stock(db, code, kind, quantity, note=''):
    """Nhập (NHAP) hoặc xuất (XUAT) kho: kiểm tra hợp lệ, cập nhật tồn và ghi lịch sử."""
    code, quantity = clean_code(code), number(quantity, 1)  # Số lượng tối thiểu là 1
    if kind not in ('NHAP', 'XUAT'):
        raise ValueError('Loại giao dịch không hợp lệ.')
    sp = db.execute('SELECT don_vi, ton_kho FROM san_pham WHERE ma_sp=? AND active=1', (code,)).fetchone()
    if not sp:
        raise ValueError(f'Không tìm thấy sản phẩm {code}.')
    if kind == 'XUAT' and quantity > sp['ton_kho']:  # Không cho xuất âm kho
        raise ValueError(f"Không đủ hàng xuất ({code} còn {sp['ton_kho']} {sp['don_vi']}).")
    if kind == 'NHAP' and sp['ton_kho'] + quantity > MAX:  # Không cho tồn vượt giới hạn
        raise ValueError('Số lượng vượt giới hạn tồn kho.')
    # Nhập thì cộng, xuất thì trừ (cộng số âm).
    db.execute('UPDATE san_pham SET ton_kho=ton_kho+? WHERE ma_sp=?', (quantity if kind == 'NHAP' else -quantity, code))
    movement(db, code, kind, quantity, note)

def import_rows(db, rows):
    """Nhập sản phẩm hàng loạt từ iterator các dòng CSV (dòng đầu là tiêu đề). Trả về số sản phẩm đã nhập.

    Tất cả-hoặc-không-gì: gặp một dòng lỗi là ném ValueError; vì nằm trong transaction của
    nơi gọi nên các dòng đã thêm trước đó cũng bị rollback.
    """
    # next(rows, []) lấy dòng tiêu đề (file rỗng thì dùng danh sách rỗng); so sánh không phân biệt hoa/thường.
    if tuple(v.strip().lower() for v in next(rows, [])) != COLS:
        raise ValueError('Tiêu đề CSV phải là: ' + ','.join(COLS))
    count = 0
    for i, row in enumerate(rows, 2):  # Đánh số từ 2 vì dòng 1 là tiêu đề -> khớp số dòng trong file
        if any(v.strip() for v in row):  # Bỏ qua dòng trống
            try:
                add(db, row)
            except (ValueError, sqlite3.IntegrityError) as error:
                raise ValueError(f'Dòng {i}: {error} (Hủy cả lô nhập).') from error
            count += 1
    if not count:
        raise ValueError('Tệp không có sản phẩm.')
    return count
