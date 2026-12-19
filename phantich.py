"""phantich.py - Phân tích dữ liệu kho: thống kê tổng quan, biểu đồ Top 5 và gợi ý nhập hàng.

Công nghệ: Pandas (đọc/tổng hợp dữ liệu từ SQL), NumPy (trung bình, độ lệch chuẩn),
Matplotlib (vẽ biểu đồ, trả về ảnh PNG mã hóa base64 để nhúng thẳng vào HTML).
"""
from io import BytesIO
from math import ceil
from base64 import b64encode
from datetime import date, timedelta
import pandas as pd, numpy as np
from matplotlib.figure import Figure

def report(db, today=None):
    """Tạo báo cáo cho dashboard/analysis. `today` cho phép truyền ngày giả khi kiểm thử.

    Trả về dict: total (tổng giá trị tồn), count (số SP), low (số SP tồn <= ngưỡng),
    empty (số SP hết hàng), chart (ảnh PNG base64), forecasts (danh sách dự báo từng SP).
    """
    today = today or date.today()
    # Đọc toàn bộ sản phẩm đang kinh doanh vào DataFrame, thêm cột giá trị tồn = đơn giá x tồn kho.
    # Chỉ tính sản phẩm đang kinh doanh
    df = pd.read_sql_query('SELECT * FROM san_pham WHERE active=1 ORDER BY ma_sp', db)
    df['gia_tri'] = df['gia'] * df['ton_kho']
    # Cộng bằng int của Python để tránh tràn số / sai số của kiểu numpy khi giá trị lớn.
    total = sum(int(v) for v in df['gia_tri'])

    # ---- Biểu đồ cột Top 5 giá trị tồn kho ----
    # Dùng Figure trực tiếp (không qua pyplot) để an toàn khi chạy trong server web nhiều luồng.
    fig = Figure(figsize=(8, 3.1), layout='constrained')
    ax = fig.subplots()
    top = df.sort_values('gia_tri', ascending=False).head(5)
    if top.empty or int(top['gia_tri'].max()) == 0:
        # Chưa có sản phẩm (hoặc toàn bộ tồn = 0): hiện thông báo thay vì biểu đồ trống.
        ax.text(.5, .5, 'Chưa có dữ liệu', ha='center', va='center', transform=ax.transAxes)
        ax.set_axis_off()
    else:
        # Chọn đơn vị trục cho dễ đọc: từ 1 triệu trở lên dùng "Triệu đồng", ngược lại "Nghìn đồng".
        scale, unit = (1e6, 'Triệu đồng') if top['gia_tri'].max() >= 1_000_000 else (1e3, 'Nghìn đồng')
        bars = ax.bar(top['ma_sp'], top['gia_tri'].astype(float) / scale, color='#2563eb', width=.55)
        ax.bar_label(bars, fmt='%.2f', padding=2, fontsize=9)  # Ghi giá trị trên đầu mỗi cột
        ax.set_ylim(0, (float(top['gia_tri'].max()) / scale) * 1.18)  # Chừa 18% phía trên cho nhãn số
        ax.set_ylabel(unit)
        ax.set_title('Top 5 giá trị tồn kho')
        ax.grid(axis='y', alpha=.2)
    # Lưu ảnh vào bộ nhớ (PNG) rồi mã hóa base64 ở cuối hàm để template hiển thị bằng <img src="data:...">.
    output = BytesIO()
    fig.savefig(output, format='png', dpi=120)

    # ---- Dự báo nhu cầu nhập hàng dựa trên lượng XUẤT 7 ngày gần nhất ----
    # 7 ngày liền trước hôm nay (không tính hôm nay vì ngày chưa kết thúc), thứ tự cũ -> mới.
    days = [(today - timedelta(days=i)).isoformat() for i in range(7, 0, -1)]
    sales = pd.read_sql_query(
        "SELECT ma_sp, date(thoi_gian) AS ngay, so_luong FROM giao_dich WHERE loai='XUAT' AND date(thoi_gian) BETWEEN ? AND ?",
        db, params=(days[0], days[-1]))
    # Ngày có giao dịch đầu tiên của mỗi SP -> để biết SP đã có đủ 7 ngày dữ liệu hay chưa.
    first = dict(db.execute("SELECT ma_sp, MIN(date(thoi_gian)) FROM giao_dich GROUP BY ma_sp").fetchall())
    forecasts = []
    for p in df.itertuples():
        # Tổng xuất theo từng ngày; reindex(days, fill_value=0) điền 0 cho ngày không có xuất -> luôn đủ 7 giá trị.
        daily = sales[sales['ma_sp'] == p.ma_sp].groupby('ngay')['so_luong'].sum().reindex(days, fill_value=0).to_numpy(dtype=float)
        # avg: lượng xuất trung bình/ngày. enough: SP đã tồn tại từ đầu cửa sổ 7 ngày (đủ dữ liệu để tin dự báo).
        avg, enough = float(np.mean(daily)), first.get(p.ma_sp, '9999-12-31') <= days[0]
        # Số ngày còn bán được = tồn / mức xuất TB (None nếu chưa đủ dữ liệu hoặc không có xuất).
        remaining = p.ton_kho / avg if (enough and avg > 0) else None
        # Mục tiêu tồn: đủ bán 14 ngày (khi có dữ liệu); nếu chưa đủ dữ liệu thì dùng luật đơn giản:
        # tồn <= ngưỡng -> đặt mục tiêu gấp đôi ngưỡng, ngược lại không đề xuất nhập.
        target = ceil(avg * 14) if (enough and avg > 0) else (p.nguong * 2 if p.ton_kho <= p.nguong else 0)
        # Mỗi phần tử: (mã, đơn vị, TB/ngày, độ lệch chuẩn, số ngày còn lại, số lượng nên nhập, đủ dữ liệu?)
        # Số nên nhập = mục tiêu (chặn trên 1 tỷ) - tồn hiện tại, không âm.
        forecasts.append((p.ma_sp, p.don_vi, avg, float(np.std(daily)), remaining, max(0, min(10**9, target) - p.ton_kho), enough))
    return dict(total=total, count=len(df), low=int((df['ton_kho'] <= df['nguong']).sum()),
                empty=int((df['ton_kho'] == 0).sum()), chart=b64encode(output.getvalue()).decode(), forecasts=forecasts)
