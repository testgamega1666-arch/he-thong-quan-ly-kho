# Smart Warehouse – Quản lý và phân tích kho hàng

Dự án cá nhân môn Lập trình Python. Ứng dụng web gọn nhẹ chạy trên máy cá nhân, quản lý một kho hàng và hỗ trợ quyết định nhập hàng.

## Chức năng

- Thêm, sửa, tìm kiếm sản phẩm theo mã hoặc tên; xóa không làm mất lịch sử: chỉ xóa khi tồn = 0, sản phẩm đã có giao dịch được chuyển sang "ngừng kinh doanh" (ẩn) và vẫn giữ nguyên lịch sử.
- Nhập/xuất kho, kiểm tra số lượng hợp lệ, không cho xuất vượt tồn; ghi lịch sử giao dịch.
- Nạp nhanh dữ liệu mẫu hoặc nhập từ CSV UTF-8 (tối đa 2 MB), hủy toàn bộ lô nếu có dòng lỗi.
- Xuất tồn kho và lịch sử ra CSV; cảnh báo tồn kho thấp hoặc hết hàng.
- Dashboard thống kê giá trị tồn kho và biểu đồ Top 5 mặt hàng có giá trị tồn lớn nhất.
- Phân tích lượng xuất bằng Pandas/NumPy và gợi ý nhập thêm theo nhu cầu hoặc ngưỡng tồn.

## Cài đặt và chạy trên Windows

```powershell
python -m pip install -r requirements.txt
python app.py
```

Mở trình duyệt tại **http://127.0.0.1:5000** (dừng ứng dụng bằng `Ctrl+C`).
Lần đầu chạy, `smart_kho.db` được tạo tự động. Ở trang **Quản lý CSV**, bấm **Nạp dữ liệu mẫu** (hoặc chọn `data/sample.csv`) để nạp 5 sản phẩm mẫu (tổng giá trị `144.020.000 đ`).

## Cấu trúc mã nguồn

| File | Công dụng |
|---|---|
| `app.py` | Flask: xử lý route GET/POST, định dạng tiền VNĐ, trả HTML hoặc CSV |
| `kho.py` | SQLite: tạo bảng & chỉ mục, kiểm tra đầu vào, thêm/sửa/xóa sản phẩm, nhập/xuất, nhập CSV |
| `phantich.py` | Pandas: đọc & tổng hợp; NumPy: trung bình & độ lệch chuẩn; Matplotlib: biểu đồ |
| `templates/base.html` | Khung giao diện và menu chung |
| `templates/dashboard.html`, `products.html`, `stock.html`, `history.html`, `analysis.html`, `files.html` | Sáu trang Jinja2 riêng |
| `static/style.css` | Bố cục và màu sắc |
| `data/sample.csv` | 5 sản phẩm mẫu |
| `test_kho.py` | Kiểm thử tự động bằng unittest |
| `KIEM_THU.md` | Kết quả kiểm thử và bảng tự kiểm tra |
| `TU_DANH_GIA.md` | Mẫu báo cáo ngắn và tự đánh giá thang 10 |

## Áp dụng kiến thức chương 5

- **5.2**: Flask, route, GET/POST, `request.form`, `render_template`, `redirect`, `flash`, Jinja2.
- **5.3**: SQLite, 2 bảng khóa ngoại, truy vấn `JOIN`, chỉ mục `INDEX`, giao dịch hoàn tác khi lỗi.
- **5.5**: Pandas, NumPy, Matplotlib để thống kê, phân tích và vẽ biểu đồ.

## Các trang

`/` – Tổng quan; `/products` – Sản phẩm; `/stock` – Nhập/xuất; `/history` – Lịch sử; `/analysis` – Phân tích; `/files` – Quản lý CSV.

Chạy kiểm thử: `python -m unittest -v test_kho`. Ba file Python chính có 200 dòng không trống; file kiểm thử được tính riêng.

Dữ liệu mẫu được tạo lại do bản gửi không có CSV gốc. File DB được giữ nguyên trong bản ZIP; khi đưa lên GitHub, `.gitignore` loại bỏ DB để tránh chia sẻ dữ liệu. Flask mặc định tắt debug; khi học và chạy local có thể bật bằng `$env:FLASK_DEBUG = "1"` trước khi chạy `python app.py`. Không bật debug khi triển khai công khai.
