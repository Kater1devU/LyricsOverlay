# Giao diện cửa sổ Cài đặt

Bố cục các hàng do code sinh ra từ cấu hình (mỗi tab tự tạo các hàng), còn màu, bo góc, cỡ chữ, nút và icon nằm ngoài code:

| File | Nội dung | Sửa bằng |
|---|---|---|
| `ui/settings.qss` | Nền, màu nhấn, nút, thanh trượt, ô chọn, công tắc, thanh cuộn | Trình soạn thảo bất kỳ |
| `ui/settings_assets/*.svg` | Icon thanh bên (`nav_*`), công tắc (`switch_*`), mũi tên (`chevron_*`) | Figma / Inkscape hoặc sửa tay |

## Cách làm

1. Chạy `xem_thu_caidat.bat`: cửa sổ Cài đặt hiện với dữ liệu giả, không đụng tới cấu hình thật.
2. Sửa `ui/settings.qss` hoặc icon rồi lưu. Cửa sổ tự nạp lại và giữ nguyên tab đang xem.

## Đổi màu nhấn

Màu nhấn mặc định là `#8a5cff`. Thay mã màu này (và các biến thể `#9d76ff`, `#7646e8`, `rgba(138,92,255,...)`) trong `settings.qss`. Công tắc bật nằm trong `settings_assets/switch_on.svg` (`fill="#8a5cff"`), cần đổi cùng mã màu.

## Selector

| Selector | Khối |
|---|---|
| `QWidget#SettingsRoot` | Nền cả cửa sổ |
| `QWidget#sidebar`, `QLabel#brand`, `QListWidget#nav` | Thanh bên, tên app, danh sách tab |
| `QStackedWidget#pages` | Khung nội dung |
| `QLabel#pageTitle`, `#pageDesc` | Tiêu đề và mô tả trang |
| `QLabel#sectionTitle`, `#sectionNote` | Tiêu đề và ghi chú của một nhóm |
| `QLabel#guide` | Thẻ hướng dẫn kết nối Spotify |
| `QLabel#valueLabel` | Số bên phải thanh trượt |
| `QPushButton[variant="primary"]` | Nút chính |
| `QPushButton[variant="ghost"]` | Nút phụ trong suốt |
| `QPushButton[variant="danger"]` | Nút nguy hiểm (Xóa, Reset toàn bộ) |
| `QPushButton[variant="key"]` | Ô bắt phím trong tab Controls |

Thêm nút mới trong code: `self.button(lay, "Chữ", hàm, "primary")`. Tham số cuối là kiểu nút, bỏ trống thì dùng kiểu mặc định.

## Lưu ý

- Không dùng `QSlider:hover::handle` để ẩn / hiện núm kéo, Qt sẽ vẽ cả thanh thành dải dày.
- `@ASSETS` trong QSS được code thay bằng đường dẫn tới `ui/settings_assets`, không đổi tên token này.
- Dấu `&` trong nhãn của form được code tự đổi thành `&&`, nếu không Qt coi là phím tắt và mất ký tự.

## Khi thiếu file

- Mất `settings.qss`: Cài đặt vẫn mở được nhưng dùng kiểu mặc định.
- Mất `switch_on.svg` hoặc `switch_off.svg`: dùng ô tick vuông màu nhấn thay công tắc (không có dự phòng này thì công tắc vô hình).
- Mất `nav_*.svg`: tab chỉ có tên. Mất `chevron_*.svg`: ô chọn và ô số không có mũi tên.
