# Giao diện ô trình phát góc màn hình (F4)

Ô này gồm 2 thẻ: hàng trên là bài hát, hàng dưới là 3 dòng lời.

| File | Nội dung | Sửa bằng |
|---|---|---|
| `ui/corner.ui` | Bố cục, vị trí và kích thước widget | Qt Designer (`mo_designer_goc.bat`) |
| `ui/corner.qss` | Màu, bo góc, viền, cỡ chữ | Trình soạn thảo bất kỳ |

## Cách làm

1. Chạy `mo_designer_goc.bat` để mở `ui/corner.ui`, sửa rồi lưu bằng Ctrl+S.
2. Chạy `xem_thu_goc.bat`: ô hiện ở góc trên trái màn hình với dữ liệu giả và tự nạp lại khi lưu `corner.ui` hoặc `corner.qss`. Ctrl+C trong cửa sổ cmd để đóng.

## Tên widget

Giữ nguyên các tên dưới đây. Widget nào xóa khỏi `.ui` thì tính năng đó được bỏ qua.

| Tên | Kiểu | Chức năng |
|---|---|---|
| `cover` | QLabel | Ảnh bìa nhỏ (code tự cắt và bo góc) |
| `title`, `artist` | QLabel | Tên bài, ca sĩ (dài quá thì cắt "...") |
| `time` | QLabel | "2:09 / 2:51" |
| `eq` | QLabel | Equalizer (code vẽ, nhảy khi đang phát) |
| `progress` | QSlider | Thanh tiến trình, chỉ để hiển thị |
| `lyr1` | QLabel | Câu đang hát, chữ sáng dần từng từ và có glow neon |
| `lyr2`, `lyr3` | QLabel | Hai câu sắp tới |
| `topCard`, `lyricCard` | QFrame | Hai thẻ nền (`lyricCard` ẩn được trong Cài đặt) |

Các nhãn chữ (`title`, `artist`, `lyr1` đến `lyr3`) nên để size policy ngang là Ignored để chữ dài không làm giãn khung. Code tự cắt chữ cho vừa.

Chiều rộng của cả khối chỉnh trong Cài đặt > Display. Chiều cao lấy theo layout trong `.ui`.

## QSS

- Nền thẻ, bo góc, viền: `QFrame#topCard, QFrame#lyricCard`.
- Cỡ chữ tên bài: `QLabel#title`. Màu và cỡ chữ lời: `QLabel#lyr1`, `QLabel#lyr2, QLabel#lyr3`.
- Màu phần chữ đã hát và chưa hát của câu đang hát (`LYRIC_SUNG_COLOR`, `LYRIC_DIM_COLOR`) nằm đầu file `corner.py`, vì chữ sáng dần được tô bằng code.
- Màu neon (glow quanh câu đang hát, equalizer) lấy từ Cài đặt > Effects, không đặt trong QSS.
- Không dùng `QSlider:hover::handle` cho thanh tiến trình, Qt sẽ vẽ cả thanh thành dải dày.

## Khi có lỗi

- `corner.ui` lưu dở hoặc hỏng: ô hiện khung báo lỗi thay vì làm app crash.
- Mất `corner.qss`: ô vẫn dựng được nhưng không có màu nền.
