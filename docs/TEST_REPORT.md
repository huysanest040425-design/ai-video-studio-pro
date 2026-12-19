# TEST_REPORT · bản 0.1.0

Môi trường: Linux (máy chủ đám mây của Claude), Python 3.13, FFmpeg 6.1.1, PySide6 6.12.1, Pillow 13. Ngày 19/12/2026.
Lệnh: `python -m pytest -q tests` → **14 passed**.

| Mã | Nội dung | Kết quả |
|---|---|---|
| T01 (một phần) | doctor chạy, đường dẫn có dấu và khoảng trắng | ĐẠT (Linux) · Windows: CHƯA CHẠY |
| T02/T03 | Offline, không API/GPU, xuất 9:16, 16:9, 4:5 đủ 6 tệp, ffprobe đúng kích thước | ĐẠT |
| T04 | Nhập 2 ảnh trùng hash → 1 bản, nguồn không đổi | ĐẠT |
| T06 | Tài sản quyền "unknown" → chặn dùng thương mại | ĐẠT |
| T07 | Batch 5 job, 1 file hỏng → 4 xong, 1 lỗi có nguyên nhân | ĐẠT |
| T08 | Dừng giữa chừng, job kẹt "running" → khôi phục, chạy tiếp không làm lại cảnh đã xong | ĐẠT |
| T17 (một phần) | CSV tên có dấu, dòng có công thức "=cmd…" không bị thực thi | ĐẠT |
| T18 | Phụ đề có giá/% → QA chặn, job "failed" | ĐẠT |
| Duyệt | Chỉ duyệt khi chờ duyệt, ghi SHA256 video | ĐẠT |
| Giọng | Cảnh có giọng đọc + chuẩn −14 LUFS | ĐẠT |
| Giao diện | Mở GUI (offscreen), chạy DEMO qua luồng nền tới 100%, hàng đợi hiện 1 job | ĐẠT |
| T10 | Cài đặt và khởi động trên Windows | CHƯA CHẠY · cần máy anh Huy |

Video mẫu DEMO 15 s 9:16: QA 12/12 mục ĐẠT (1080×1920, 30 fps, 15,02 s, lệch tiếng 0 ms, đỉnh −5,3 dB). Mục cần người duyệt: khuôn mặt, giọng, bao bì, chính tả, tính nguyên bản.
