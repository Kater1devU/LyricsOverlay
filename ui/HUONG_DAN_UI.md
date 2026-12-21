# Giao diện cửa sổ trình phát (F5)

Cửa sổ trình phát không vẽ bằng code mà gồm 3 phần:

| File | Nội dung | Sửa bằng |
|---|---|---|
| `ui/player.ui` | Bố cục, vị trí và kích thước widget | Qt Designer |
| `ui/player.qss` | Màu, bo góc, cỡ chữ, kiểu nút | Trình soạn thảo bất kỳ |
| `ui/icons/*.svg` | Icon các nút | Thay file cùng tên |

## Cách làm

1. Chạy `mo_designer.bat` để mở `ui/player.ui` trong Qt Designer.
2. Chạy `xem_thu_ui.bat` để mở cửa sổ xem thử với dữ liệu giả. Cửa sổ này tự nạp lại mỗi khi lưu `player.ui`, `player.qss` hoặc đổi icon.
3. Sửa trong Designer, lưu bằng Ctrl+S rồi xem kết quả ở cửa sổ xem thử.

Designer chỉ vẽ bố cục trần, không đọc `player.qss` và có thể không hiện icon SVG. Muốn xem đúng giao diện thật thì dùng cửa sổ xem thử.

## Tên widget

Code tìm widget theo `objectName` nên giữ nguyên các tên dưới đây. Widget nào bị xóa khỏi `.ui` thì tính năng đó được bỏ qua.

| Tên | Kiểu | Chức năng |
|---|---|---|
| `cover` | QLabel | Ảnh bìa (code tự cắt vừa khung và bo góc) |
| `title`, `artist` | QLabel | Tên bài, ca sĩ |
| `seek` | QSlider | Thanh tua |
| `time_current` | QPushButton | Thời gian hiện tại, bấm để nhập thời điểm cần nhảy tới |
| `time_total` | QLabel | Tổng thời gian |
| `btn_prev`, `btn_next` | QPushButton | Bài trước, bài kế |
| `btn_back10`, `btn_fwd10` | QPushButton | Lùi, tiến 10 giây |
| `btn_play` | QPushButton | Phát / tạm dừng (icon tự đổi) |
| `btn_repeat` | QPushButton | Lặp (icon đổi theo chế độ) |
| `btn_mute` | QPushButton | Tắt / bật tiếng |
| `vol` | QSlider | Âm lượng |
| `msg` | QLabel | Thông báo |
| `lyrics` | QListWidget | Lời bài hát (phải là QListWidget) |
| `btn_offset_minus`, `btn_offset_plus`, `lbl_offset` | QPushButton, QLabel | Chỉnh lệch lời của bài đang phát |

Thêm widget trang trí (nhãn, khung, ảnh) thì không ảnh hưởng gì. Widget mới có chức năng thì cần thêm code, vì code không biết tới nó.

## Cài đặt trong player.py

- `CURRENT_LINE_SCALE`, `CURRENT_LINE_BOLD`: cỡ và độ đậm của dòng đang hát. QSS không đổi được cỡ chữ từng dòng của QListWidget nên phần này nằm trong code.
- `DYNAMIC_BACKGROUND`: nền cửa sổ đổi theo màu ảnh bìa. Đặt `False` nếu muốn nền cố định, rồi chỉnh trong `player.qss` (`QWidget#PlayerRoot`).
- `ICONS`: tên file icon cho từng trạng thái.

## Icon

Gồm 11 file: `play`, `pause`, `prev`, `next`, `back10`, `fwd10`, `repeat_off`, `repeat_all`, `repeat_one`, `vol`, `mute`. Nhận `.svg`, `.png`, `.webp`, `.jpg` (ưu tiên SVG). Màu icon SVG nằm trong file (`fill`, `stroke`).

## Lưu ý khi viết QSS

- Không dùng `QSlider:hover::handle` để ẩn / hiện núm kéo, Qt sẽ vẽ cả thanh thành một dải dày.
- `font-size` và `font-weight` trong `QListWidget::item` bị Qt bỏ qua. Đặt trong `QListWidget { ... }` cho cả danh sách.

## Khi có lỗi

- `player.ui` lưu dở hoặc hỏng: cửa sổ hiện dòng báo lỗi thay vì crash. Mở lại bằng Designer và lưu lại.

Thanh trên cùng, widget phím và chuột, lời quanh crosshair vẫn vẽ bằng code (`topbar.py`, `inputhud.py`, `overlay.py`).
