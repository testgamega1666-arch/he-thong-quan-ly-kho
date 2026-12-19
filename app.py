import csv, io, os, secrets, sqlite3
from pathlib import Path
from contextlib import closing
from flask import Flask, render_template, request, redirect, flash, Response, url_for
from kho import DB, COLS, connect, init_db, add, edit, delete, change_stock, import_rows
from phantich import report

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=2 * 1024 * 1024, DB_PATH=DB)
app.template_filter('vnd')(lambda v: f'{int(v):,}'.replace(',', '.'))

@app.errorhandler(413)
def too_large(_err):
    flash('Tệp tải lên vượt quá giới hạn 2 MB.', 'error')
    return redirect(url_for('index', page='files'))

# Hai route cùng trỏ vào một hàm: "/" mở trang dashboard, "/<page>" mở các trang còn lại.
@app.route('/', defaults={'page': 'dashboard'})
@app.route('/<page>')
def index(page):
    if page not in ('dashboard', 'products', 'stock', 'history', 'analysis', 'files'):
        return 'Không tìm thấy trang.', 404
    q = request.args.get('q', '').strip()  # Từ khóa tìm kiếm (?q=...)
    # closing() đảm bảo đóng kết nối DB dù có lỗi xảy ra.
    with closing(connect(app.config['DB_PATH'])) as db:
        # Lấy sản phẩm đang kinh doanh kèm số giao dịch (truy vấn con đếm) - chỉ cho 3 trang cần danh sách sản phẩm.
        products = db.execute('SELECT s.*, (SELECT COUNT(*) FROM giao_dich g WHERE g.ma_sp=s.ma_sp) AS so_gd FROM san_pham s WHERE s.active=1 ORDER BY s.ma_sp').fetchall() if page in ('dashboard', 'products', 'stock') else []
        # Sản phẩm đang được sửa (?edit=MA_SP) - tìm trước khi lọc theo từ khóa.
        selected = next((p for p in products if p['ma_sp'] == request.args.get('edit')), None)
        # Lọc theo mã hoặc tên, không phân biệt hoa/thường (casefold). q rỗng -> giữ tất cả.
        products = [p for p in products if q.casefold() in p['ma_sp'].casefold() or q.casefold() in p['ten'].casefold()]
        # Lịch sử: JOIN để lấy tên & đơn vị sản phẩm, mới nhất trước, tối đa 100 dòng.
        # Giữ cả giao dịch của sản phẩm đã ngừng kinh doanh.
        history = db.execute('SELECT g.*, s.ten, s.don_vi FROM giao_dich g JOIN san_pham s ON g.ma_sp=s.ma_sp ORDER BY g.id DESC LIMIT 100').fetchall() if page == 'history' else []
        stats = report(db) if page in ('dashboard', 'analysis') else None
    return render_template(page + '.html', page=page, products=products, selected=selected, history=history, stats=stats, q=q)

@app.post('/action')
def action():
    form, task = request.form, request.form.get('task')
    try:       
        with closing(connect(app.config['DB_PATH'])) as db, db:
            if task == 'add':
                # Lấy đủ 6 cột theo thứ tự COLS; cột thiếu thì dùng chuỗi rỗng để bị kiểm tra bắt lỗi.
                add(db, [form.get(c, '') for c in COLS])
            elif task == 'edit':
                edit(db, form['ma_sp'], form['ten'], form['gia'], form['nguong'], form.get('ton_kho'))
            elif task == 'delete':
                delete(db, form['ma_sp'])
            elif task == 'move':  # Nhập/xuất kho
                change_stock(db, form['ma_sp'], form['loai'], form['so_luong'], form.get('ghi_chu', ''))
            elif task in ('import', 'sample'):
                file = request.files.get('file')
                # Với 'import' bắt buộc có file đuôi .csv; 'sample' dùng file mẫu có sẵn nên không cần upload.
                if task == 'import' and (not file or not file.filename.lower().endswith('.csv')):
                    raise ValueError('Hãy chọn tệp CSV UTF-8.')
                # utf-8-sig tự bỏ ký tự BOM mà Excel hay thêm vào đầu file.
                text = (Path(__file__).parent / 'data' / 'sample.csv').read_text('utf-8-sig') if task == 'sample' else file.read().decode('utf-8-sig')
                # newline='' là cách dùng đúng của module csv; strict=True báo lỗi nếu CSV sai cú pháp.
                count = import_rows(db, csv.reader(io.StringIO(text, newline=''), strict=True))
            else:
                raise ValueError('Thao tác không hợp lệ.')
        flash(f'Đã nhập {count} sản phẩm.' if task in ('import', 'sample') else 'Thao tác thành công.', 'ok')
    except UnicodeDecodeError:
        flash('Tệp CSV không đúng bảng mã UTF-8.', 'error')
    except (ValueError, KeyError, sqlite3.Error, csv.Error, OSError) as error:
        # Lỗi nghiệp vụ/dữ liệu: hiện thông báo cho người dùng (transaction đã tự rollback ở trên).
        flash(str(error), 'error')
    # PRG (Post-Redirect-Get): redirect sau POST để F5 không gửi lại form. Mỗi thao tác quay về trang phù hợp.
    return redirect(url_for('index', page={'move': 'stock', 'import': 'files', 'sample': 'files'}.get(task, 'products')))

@app.route('/export/<kind>')
def export(kind):
    queries = {'products': 'SELECT ma_sp, ten, don_vi, gia, ton_kho, nguong FROM san_pham WHERE active=1 ORDER BY ma_sp',
               'history': 'SELECT g.id, g.thoi_gian, g.ma_sp, s.ten, g.loai, g.so_luong, g.ghi_chu FROM giao_dich g JOIN san_pham s ON g.ma_sp=s.ma_sp ORDER BY g.id DESC'}
    if kind not in queries:
        return 'Không tìm thấy báo cáo.', 404
    output = io.StringIO()  # Ghi CSV vào bộ nhớ, không tạo file tạm trên đĩa.
    with closing(connect(app.config['DB_PATH'])) as db:
        rows = db.execute(queries[kind])
        writer = csv.writer(output)
        writer.writerow([c[0] for c in rows.description])  # Dòng tiêu đề lấy từ tên cột của truy vấn.
        writer.writerows(rows)
    return Response('\ufeff' + output.getvalue(), mimetype='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename={kind}.csv'})
init_db()
if __name__ == '__main__':  
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1')
